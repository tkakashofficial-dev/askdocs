"""Upload, list, preview and delete documents. Every query is filtered by the caller's session."""

import asyncio
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.api.deps import AppSettings, DbSession, EmbedderDep, SessionFactory, SessionId
from askdocs.api.limits import limiter, upload_limit
from askdocs.api.schemas import DocumentOut, HighlightsOut
from askdocs.config import Settings
from askdocs.db.models import Chunk, Document, DocumentKind, DocumentStatus
from askdocs.embeddings import Embedder
from askdocs.ingestion.pipeline import create_document, run_ingestion_job
from askdocs.ingestion.tables import run_table_job
from askdocs.tables.store import database_path, drop_table
from askdocs.viewer import delete_stored_pdf, find_highlights, render_page, stored_pdf_path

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


async def start_processing(
    db: AsyncSession,
    *,
    filename: str,
    data: bytes,
    session_id: str,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    background: BackgroundTasks,
) -> Document:
    """Create the document row, save the file and schedule its processing (uploads and demo)."""
    suffix = Path(filename).suffix.lower()
    document = await create_document(db, session_id=session_id, filename=filename[:255])
    if suffix == ".pdf":
        path = stored_pdf_path(settings.pdf_dir, document.id)
    else:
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
    return document


@router.post("", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit(upload_limit)
async def upload_document(
    request: Request,  # used by the rate limiter (client IP)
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

    document = await start_processing(
        db,
        filename=filename,
        data=data,
        session_id=session_id,
        settings=settings,
        session_factory=session_factory,
        embedder=embedder,
        background=background,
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
    else:
        await asyncio.to_thread(delete_stored_pdf, settings.pdf_dir, document.id)
    await db.delete(document)
    await db.commit()


def _viewable_pdf(document: Document, page: int, settings: Settings) -> Path:
    if (
        document.kind != DocumentKind.PDF
        or document.status != DocumentStatus.READY
        or not 1 <= page <= (document.page_count or 0)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page not found.")
    path = stored_pdf_path(settings.pdf_dir, document.id)
    if not path.exists():
        # Files uploaded before page previews existed were deleted after processing.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The original file is no longer available.")
    return path


@router.get(
    "/{document_id}/pages/{page}",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}, "description": "The page as a PNG image."}},
)
async def page_image(
    document_id: uuid.UUID, page: int, session_id: SessionId, db: DbSession, settings: AppSettings
) -> Response:
    document = await _get_owned(db, session_id, document_id)
    path = _viewable_pdf(document, page, settings)
    png = await asyncio.to_thread(render_page, path, page)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{document_id}/highlights")
async def chunk_highlights(
    document_id: uuid.UUID,
    chunk_id: uuid.UUID,
    session_id: SessionId,
    db: DbSession,
    settings: AppSettings,
    focus: Annotated[str | None, Query(max_length=2000)] = None,
) -> HighlightsOut:
    """Where a cited chunk sits on its page. `focus`: the answer sentences that cite it."""
    document = await _get_owned(db, session_id, document_id)
    chunk = await db.get(Chunk, chunk_id)
    if chunk is None or chunk.document_id != document.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Passage not found.")
    path = _viewable_pdf(document, chunk.page, settings)
    boxes = await asyncio.to_thread(find_highlights, path, chunk.page, chunk.content, focus)
    return HighlightsOut(page=chunk.page, page_count=document.page_count or 0, boxes=boxes)
