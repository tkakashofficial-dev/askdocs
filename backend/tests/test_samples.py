"""Sample templates after a restart with an empty disk (Render free, Hugging Face Spaces)."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.db.models import Chunk, Document, DocumentStatus
from askdocs.samples import TEMPLATE_SESSION_ID, clone_pdf, repair_templates
from askdocs.viewer import stored_pdf_path
from tests.helpers import one_hot

pytestmark = pytest.mark.integration


async def test_repair_restores_missing_files_and_drops_stuck_templates(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    demo_dir, pdf_dir = tmp_path / "demo", tmp_path / "pdfs"
    demo_dir.mkdir()
    (demo_dir / "law.pdf").write_bytes(b"%PDF-1.7 sample")
    ready = Document(
        session_id=TEMPLATE_SESSION_ID, filename="law.pdf", status=DocumentStatus.READY
    )
    stuck = Document(
        session_id=TEMPLATE_SESSION_ID, filename="other.pdf", status=DocumentStatus.PROCESSING
    )
    db_session.add_all([ready, stuck])
    await db_session.commit()

    await repair_templates(db_session, demo_dir, pdf_dir)

    assert stored_pdf_path(pdf_dir, ready.id).read_bytes() == b"%PDF-1.7 sample"
    left = await db_session.scalars(
        select(Document.filename).where(Document.session_id == TEMPLATE_SESSION_ID)
    )
    assert list(left) == ["law.pdf"]


async def test_clone_uses_the_sample_file_when_the_disk_was_wiped(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    # A visitor clicks "Try sample files" right after a restart, before repair_templates has run.
    demo_dir, pdf_dir = tmp_path / "demo", tmp_path / "pdfs"
    demo_dir.mkdir()
    (demo_dir / "law.pdf").write_bytes(b"%PDF-1.7 sample")
    template = Document(
        session_id=TEMPLATE_SESSION_ID, filename="law.pdf", status=DocumentStatus.READY
    )
    db_session.add(template)
    await db_session.flush()
    db_session.add(
        Chunk(
            document_id=template.id,
            session_id=TEMPLATE_SESSION_ID,
            page=1,
            chunk_index=0,
            content="Annual leave is 30 days.",
            embedding=one_hot(0),
        )
    )
    await db_session.commit()

    copy = await clone_pdf(db_session, template, "visitor-session-1", pdf_dir, demo_dir)

    assert copy is not None
    assert stored_pdf_path(pdf_dir, copy.id).read_bytes() == b"%PDF-1.7 sample"
    contents = await db_session.scalars(
        select(Chunk.content).where(Chunk.session_id == "visitor-session-1")
    )
    assert list(contents) == ["Annual leave is 30 days."]

    # No sample file either: nothing to copy.
    (demo_dir / "law.pdf").unlink()
    assert await clone_pdf(db_session, template, "visitor-session-2", pdf_dir, demo_dir) is None
