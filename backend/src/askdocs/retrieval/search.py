"""Hybrid search: vector (meaning) + keyword (exact words), fused with Reciprocal Rank Fusion.

    question ──► embed ──► vector search  (HNSW, cosine)   ──► top N ─┐
             └─────────► keyword search (tsvector, ts_rank) ──► top N ─┴─► RRF ──► top k

RRF score of a chunk = sum over both lists of 1 / (rrf_k + rank). It uses only ranks, so the
two very different score types (cosine distance vs ts_rank) never have to be compared.
rrf_k = 60 comes from the original RRF paper (Cormack et al., 2009); it softens the gap
between rank 1 and rank 2 so one list cannot dominate.
"""

import asyncio
import uuid
from dataclasses import dataclass
from enum import StrEnum

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.db.models import EMBEDDING_DIM
from askdocs.embeddings import Embedder


class SearchMode(StrEnum):
    HYBRID = "hybrid"
    VECTOR = "vector"
    KEYWORD = "keyword"


@dataclass(frozen=True, slots=True)
class SearchResult:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page: int
    chunk_index: int
    content: str
    score: float
    vector_rank: int | None  # None = not in the vector top N
    keyword_rank: int | None  # None = not in the keyword top N


# One SQL statement. Each CTE (WITH ... AS) is a named sub-query, like a local variable.
_HYBRID_SQL = text(
    """
    WITH vector_hits AS (
        SELECT id, ROW_NUMBER() OVER (ORDER BY distance) AS rank
        FROM (
            SELECT id, embedding <=> :query_embedding AS distance   -- <=> is cosine distance
            FROM chunks
            WHERE :use_vector AND session_id = :session_id
            ORDER BY distance                                       -- uses the HNSW index
            LIMIT :candidates
        ) AS nearest
    ),
    keyword_query AS (
        -- plainto_tsquery stems words and drops stop words, then joins them with AND (&).
        -- A question rarely contains every word of the answer, so we switch to OR (|);
        -- ts_rank_cd still ranks chunks that match more words (and closer together) higher.
        SELECT replace(plainto_tsquery('english', :query_text)::text, '&', '|')::tsquery AS query
    ),
    keyword_hits AS (
        SELECT id, ROW_NUMBER() OVER (ORDER BY ts_rank_cd(tsv, query) DESC) AS rank
        FROM chunks, keyword_query
        WHERE :use_keyword AND session_id = :session_id AND tsv @@ query   -- uses the GIN index
        ORDER BY ts_rank_cd(tsv, query) DESC
        LIMIT :candidates
    ),
    fused AS (
        SELECT COALESCE(v.id, k.id) AS id,
               COALESCE(1.0 / (:rrf_k + v.rank), 0.0)
             + COALESCE(1.0 / (:rrf_k + k.rank), 0.0) AS score,
               v.rank AS vector_rank,
               k.rank AS keyword_rank
        FROM vector_hits AS v
        FULL OUTER JOIN keyword_hits AS k ON v.id = k.id
    )
    SELECT c.id AS chunk_id, c.document_id, d.filename, c.page, c.chunk_index, c.content,
           f.score, f.vector_rank, f.keyword_rank
    FROM fused AS f
    JOIN chunks AS c ON c.id = f.id
    JOIN documents AS d ON d.id = c.document_id
    ORDER BY f.score DESC, c.chunk_index
    LIMIT :k
    """
).bindparams(bindparam("query_embedding", type_=Vector(EMBEDDING_DIM)))


async def search(
    db: AsyncSession,
    *,
    query: str,
    session_id: str,
    embedder: Embedder,
    k: int = 5,
    mode: SearchMode = SearchMode.HYBRID,
    candidates: int = 20,
    rrf_k: int = 60,
) -> list[SearchResult]:
    """Return the top-k chunks for a question, only from this session's documents."""
    if not query.strip():
        raise ValueError("query must not be empty")

    use_vector = mode in (SearchMode.HYBRID, SearchMode.VECTOR)
    use_keyword = mode in (SearchMode.HYBRID, SearchMode.KEYWORD)
    # Embedding is CPU work: run it in a worker thread so the event loop stays free.
    query_embedding = (
        await asyncio.to_thread(embedder.embed_query, query)
        if use_vector
        else [0.0] * EMBEDDING_DIM
    )

    # pgvector 0.8+: with a WHERE filter, HNSW may return fewer than LIMIT rows (it finds the
    # nearest ef_search rows first, then filters). Iterative scan keeps searching until LIMIT
    # rows pass the filter. SET LOCAL lasts only for this transaction.
    await db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    rows = await db.execute(
        _HYBRID_SQL,
        {
            "query_embedding": query_embedding,
            "query_text": query,
            "session_id": session_id,
            "use_vector": use_vector,
            "use_keyword": use_keyword,
            "candidates": candidates,
            "rrf_k": rrf_k,
            "k": k,
        },
    )
    return [
        SearchResult(
            chunk_id=row.chunk_id,
            document_id=row.document_id,
            filename=row.filename,
            page=row.page,
            chunk_index=row.chunk_index,
            content=row.content,
            score=float(row.score),
            vector_rank=row.vector_rank,
            keyword_rank=row.keyword_rank,
        )
        for row in rows
    ]
