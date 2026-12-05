"""Upload, list, check and delete documents. Every query is filtered by the caller's session."""

import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile, status
from sqlalchemy import select

from askdocs.api.deps import AppSettings, DbSession, EmbedderDep, SessionFactory, SessionId
from askdocs.api.schemas import DocumentOut
from askdocs.db.models import Document, DocumentKind
from askdocs.ingestion.pipeline import create_document, run_ingestion_job
from askdocs.ingestion.tables import run_table_job
from askdocs.tables.store import database_path, drop_table

router = APIRouter(prefix="/documents", tags=["documents"])

_READ_CHUNK = 1024 * 1024
SUPPORTED = ".pdf, .csv, .xlsx"


def _save(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


async def _read_limited(file: UploadFile, max_bytes: int) -> bytes:
    """Read the upload but stop as soon as it passes the size limit (never load a huge file)."""
    data = bytearray()
    while chunk := await file.read(_READ_CHUNK):
        data.extend(chunk)
        if len(data) > max_bytes:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE, f"File is larger than {max_bytes // 2**20} MB."
            )
    return bytes(data)


def _check_signature(suffix: str, data: bytes) -> None:
    """Check the real file content, not just the name."""
    ok = {
        ".pdf": data.startswith(b"%PDF-"),
        ".xlsx": data.startswith(b"PK\x03\x04"),  # XLSX files are ZIP archives
        ".csv": b"\x00" not in data[:8192],  # text, not binary
    }[suffix]
    if not ok:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"This file is not a valid {suffix[1:].upper()}.",
        )


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: UploadFile,
    background: BackgroundTasks,
    session_id: SessionId,
    db: DbSession,
    settings: AppSettings,
    session_factory: SessionFactory,
    embedder: EmbedderDep,
) -> DocumentOut:
    filename = (file.filename or "").strip()
    suffix = Path(filename).suffix.lower()
    if suffix not in (".pdf", ".csv", ".xlsx"):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"Supported file types: {SUPPORTED}."
        )
    data = await _read_limited(file, settings.max_upload_mb * 2**20)
    _check_signature(suffix, data)

    document = await create_document(db, session_id=session_id, filename=filename[:255])
    if suffix != ".pdf":
        document.kind = DocumentKind.TABLE
        await db.commit()
    path = settings.upload_dir / f"{document.id}{suffix}"
    await asyncio.to_thread(_save, path, data)

    # 202 Accepted: the work continues after the response. The client polls GET /documents/{id}.
    if suffix == ".pdf":
        background.add_task(
            run_ingestion_job, session_factory, embedder, document.id, path, settings.max_pdf_pages
        )
    else:
        background.add_task(
            run_table_job,
            session_factory,
            document.id,
            path,
            settings.tables_dir,
            settings.max_table_rows,
        )
    return DocumentOut.model_validate(document)


@router.get("")
async def list_documents(session_id: SessionId, db: DbSession) -> list[DocumentOut]:
    rows = await db.scalars(
        select(Document)
        .where(Document.session_id == session_id)
        .order_by(Document.created_at.desc())
    )
    return [DocumentOut.model_validate(d) for d in rows]


async def _get_owned(db: DbSession, session_id: str, document_id: uuid.UUID) -> Document:
    document = await db.get(Document, document_id)
    # Another session's document gets the same 404 as a missing one: no information leaks.
    if document is None or document.session_id != session_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document


@router.get("/{document_id}")
async def get_document(document_id: uuid.UUID, session_id: SessionId, db: DbSession) -> DocumentOut:
    return DocumentOut.model_validate(await _get_owned(db, session_id, document_id))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID, session_id: SessionId, db: DbSession, settings: AppSettings
) -> None:
    document = await _get_owned(db, session_id, document_id)
    if document.kind == DocumentKind.TABLE and document.table_name:
        db_path = database_path(settings.tables_dir, session_id)
        await asyncio.to_thread(drop_table, db_path, document.table_name)
    await db.delete(document)
    await db.commit()
