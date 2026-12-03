"""Upload, list, check and delete documents. Every query is filtered by the caller's session."""

import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile, status
from sqlalchemy import select

from askdocs.api.deps import AppSettings, DbSession, EmbedderDep, SessionFactory, SessionId
from askdocs.api.schemas import DocumentOut
from askdocs.db.models import Document
from askdocs.ingestion.pipeline import create_document, run_ingestion_job

router = APIRouter(prefix="/documents", tags=["documents"])

_READ_CHUNK = 1024 * 1024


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
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF files are supported.")
    data = await _read_limited(file, settings.max_upload_mb * 2**20)
    if not data.startswith(b"%PDF-"):  # check the real file signature, not just the name
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "This file is not a valid PDF.")

    document = await create_document(db, session_id=session_id, filename=filename[:255])

    path = settings.upload_dir / f"{document.id}.pdf"
    await asyncio.to_thread(_save, path, data)

    # 202 Accepted: the work continues after the response. The client polls GET /documents/{id}.
    background.add_task(
        run_ingestion_job, session_factory, embedder, document.id, path, settings.max_pdf_pages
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
async def delete_document(document_id: uuid.UUID, session_id: SessionId, db: DbSession) -> None:
    await db.delete(await _get_owned(db, session_id, document_id))
    await db.commit()
