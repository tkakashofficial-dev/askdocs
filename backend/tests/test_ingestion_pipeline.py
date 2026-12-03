from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.db.models import Chunk, Document, DocumentStatus
from askdocs.ingestion.pipeline import IngestionError, ingest_pdf
from tests.helpers import FakeEmbedder, make_pdf

pytestmark = pytest.mark.integration


async def test_ingest_pdf_stores_chunks_with_pages(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    pdf = make_pdf(
        tmp_path / "law.pdf",
        ["Article 1. Annual leave is 30 days.", "Article 2. Probation is six months."],
    )

    document = await ingest_pdf(
        db_session, session_id="s1", filename="law.pdf", path=pdf, embedder=FakeEmbedder()
    )

    assert document.status == DocumentStatus.READY
    assert document.page_count == 2
    rows = (await db_session.execute(select(Chunk).order_by(Chunk.chunk_index))).scalars().all()
    assert [(r.page, r.session_id) for r in rows] == [(1, "s1"), (2, "s1")]
    assert len(rows[0].embedding) == 384
    # Postgres filled the generated tsvector column, so keyword search works.
    match = await db_session.scalar(
        select(func.count())
        .select_from(Chunk)
        .where(Chunk.tsv.op("@@")(func.plainto_tsquery("english", "probation")))
    )
    assert match == 1


async def test_pdf_without_text_is_marked_failed(db_session: AsyncSession, tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "scan.pdf", [""])

    with pytest.raises(IngestionError):
        await ingest_pdf(
            db_session, session_id="s1", filename="scan.pdf", path=pdf, embedder=FakeEmbedder()
        )

    document = await db_session.scalar(select(Document).where(Document.filename == "scan.pdf"))
    assert document is not None
    assert document.status == DocumentStatus.FAILED
    assert document.error is not None and "No text" in document.error
    assert await db_session.scalar(text("SELECT count(*) FROM chunks")) == 0
