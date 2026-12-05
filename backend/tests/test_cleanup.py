import datetime as dt
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.cleanup import DEMO_SESSION_ID, delete_expired
from askdocs.db.models import Chunk, Document
from askdocs.ingestion.pipeline import ingest_pdf
from tests.helpers import FakeEmbedder, make_pdf

pytestmark = pytest.mark.integration


async def test_old_uploads_are_deleted_but_demo_files_are_kept(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", ["Some text."])
    for session_id in ("old-session", "new-session", DEMO_SESSION_ID):
        await ingest_pdf(
            db_session, session_id=session_id, filename="a.pdf", path=pdf, embedder=FakeEmbedder()
        )
    two_days_ago = dt.datetime.now(dt.UTC) - dt.timedelta(hours=48)
    await db_session.execute(
        update(Document)
        .where(Document.session_id.in_(["old-session", DEMO_SESSION_ID]))
        .values(created_at=two_days_ago)
    )
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    deleted = await delete_expired(factory, retention_hours=24, tables_dir=tmp_path)

    assert deleted == 1
    remaining = set(await db_session.scalars(select(Document.session_id)))
    assert remaining == {"new-session", DEMO_SESSION_ID}
    chunk_sessions = set(await db_session.scalars(select(Chunk.session_id)))
    assert "old-session" not in chunk_sessions  # chunks went with their document (CASCADE)
