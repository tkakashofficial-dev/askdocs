"""Retrieval evaluation: does search put a passage from the right page in the top 5?

No LLM calls: free, fast and repeatable. Runs in-process against the local Postgres
(docker compose up -d db). Each setup gets its own session ("eval:<embedder>:<chunk size>")
holding the two sample PDFs, so setups never mix.

Compared:
- chunk size: 200 / 400 / 800 tokens
- search mode: vector only / keyword only / hybrid (200 and 400 tokens)
- embeddings: local bge-small (FastEmbed) / Gemini gemini-embedding-2 cut to 384 numbers (200)
- reranker: off / on (cross-encoder re-orders the top 20 hybrid hits)

Metrics (k = 5):
- hit rate@5: share of questions with at least one passage from an expected page in the top 5
- MRR@5: mean of 1 / rank of the first such passage (0 when none); rewards rank 1 over rank 5
- file recall@5: for questions that need two files, the share of those files found
- search ms: median time per search (includes embedding the question)

Run: cd backend && uv run python ../eval/retrieval_eval.py [--skip-gemini] [--rebuild]
CI:  uv run python ../eval/retrieval_eval.py --ci   (only the app's default setup, local models,
     fails if the hit rate drops below MIN_CI_HIT_RATE)
"""

import argparse
import asyncio
import statistics
import time
from dataclasses import dataclass
from typing import Any

from evalkit import (
    DEMO_DIR,
    first_match_rank,
    load_gold,
    page_recall,
    write_json,
)
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.config import get_settings
from askdocs.db.models import Chunk, Document, DocumentStatus
from askdocs.db.session import create_engine, create_session_factory
from askdocs.embeddings import Embedder, FastEmbedEmbedder, GeminiEmbedder
from askdocs.ingestion.pipeline import ingest_pdf
from askdocs.retrieval.rerank import CrossEncoderReranker, Reranker, find_passages
from askdocs.retrieval.search import SearchMode

K = 5
PDFS = ("uae-labour-law.pdf", "brightline-handbook.pdf")
OVERLAP = {200: 30, 400: 60, 800: 120}  # about 15% of the chunk size
DEFAULT_SETUP = "200 tokens, hybrid + reranker"  # what the app uses (chunker.py, config.py)
MIN_CI_HIT_RATE = 0.95


@dataclass(frozen=True)
class Setup:
    name: str
    embedder: str  # "fastembed" | "gemini"
    chunk_tokens: int
    mode: SearchMode
    rerank: bool = False


SETUPS = (
    Setup("400 tokens, vector only", "fastembed", 400, SearchMode.VECTOR),
    Setup("400 tokens, keyword only", "fastembed", 400, SearchMode.KEYWORD),
    Setup("400 tokens, hybrid (old default)", "fastembed", 400, SearchMode.HYBRID),
    Setup("200 tokens, vector only", "fastembed", 200, SearchMode.VECTOR),
    Setup("200 tokens, keyword only", "fastembed", 200, SearchMode.KEYWORD),
    Setup("200 tokens, hybrid", "fastembed", 200, SearchMode.HYBRID),
    Setup("800 tokens, hybrid", "fastembed", 800, SearchMode.HYBRID),
    Setup("400 tokens, hybrid + reranker", "fastembed", 400, SearchMode.HYBRID, rerank=True),
    Setup(DEFAULT_SETUP, "fastembed", 200, SearchMode.HYBRID, rerank=True),
    Setup("Gemini embeddings, 200, vector only", "gemini", 200, SearchMode.VECTOR),
    Setup("Gemini embeddings, 200, hybrid", "gemini", 200, SearchMode.HYBRID),
)


class CachedQueries:
    """Embeds each question once per embedder (Gemini calls cost free-tier quota), with retry."""

    def __init__(self, inner: Embedder) -> None:
        self.inner = inner
        self.dim = inner.dim
        self._cache: dict[str, list[float]] = {}

    def embed_documents(self, texts: Any) -> list[list[float]]:
        if not isinstance(self.inner, GeminiEmbedder):
            return self.inner.embed_documents(texts)
        # Gemini free tier: 100 embedded texts per minute (each text counts as one request).
        texts = list(texts)
        vectors: list[list[float]] = []
        for start in range(0, len(texts), 90):
            if start:
                print(f"  embedded {start}/{len(texts)}, pausing 62 s (free-tier limit)")
                time.sleep(62)
            batch = texts[start : start + 90]
            vectors += _with_retry(lambda b=batch: self.inner.embed_documents(b))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        if text not in self._cache:
            if isinstance(self.inner, GeminiEmbedder):
                time.sleep(0.7)  # stay under 100 requests per minute
            self._cache[text] = _with_retry(lambda: self.inner.embed_query(text))
        return self._cache[text]

    def count_tokens(self, text: str) -> int:
        return self.inner.count_tokens(text)


def _with_retry(call: Any, attempts: int = 5) -> Any:
    for attempt in range(attempts):
        try:
            return call()
        except Exception as exc:
            # 429 quota errors and dropped connections both happen on the free Gemini tier.
            wait = 20 * (attempt + 1)
            print(f"  {type(exc).__name__}: {str(exc)[:80]}; retrying in {wait} s", flush=True)
            time.sleep(wait)
    return call()


