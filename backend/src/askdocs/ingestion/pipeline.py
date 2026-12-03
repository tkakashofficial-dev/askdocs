"""Ingest one PDF: parse -> clean -> chunk -> embed -> store."""

import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.db.models import Chunk, Document, DocumentStatus
from askdocs.embeddings import Embedder
from askdocs.ingestion.chunker import TextChunk, chunk_pages
from askdocs.ingestion.cleaning import clean_text
from askdocs.ingestion.pdf_parser import PageText, parse_pdf


class IngestionError(Exception):
    """The file could not be turned into chunks (e.g. no text in it)."""


def _parse_and_chunk(
    path: Path, embedder: Embedder, max_tokens: int, overlap_tokens: int
) -> tuple[int, list[TextChunk], list[list[float]]]:
    pages = [PageText(p.page_number, clean_text(p.text)) for p in parse_pdf(path)]
    chunks = chunk_pages(
        pages, embedder.count_tokens, max_tokens=max_tokens, overlap_tokens=overlap_tokens
    )
    if not chunks:
        raise IngestionError(
            "No text found in this PDF. Scanned (image-only) PDFs are not supported."
        )
    vectors = embedder.embed_documents([c.content for c in chunks])
    return len(pages), chunks, vectors


async def ingest_pdf(
    db: AsyncSession,
    *,
    session_id: str,
    filename: str,
    path: Path,
    embedder: Embedder,
    max_tokens: int = 400,
    overlap_tokens: int = 60,
) -> Document:
    document = Document(session_id=session_id, filename=filename, status=DocumentStatus.PROCESSING)
    db.add(document)
    await db.commit()

    try:
        # Parsing and embedding are CPU-heavy and blocking. Running them in a worker thread keeps
        # the async event loop free for other requests (C#: like Task.Run for CPU-bound work).
        page_count, chunks, vectors = await asyncio.to_thread(
            _parse_and_chunk, path, embedder, max_tokens, overlap_tokens
        )
        db.add_all(
            Chunk(
                document_id=document.id,
                session_id=session_id,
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
        document.error = str(exc)[:500]
        await db.commit()
        raise
    return document
