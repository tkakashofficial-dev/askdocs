"""Background job for CSV / Excel uploads: load into the session's DuckDB file."""

import asyncio
import logging
import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.db.models import Document, DocumentStatus
from askdocs.tables.store import (
    TableError,
    database_path,
    import_table,
    list_table_names,
    table_name_from_filename,
)

logger = logging.getLogger(__name__)


def _load(db_path: Path, filename: str, file_path: Path, max_rows: int) -> tuple[str, int]:
    name = table_name_from_filename(filename, list_table_names(db_path))
    return name, import_table(db_path, name, file_path, max_rows)


async def run_table_job(
    session_factory: async_sessionmaker[AsyncSession],
    document_id: uuid.UUID,
    path: Path,
    tables_dir: Path,
    max_rows: int,
) -> None:
    try:
        async with session_factory() as db:
            document = await db.get(Document, document_id)
            if document is None:
                return
            db_path = database_path(tables_dir, document.session_id)
            try:
                name, rows = await asyncio.to_thread(
                    _load, db_path, document.filename, path, max_rows
                )
            except TableError as exc:
                document.status, document.error = DocumentStatus.FAILED, str(exc)
            except Exception:
                logger.exception("Table import failed for document %s", document_id)
                document.status, document.error = DocumentStatus.FAILED, "Processing failed."
            else:
                document.status = DocumentStatus.READY
                document.table_name, document.row_count = name, rows
            await db.commit()
    finally:
        await asyncio.to_thread(path.unlink, missing_ok=True)
