"""One-click sample files, so visitors can try AskDocs without their own documents.

The files describe a fictional company. They are copied into the caller's session and processed
like normal uploads (same pipeline, same 24-hour cleanup).
"""

import asyncio

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from sqlalchemy import select

from askdocs.api.deps import AppSettings, DbSession, EmbedderDep, SessionFactory, SessionId
from askdocs.api.routes.documents import start_processing
from askdocs.api.schemas import DocumentOut
from askdocs.db.models import Document, DocumentStatus

router = APIRouter(prefix="/demo", tags=["demo"])

DEMO_FILES = ("brightline-handbook.pdf", "brightline-leave-records.csv")


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def load_demo(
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
    for name in DEMO_FILES:
        if name in existing:
            continue
        path = settings.demo_dir / name
        if not path.exists():
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sample files are missing.")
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
