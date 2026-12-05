"""Delete uploads older than the retention period (default 24 hours).

Runs as a background loop inside the API process. Demo documents (DEMO_SESSION_ID) are kept.
"""

import asyncio
import datetime as dt
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.db.models import Document, DocumentKind
from askdocs.samples import TEMPLATE_SESSION_ID
from askdocs.tables.store import database_path, drop_table
from askdocs.viewer import delete_stored_pdf

logger = logging.getLogger(__name__)

# The sample-file templates (askdocs/samples.py) are kept: visitors get copies of them.
DEMO_SESSION_ID = TEMPLATE_SESSION_ID
CHECK_EVERY_SECONDS = 30 * 60


async def delete_expired(
    session_factory: async_sessionmaker[AsyncSession],
    retention_hours: int,
    tables_dir: Path,
    pdf_dir: Path | None = None,
) -> int:
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(hours=retention_hours)
    async with session_factory() as db:
        expired = (
            await db.scalars(
                select(Document).where(
                    Document.created_at < cutoff, Document.session_id != DEMO_SESSION_ID
                )
            )
        ).all()
        for document in expired:
            if document.kind == DocumentKind.TABLE and document.table_name:
                db_path = database_path(tables_dir, document.session_id)
                await asyncio.to_thread(drop_table, db_path, document.table_name)
            if pdf_dir is not None:
                await asyncio.to_thread(delete_stored_pdf, pdf_dir, document.id)
            await db.delete(document)  # chunks are deleted by ON DELETE CASCADE
        await db.commit()
    return len(expired)


async def cleanup_loop(
    session_factory: async_sessionmaker[AsyncSession],
    retention_hours: int,
    tables_dir: Path,
    pdf_dir: Path,
) -> None:
    while True:
        try:
            deleted = await delete_expired(session_factory, retention_hours, tables_dir, pdf_dir)
            if deleted:
                logger.info("Deleted %d expired documents", deleted)
        except Exception:
            logger.exception("Cleanup failed")
        await asyncio.sleep(CHECK_EVERY_SECONDS)
