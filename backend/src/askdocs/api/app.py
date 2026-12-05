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

from askdocs import __version__
from askdocs.api.routes import chat, demo, documents, health
from askdocs.cleanup import cleanup_loop
from askdocs.config import Settings, get_settings
from askdocs.db.session import create_engine, create_session_factory
from askdocs.embeddings import Embedder, FastEmbedEmbedder
from askdocs.llm import LLM, LLMNotConfiguredError, build_llm

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    embedder: Embedder | None = None,
    llm: LLM | None = None,
    fast_llm: LLM | None = None,
    run_cleanup: bool = True,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Startup: create shared objects once (C#: singletons registered at startup).
        engine = create_engine(settings.database_url)
        session_factory = create_session_factory(engine)
        app.state.settings = settings
        app.state.session_factory = session_factory
        app.state.embedder = embedder or await asyncio.to_thread(
            FastEmbedEmbedder, cache_dir=settings.models_cache_dir
        )
        try:
            app.state.llm = llm or build_llm(settings)
            app.state.fast_llm = fast_llm or (llm if llm else build_llm(settings, fast=True))
        except LLMNotConfiguredError:
            logger.warning("No LLM API key set: chat answers are disabled until one is added.")
            app.state.llm = None
            app.state.fast_llm = None
        cleanup = None
        if run_cleanup and settings.retention_hours > 0:
            cleanup = asyncio.create_task(
                cleanup_loop(
                    session_factory,
                    settings.retention_hours,
                    settings.tables_dir,
                    settings.pdf_dir,
                )
            )
        yield
        if cleanup:
            cleanup.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cleanup
        await engine.dispose()

    app = FastAPI(title="AskDocs API", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )
    for router in (health.router, documents.router, demo.router, chat.router):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