async def ensure_session(
    factory: async_sessionmaker[AsyncSession],
    session_id: str,
    embedder: Embedder,
    chunk_tokens: int,
    rebuild: bool,
) -> int:
    """Ingest the sample PDFs into this session unless they are already there. Returns chunks."""
    async with factory() as db:
        ready = await db.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.session_id == session_id, Document.status == DocumentStatus.READY)
        )
        if rebuild or ready != len(PDFS):
            await db.execute(delete(Chunk).where(Chunk.session_id == session_id))
            await db.execute(delete(Document).where(Document.session_id == session_id))
            await db.commit()
            for name in PDFS:
                started = time.perf_counter()
                await ingest_pdf(
                    db,
                    session_id=session_id,
                    filename=name,
                    path=DEMO_DIR / name,
                    embedder=embedder,
                    max_tokens=chunk_tokens,
                    overlap_tokens=OVERLAP[chunk_tokens],
                )
                print(f"  ingested {name} in {time.perf_counter() - started:.1f} s", flush=True)
        count = await db.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.session_id == session_id)
        )
        return int(count or 0)


async def run_setup(
    factory: async_sessionmaker[AsyncSession],
    setup: Setup,
    session_id: str,
    embedder: Embedder,
    reranker: Reranker | None,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    rows = []
    for item in items:
        query = item.get("standalone") or item["question"]
        async with factory() as db:
            started = time.perf_counter()
            results = await find_passages(
                db,
                query=query,
                session_id=session_id,
                embedder=embedder,
                k=K,
                reranker=reranker if setup.rerank else None,
                mode=setup.mode,
            )
            ms = (time.perf_counter() - started) * 1000
        passages = [(r.filename, r.page) for r in results]
        rank = first_match_rank(passages, item)
        rows.append(
            {
                "id": item["id"],
                "rank": rank,
                "recall": page_recall(passages, item),
                "ms": ms,
                "pages": passages,
            }
        )
    multi = [r for r, item in zip(rows, items, strict=True) if len(item["sources"]) > 1]
    return {
        "setup": setup.name,
        "embedder": setup.embedder,
        "chunk_tokens": setup.chunk_tokens,
        "mode": str(setup.mode),
        "rerank": setup.rerank,
        "questions": len(rows),
        "hit_rate": sum(r["rank"] is not None for r in rows) / len(rows),
        "mrr": sum(1 / r["rank"] for r in rows if r["rank"]) / len(rows),
        "file_recall_multi": (sum(r["recall"] for r in multi) / len(multi)) if multi else None,
        "search_ms_p50": statistics.median(r["ms"] for r in rows),
        "misses": [r["id"] for r in rows if r["rank"] is None],
        "per_question": rows,
    }


def markdown_table(results: list[dict[str, Any]]) -> str:
    lines = [
        "| Setup | Chunks | Hit rate@5 | MRR@5 | Search (median) |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in results:
        lines.append(
            f"| {r['setup']} | {r['chunks']} | {r['hit_rate']:.0%} | {r['mrr']:.2f} | "
            f"{r['search_ms_p50']:.0f} ms |"
        )
    return "\n".join(lines)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-gemini", action="store_true", help="local embeddings only")
    parser.add_argument("--rebuild", action="store_true", help="re-ingest every setup")
    parser.add_argument("--ci", action="store_true", help="default setup only; fail if worse")
    args = parser.parse_args()
    setups = [s for s in SETUPS if s.name == DEFAULT_SETUP] if args.ci else list(SETUPS)

    settings = get_settings()
    items = [i for i in load_gold() if i["type"] in ("document", "both") and i.get("sources")]
    print(f"{len(items)} questions with expected pages")

    engine = create_engine(settings.database_url)
    factory = create_session_factory(engine)
    embedders: dict[str, Embedder] = {
        "fastembed": CachedQueries(FastEmbedEmbedder(cache_dir=settings.models_cache_dir))
    }
    if not args.ci and not args.skip_gemini and settings.gemini_api_key:
        embedders["gemini"] = CachedQueries(
            GeminiEmbedder(settings.gemini_api_key, settings.gemini_embedding_model)
        )
    reranker = CrossEncoderReranker(settings.rerank_model, settings.models_cache_dir)

    results = []
    try:
        for setup in setups:
            if setup.embedder not in embedders:
                print(f"skip: {setup.name}")
                continue
            print(f"\n== {setup.name}", flush=True)
            session_id = f"eval:{setup.embedder}:{setup.chunk_tokens}"
            embedder = embedders[setup.embedder]
            chunks = await ensure_session(
                factory, session_id, embedder, setup.chunk_tokens, args.rebuild
            )
            # Warm-up search: the first call loads models; it should not count in the timing.
            await run_setup(factory, setup, session_id, embedder, reranker, items[:1])
            result = await run_setup(factory, setup, session_id, embedder, reranker, items)
            result["chunks"] = chunks
            results.append(result)
            print(
                f"  hit@5 {result['hit_rate']:.0%}  MRR {result['mrr']:.2f}  "
                f"search {result['search_ms_p50']:.0f} ms  "
                f"misses: {', '.join(result['misses']) or 'none'}",
                flush=True,
            )
            if not args.ci:
                save(results)  # after every setup, so a crash later keeps what was measured
    finally:
        await engine.dispose()

    if args.ci:
        hit_rate = results[0]["hit_rate"]
        print(f"CI check: hit rate@5 {hit_rate:.0%} (minimum {MIN_CI_HIT_RATE:.0%})")
        if hit_rate < MIN_CI_HIT_RATE:
            raise SystemExit(1)
        return
    print(f"\n{markdown_table(results)}\n\nSaved {save(results)}")


def save(results: list[dict[str, Any]]) -> Any:
    path = write_json("retrieval.json", {"k": K, "results": results})
    (path.parent / "retrieval.md").write_text(
        markdown_table(results) + "\n", encoding="utf-8", newline="\n"
    )
    return path


if __name__ == "__main__":
    asyncio.run(main())
