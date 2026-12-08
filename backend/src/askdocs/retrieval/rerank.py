"""Optional second ranking step with a cross-encoder.

Hybrid search compares the question and each chunk as two separate vectors (fast, approximate).
A cross-encoder reads the question and one chunk together and scores how well the chunk answers
it: slower, usually more accurate. So: hybrid search finds ~20 candidates, the cross-encoder
re-orders them, and the best k go to the model.

    question ─► hybrid search (top 20) ─► cross-encoder scores each pair ─► top k

On by default (RERANK=false turns it off): in eval/retrieval_eval.py it raised MRR@5 from 0.73
to 0.95 on the sample files (200-token chunks, 45 questions).
"""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from fastembed.rerank.cross_encoder import TextCrossEncoder
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.embeddings import Embedder
from askdocs.retrieval.search import SearchMode, SearchResult, search

DEFAULT_RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"  # ~80 MB, runs on CPU


class Reranker(Protocol):
    def rerank(
        self, query: str, results: Sequence[SearchResult], top_k: int
    ) -> list[SearchResult]: ...


class CrossEncoderReranker:
    def __init__(self, model_name: str = DEFAULT_RERANK_MODEL, cache_dir: Path | None = None):
        self._model = TextCrossEncoder(model_name, cache_dir=str(cache_dir) if cache_dir else None)

    def rerank(self, query: str, results: Sequence[SearchResult], top_k: int) -> list[SearchResult]:
        if not results:
            return []
        scores = list(self._model.rerank(query, [r.content for r in results]))
        order = sorted(range(len(results)), key=lambda i: scores[i], reverse=True)[:top_k]
        return [replace(results[i], score=float(scores[i])) for i in order]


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
    """Search, then (when a reranker is given) re-order a larger candidate list and keep k."""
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
    return await asyncio.to_thread(reranker.rerank, query, found, k)
