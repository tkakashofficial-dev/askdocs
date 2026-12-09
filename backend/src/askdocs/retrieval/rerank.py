"""Optional second ranking step with a cross-encoder.

Hybrid search compares the question and each chunk as two separate vectors (fast, approximate).
A cross-encoder reads the question and one chunk together and scores how well the chunk answers
it: slower, usually more accurate. So: hybrid search finds ~20 candidates, the cross-encoder
re-orders them, and the best k go to the model.

    question ─► hybrid search (top 20) ─► cross-encoder scores each pair ─► top k

On by default (RERANK=false turns it off): in eval/retrieval_eval.py it raised MRR@5 from 0.73
to 0.95 on the sample files (200-token chunks, 45 questions).

File variety: a question that compares two files needs a passage from each. In the end-to-end
eval, "Does the handbook give less annual leave than UAE law?" ranked six law passages above the
handbook's leave section, so the model saw only the law and refused. Now a file whose best
passage is in the top VARIETY_WINDOW keeps at least one of the k slots.
"""

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.config import Settings
from askdocs.embeddings import Embedder
from askdocs.retrieval.search import SearchMode, SearchResult, search
from askdocs.workers_ai import WorkersAI, WorkersAIError, workers_ai_from_settings

DEFAULT_RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"  # ~80 MB, runs on CPU

# A file with a passage in the top VARIETY_WINDOW ranked candidates keeps one of the k slots.
VARIETY_WINDOW = 10


class Reranker(Protocol):
    def rerank(
        self, query: str, results: Sequence[SearchResult], top_k: int
    ) -> list[SearchResult]: ...


def _by_score(
    results: Sequence[SearchResult], scores: Sequence[float], top_k: int
) -> list[SearchResult]:
    order = sorted(range(len(results)), key=lambda i: scores[i], reverse=True)[:top_k]
    return [replace(results[i], score=float(scores[i])) for i in order]


class CrossEncoderReranker:
    def __init__(self, model_name: str = DEFAULT_RERANK_MODEL, cache_dir: Path | None = None):
        # Imported here: a server that reranks on Workers AI never loads the ONNX runtime.
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model_name, cache_dir=str(cache_dir) if cache_dir else None)

    def rerank(self, query: str, results: Sequence[SearchResult], top_k: int) -> list[SearchResult]:
        if not results:
            return []
        scores = [float(s) for s in self._model.rerank(query, [r.content for r in results])]
        return _by_score(results, scores, top_k)


class CloudflareReranker:
    """bge-reranker-base on Cloudflare Workers AI. Same job as CrossEncoderReranker, no model in
    memory. The response gives a score per context index: {"response": [{"id": 0, "score": ..}]}.
    """

    def __init__(self, client: WorkersAI, model: str = "@cf/baai/bge-reranker-base") -> None:
        self._ai = client
        self._model = model

    def rerank(self, query: str, results: Sequence[SearchResult], top_k: int) -> list[SearchResult]:
        if not results:
            return []
        payload = {
            "query": query,
            "contexts": [{"text": r.content} for r in results],
            "top_k": len(results),  # every score: file variety may need a lower-ranked passage
        }
        result = self._ai.run(self._model, payload)
        items = result.get("response") if isinstance(result, dict) else None
        if not isinstance(items, list):
            raise WorkersAIError(f"Workers AI {self._model}: unexpected rerank response")
        scores = [float("-inf")] * len(results)
        for item in items:
            index = item.get("id")
            if isinstance(index, int) and 0 <= index < len(results):
                scores[index] = float(item["score"])
        return _by_score(results, scores, top_k)


def build_reranker(settings: Settings) -> Reranker | None:
    """The reranker the settings ask for, or None when reranking is off."""
    if not settings.rerank:
        return None
    if settings.rerank_provider == "cloudflare":
        return CloudflareReranker(
            workers_ai_from_settings(settings), settings.cloudflare_rerank_model
        )
    return CrossEncoderReranker(settings.rerank_model, settings.models_cache_dir)


def keep_file_variety(
    ranked: Sequence[SearchResult], k: int, window: int = VARIETY_WINDOW
) -> list[SearchResult]:
    """The best k passages, but every file with a passage in the top `window` keeps one slot.

    A missing file's best passage replaces the lowest-ranked passage of a file that has more
    than one. At most k // 2 slots change, so the ranking still decides most of what the model
    reads. The result keeps the ranking order.
    """
    files = [r.document_id for r in ranked]
    picked = list(range(min(k, len(ranked))))
    present = {files[i] for i in picked}
    newcomers = []
    for i in range(len(picked), min(window, len(ranked))):
        if files[i] not in present:
            present.add(files[i])
            newcomers.append(i)
    for i in newcomers[: k // 2]:
        counts = Counter(files[j] for j in picked)
        drop = next((j for j in reversed(picked) if counts[files[j]] > 1), None)
        if drop is None:
            break
        picked.remove(drop)
        picked.append(i)
    return [ranked[i] for i in sorted(picked)]


async def find_passages(
    db: AsyncSession,
    *,
    query: str,
    session_id: str,
    embedder: Embedder,
    k: int,
    reranker: Reranker | None = None,
    candidates: int = 20,
    mode: SearchMode = SearchMode.HYBRID,
) -> list[SearchResult]:
    """Search, then (when a reranker is given) re-order a larger candidate list and keep k,
    with at least one passage from every file that ranks in the top VARIETY_WINDOW."""
    if reranker is None:
        return await search(
            db, query=query, session_id=session_id, embedder=embedder, k=k, mode=mode
        )
    found = await search(
        db,
        query=query,
        session_id=session_id,
        embedder=embedder,
        k=candidates,
        mode=mode,
        candidates=max(candidates, 20),
    )
    # CPU work: keep the event loop free.
    ranked = await asyncio.to_thread(reranker.rerank, query, found, len(found))
    return keep_file_variety(ranked, k)
