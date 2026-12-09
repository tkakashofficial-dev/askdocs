"""One-click sample files, so visitors can try AskDocs without their own documents.

Samples: a fictional company handbook (PDF) and its leave records (CSV), plus the public text of
the UAE Labour Law (PDF). They live in the caller's session like normal uploads (same 24-hour
cleanup). Sample PDFs are copied from a template that was processed once (askdocs/samples.py),
so they are ready at once; the small CSV goes through the normal table pipeline.
"""

import asyncio

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from sqlalchemy import select

from askdocs.api.deps import AppSettings, DbSession, EmbedderDep, SessionFactory, SessionId
from askdocs.api.limits import limiter, upload_limit
from askdocs.api.routes.documents import start_processing
from askdocs.api.schemas import DocumentOut
from askdocs.db.models import Document, DocumentStatus
from askdocs.samples import SAMPLE_FILES, build_template, clone_pdf, find_template

router = APIRouter(prefix="/demo", tags=["demo"])


@router.post("", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit(upload_limit)
async def load_demo(
    request: Request,  # used by the rate limiter (client IP)
    background: BackgroundTasks,
    session_id: SessionId,
    db: DbSession,
    settings: AppSettings,
    session_factory: SessionFactory,
    embedder: EmbedderDep,
) -> list[DocumentOut]:
    """Add the sample files to this session. Files the session already has are skipped."""
    existing = set(
        await db.scalars(
            select(Document.filename).where(
                Document.session_id == session_id, Document.status != DocumentStatus.FAILED
            )
        )
    )
    created: list[DocumentOut] = []
    for name in SAMPLE_FILES:
        if name in existing:
            continue
        path = settings.demo_dir / name
        if not path.exists():
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sample files are missing.")
        if name.endswith(".pdf"):
            template = await find_template(db, name)
            copy = (
                await clone_pdf(db, template, session_id, settings.pdf_dir, settings.demo_dir)
                if template
                else None
            )
            if copy is not None:
                created.append(DocumentOut.model_validate(copy))
                continue
            # No template yet: build one for the next visitors (skipped if one is already running).
            background.add_task(
                build_template,
                session_factory,
                embedder,
                path,
                settings.pdf_dir,
                settings.max_pdf_pages,
            )
        data = await asyncio.to_thread(path.read_bytes)
        document = await start_processing(
            db,
            filename=name,
            data=data,
            session_id=session_id,
            settings=settings,
            session_factory=session_factory,
            embedder=embedder,
            background=background,
        )
        created.append(DocumentOut.model_validate(document))
    return created
