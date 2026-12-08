"""FastAPI application factory.

Run locally:  uv run uvicorn askdocs.api.app:app --reload
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from askdocs import __version__
from askdocs.api import limits
from askdocs.api.routes import chat, demo, documents, health, stats
from askdocs.cleanup import cleanup_loop
from askdocs.config import Settings, get_settings
from askdocs.db.session import create_engine, create_session_factory
from askdocs.embeddings import Embedder, build_embedder
from askdocs.llm import LLM, LLMNotConfiguredError, build_llm
from askdocs.retrieval.rerank import CrossEncoderReranker
from askdocs.samples import warm_templates

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    embedder: Embedder | None = None,
    llm: LLM | None = None,
    fast_llm: LLM | None = None,
    background_jobs: bool = True,
) -> FastAPI:
    """background_jobs: the cleanup loop and the sample-file warm-up (tests turn them off)."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Startup: create shared objects once (C#: singletons registered at startup).
        engine = create_engine(settings.database_url)
        session_factory = create_session_factory(engine)
        app.state.settings = settings
        app.state.session_factory = session_factory
        app.state.embedder = embedder or await asyncio.to_thread(build_embedder, settings)
        app.state.reranker = (
            await asyncio.to_thread(
                CrossEncoderReranker, settings.rerank_model, settings.models_cache_dir
            )
            if settings.rerank
            else None
        )
        try:
            app.state.llm = llm or build_llm(settings)
            app.state.fast_llm = fast_llm or (llm if llm else build_llm(settings, fast=True))
        except LLMNotConfiguredError:
            logger.warning("No LLM API key set: chat answers are disabled until one is added.")
            app.state.llm = None
            app.state.fast_llm = None
        jobs: list[asyncio.Task[None]] = []
        if background_jobs:
            # Process the sample PDFs once, so "Try sample files" is instant for every visitor.
            jobs.append(
                asyncio.create_task(
                    warm_templates(
                        session_factory,
                        app.state.embedder,
                        settings.demo_dir,
                        settings.pdf_dir,
                        settings.max_pdf_pages,
                    )
                )
            )
            if settings.retention_hours > 0:
                jobs.append(
                    asyncio.create_task(
                        cleanup_loop(
                            session_factory,
                            settings.retention_hours,
                            settings.tables_dir,
                            settings.pdf_dir,
                        )
                    )
                )
        yield
        for job in jobs:
            job.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await job
        await engine.dispose()

    app = FastAPI(title="AskDocs API", version=__version__, lifespan=lifespan)
    limits.configure(settings)
    app.state.limiter = limits.limiter
    app.add_exception_handler(RateLimitExceeded, limits.rate_limit_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )
    for router in (health.router, documents.router, demo.router, chat.router, stats.router):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
