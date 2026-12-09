"""Sample files: each PDF is processed once, then copied into every visitor's session.

Processing the 38-page sample law PDF takes about 30 s (parsing + embeddings on CPU). Doing that
for every visitor would make "Try sample files" slow, so each sample PDF is processed once into a
hidden template session. A visitor's copy is then one SQL `INSERT ... SELECT` of the finished
chunks (embeddings included) plus a copy of the PDF file: instant.
C#: like caching an expensive computed result once and cloning it per tenant.

The template session id contains ":", which the API's session-id check rejects, so no browser can
read or delete the templates. The cleanup job skips it.
"""

import asyncio
import logging
import shutil
import uuid
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.db.models import Document, DocumentKind, DocumentStatus
from askdocs.embeddings import Embedder
from askdocs.ingestion.chunker import CHUNK_TOKENS
from askdocs.ingestion.pipeline import create_document, run_ingestion_job
from askdocs.viewer import stored_pdf_path

logger = logging.getLogger(__name__)

# The chunk size is part of the name: after a chunk-size change the templates are rebuilt, and the
# old ones are removed by the normal 24-hour cleanup.
TEMPLATE_SESSION_ID = f"askdocs:samples:c{CHUNK_TOKENS}"

# Order matters: the UI lists the newest first.
SAMPLE_FILES = ("uae-labour-law.pdf", "brightline-handbook.pdf", "brightline-leave-records.csv")


async def find_template(db: AsyncSession, filename: str) -> Document | None:
    """The newest finished template of a sample PDF, if there is one."""
    return await db.scalar(
        select(Document)
        .where(
            Document.session_id == TEMPLATE_SESSION_ID,
            Document.filename == filename,
            Document.status == DocumentStatus.READY,
        )
        .order_by(Document.created_at.desc())
        .limit(1)
    )


async def template_in_progress(db: AsyncSession, filename: str) -> bool:
    found = await db.scalar(
        select(Document.id).where(
            Document.session_id == TEMPLATE_SESSION_ID,
            Document.filename == filename,
            Document.status == DocumentStatus.PROCESSING,
        )
    )
    return found is not None


def _copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


async def clone_pdf(
    db: AsyncSession, template: Document, session_id: str, pdf_dir: Path, demo_dir: Path
) -> Document | None:
    """Copy a processed sample PDF into a session. None if its file cannot be found."""
    source = stored_pdf_path(pdf_dir, template.id)
    if not source.exists():
        # The host wiped its disk on restart (Render free, Hugging Face) and repair_templates has
        # not put the file back yet. The sample file has the same bytes, so use it directly.
        source = demo_dir / template.filename
        if not source.exists():
            return None
    copy = Document(
        session_id=session_id,
        filename=template.filename,
        kind=DocumentKind.PDF,
        status=DocumentStatus.READY,
        page_count=template.page_count,
    )
    db.add(copy)
    await db.flush()  # assigns copy.id
    await asyncio.to_thread(_copy_file, source, stored_pdf_path(pdf_dir, copy.id))
    # New ids and the visitor's session id; content and embeddings are reused as they are.
    # tsv is a generated column, so Postgres fills it in.
    await db.execute(
        text(
            "INSERT INTO chunks"
            " (id, document_id, session_id, page, chunk_index, content, embedding)"
            " SELECT gen_random_uuid(), :copy_id, :session_id, page, chunk_index, content,"
            " embedding FROM chunks WHERE document_id = :template_id"
        ),
        {"copy_id": copy.id, "session_id": session_id, "template_id": template.id},
    )
    await db.commit()
    await db.refresh(copy)
    return copy


async def build_template(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    sample_path: Path,
    pdf_dir: Path,
    max_pages: int,
) -> uuid.UUID | None:
    """Process one sample PDF into the template session (skipped if one exists or is running)."""
    async with session_factory() as db:
        name = sample_path.name
        if await find_template(db, name) or await template_in_progress(db, name):
            return None
        document = await create_document(db, session_id=TEMPLATE_SESSION_ID, filename=name)
        document_id = document.id
    target = stored_pdf_path(pdf_dir, document_id)
    await asyncio.to_thread(_copy_file, sample_path, target)
    await run_ingestion_job(session_factory, embedder, document_id, target, max_pages)
    return document_id


async def warm_templates(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    demo_dir: Path,
    pdf_dir: Path,
    max_pages: int,
) -> None:
    """At startup: make sure every sample PDF has a template, so the first visitor is fast too."""
    async with session_factory() as db:
        await repair_templates(db, demo_dir, pdf_dir)
    for name in SAMPLE_FILES:
        if not name.endswith(".pdf") or not (demo_dir / name).exists():
            continue
        try:
            await build_template(session_factory, embedder, demo_dir / name, pdf_dir, max_pages)
        except Exception:
            logger.warning("Could not prepare the sample file %s", name, exc_info=True)


async def repair_templates(db: AsyncSession, demo_dir: Path, pdf_dir: Path) -> None:
    """Fix templates after a restart (runs before the server takes requests).

    Some hosts (Hugging Face Spaces) start every restart with an empty disk while the database
    keeps its rows. A template whose PDF file is gone gets the sample file back: same bytes, so
    its chunks and page numbers still match. A template left in "processing" (the server stopped
    while building it) is deleted, so it is built again.
    """
    templates = await db.scalars(select(Document).where(Document.session_id == TEMPLATE_SESSION_ID))
    for template in templates:
        if template.status == DocumentStatus.PROCESSING:
            await db.delete(template)
            continue
        target = stored_pdf_path(pdf_dir, template.id)
        source = demo_dir / template.filename
        if template.status == DocumentStatus.READY and not target.exists() and source.exists():
            await asyncio.to_thread(_copy_file, source, target)
    await db.commit()
