"""Hybrid search on real Postgres with hand-made vectors, so expected ranks are known."""

from collections.abc import Sequence

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.db.models import Chunk, Document, DocumentStatus
from askdocs.retrieval.search import SearchMode, search
from tests.helpers import StubEmbedder, one_hot

pytestmark = pytest.mark.integration


async def add_document(
    db: AsyncSession, session_id: str, chunks: Sequence[tuple[str, list[float]]]
) -> None:
    document = Document(session_id=session_id, filename="law.pdf", status=DocumentStatus.READY)
    document.chunks = [
        Chunk(session_id=session_id, page=i + 1, chunk_index=i, content=content, embedding=vector)
        for i, (content, vector) in enumerate(chunks)
    ]
    db.add(document)
    await db.commit()


# Query vector: closest to A (index 0), then B (index 1), then C (index 2).
QUERY_VECTOR = [1.0, 0.5, *[0.0] * 382]
A = ("Annual leave is 30 days per year.", one_hot(0))
B = ("The probation period is six months.", one_hot(1))
C = ("Probation rules apply to new staff only.", one_hot(2))


async def test_vector_mode_ranks_by_meaning(db_session: AsyncSession) -> None:
    await add_document(db_session, "s1", [A, B, C])

    results = await search(
        db_session,
        query="probation period",
        session_id="s1",
        embedder=StubEmbedder(QUERY_VECTOR),
        mode=SearchMode.VECTOR,
    )

    assert [r.content for r in results] == [A[0], B[0], C[0]]
    assert [r.vector_rank for r in results] == [1, 2, 3]
    assert all(r.keyword_rank is None for r in results)


async def test_keyword_mode_finds_exact_terms(db_session: AsyncSession) -> None:
    await add_document(
        db_session,
        "s1",
        [
            ("Article 28. Overtime is paid at 125 percent.", one_hot(0)),
            ("Article 29. Sick leave is up to 90 days.", one_hot(1)),
            ("Article 30. Maternity leave is 60 days.", one_hot(2)),
        ],
    )
    embedder = StubEmbedder(QUERY_VECTOR)

    results = await search(
        db_session,
        query="What does Article 29 say?",
        session_id="s1",
        embedder=embedder,
        mode=SearchMode.KEYWORD,
    )
    no_match = await search(
        db_session, query="helicopter", session_id="s1", embedder=embedder, mode=SearchMode.KEYWORD
    )

    assert results[0].content.startswith("Article 29.")
    assert no_match == []


async def test_hybrid_rewards_chunks_found_by_both_searches(db_session: AsyncSession) -> None:
    # Vector ranks:  A=1, B=2, C=3.   Keyword ranks ("probation period"): B=1, C=2, A=none.
    # RRF (k=60):    B = 1/62 + 1/61 = 0.0325
    #                C = 1/63 + 1/62 = 0.0320
    #                A = 1/61        = 0.0164   <- first in one list only, so it ends last.
    await add_document(db_session, "s1", [A, B, C])

    results = await search(
        db_session, query="probation period", session_id="s1", embedder=StubEmbedder(QUERY_VECTOR)
    )

    assert [r.content for r in results] == [B[0], C[0], A[0]]
    assert [(r.vector_rank, r.keyword_rank) for r in results] == [(2, 1), (3, 2), (1, None)]
    assert results[0].score == pytest.approx(1 / 62 + 1 / 61)


async def test_results_only_come_from_the_callers_session(db_session: AsyncSession) -> None:
    await add_document(db_session, "s1", [A])
    await add_document(db_session, "s2", [("Annual leave is 30 days per year.", one_hot(0))] * 3)
    embedder = StubEmbedder(QUERY_VECTOR)

    s1 = await search(db_session, query="annual leave", session_id="s1", embedder=embedder)
    s3 = await search(db_session, query="annual leave", session_id="s3", embedder=embedder)

    assert len(s1) == 1
    assert s3 == []


async def test_k_limits_results_and_empty_query_is_rejected(db_session: AsyncSession) -> None:
    await add_document(db_session, "s1", [A, B, C])
    embedder = StubEmbedder(QUERY_VECTOR)

    assert (
        len(await search(db_session, query="leave", session_id="s1", embedder=embedder, k=2)) == 2
    )
    with pytest.raises(ValueError, match="empty"):
        await search(db_session, query="   ", session_id="s1", embedder=embedder)
