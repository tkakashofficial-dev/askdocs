"""Template repair after a restart with an empty disk (Hugging Face Spaces)."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.db.models import Document, DocumentStatus
from askdocs.samples import TEMPLATE_SESSION_ID, repair_templates
from askdocs.viewer import stored_pdf_path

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
