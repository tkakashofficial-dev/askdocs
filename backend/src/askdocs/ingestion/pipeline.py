"""Ingest one PDF: parse -> clean -> chunk -> embed -> store.

Two entry points:
- create_document() + process_document(): the API creates the row at once (status "processing")
  and processes the file in the background, so the upload request returns immediately.
- ingest_pdf(): both steps in one call (tests, scripts, demo loading).
"""

import asyncio
import logging
import uuid
from pathlib import Path

import pymupdf
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.db.models import Chunk, Document, DocumentStatus
from askdocs.embeddings import Embedder
from askdocs.ingestion.chunker import CHUNK_TOKENS, OVERLAP_TOKENS, TextChunk, chunk_pages
from askdocs.ingestion.cleaning import clean_text
from askdocs.ingestion.pdf_parser import PageText, parse_pdf

logger = logging.getLogger(__name__)


class IngestionError(Exception):
    """The file could not be turned into chunks. The message is safe to show to the user."""


def _parse_and_chunk(
    path: Path, embedder: Embedder, max_tokens: int, overlap_tokens: int, max_pages: int
) -> tuple[int, list[TextChunk], list[list[float]]]:
    try:
        with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
            page_count = pdf.page_count
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise IngestionError("This file is not a valid PDF.") from exc
    if page_count > max_pages:
        raise IngestionError(f"This PDF has {page_count} pages. The limit is {max_pages}.")

    pages = [PageText(p.page_number, clean_text(p.text)) for p in parse_pdf(path)]
    chunks = chunk_pages(
        pages, embedder.count_tokens, max_tokens=max_tokens, overlap_tokens=overlap_tokens
    )
    if not chunks:
        raise IngestionError(
            "No text found in this PDF. Scanned (image-only) PDFs are not supported."
        )
    vectors = embedder.embed_documents([c.content for c in chunks])
    return page_count, chunks, vectors


async def create_document(db: AsyncSession, *, session_id: str, filename: str) -> Document:
    document = Document(session_id=session_id, filename=filename, status=DocumentStatus.PROCESSING)
    db.add(document)
    await db.commit()
    return document


async def process_document(
    db: AsyncSession,
    document: Document,
    path: Path,
    embedder: Embedder,
    *,
    max_tokens: int = CHUNK_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
    max_pages: int = 300,
) -> Document:
    try:
        # Parsing and embedding are CPU-heavy and blocking. Running them in a worker thread keeps
        # the async event loop free for other requests (C#: like Task.Run for CPU-bound work).
        page_count, chunks, vectors = await asyncio.to_thread(
            _parse_and_chunk, path, embedder, max_tokens, overlap_tokens, max_pages
        )
        db.add_all(
            Chunk(
                document_id=document.id,
                session_id=document.session_id,
                page=chunk.page_number,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                embedding=vector,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        )
        document.status = DocumentStatus.READY
        document.page_count = page_count
        await db.commit()
    except Exception as exc:
        await db.rollback()
        document.status = DocumentStatus.FAILED
        # Only our own IngestionError messages reach the user; other errors could leak internals.
        document.error = str(exc)[:500] if isinstance(exc, IngestionError) else "Processing failed."
        await db.commit()
        raise
    return document


async def ingest_pdf(
    db: AsyncSession,
    *,
    session_id: str,
    filename: str,
    path: Path,
    embedder: Embedder,
    max_tokens: int = CHUNK_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
    max_pages: int = 300,
) -> Document:
    document = await create_document(db, session_id=session_id, filename=filename)
    return await process_document(
        db,
        document,
        path,
        embedder,
        max_tokens=max_tokens,
        overlap_tokens=overlap_tokens,
        max_pages=max_pages,
    )


async def run_ingestion_job(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    document_id: uuid.UUID,
    path: Path,
    max_pages: int,
) -> None:
    """Background job: process an uploaded PDF.

    On success the file is kept (the viewer shows its pages until the retention cleanup deletes it).
    On failure it is deleted at once.
    """
    processed = False
    try:
        async with session_factory() as db:
            document = await db.get(Document, document_id)
            if document is None:
                return
            await process_document(db, document, path, embedder, max_pages=max_pages)
            processed = True
    except IngestionError as exc:
        logger.info("Ingestion rejected document %s: %s", document_id, exc)
    except Exception:
        logger.exception("Ingestion failed for document %s", document_id)
    finally:
        if not processed:
            await asyncio.to_thread(path.unlink, missing_ok=True)
