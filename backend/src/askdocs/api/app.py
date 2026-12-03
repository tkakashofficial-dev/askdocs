"""FastAPI application factory.

Run locally:  uv run uvicorn askdocs.api.app:app --reload
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from askdocs import __version__
from askdocs.api.routes import chat, documents, health
from askdocs.config import Settings, get_settings
from askdocs.db.session import create_engine, create_session_factory
from askdocs.embeddings import Embedder, FastEmbedEmbedder
from askdocs.llm import ChatModel, LLMNotConfiguredError, build_chat_model

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    embedder: Embedder | None = None,
    llm: ChatModel | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Startup: create shared objects once (C#: singletons registered at startup).
        engine = create_engine(settings.database_url)
        app.state.settings = settings
        app.state.session_factory = create_session_factory(engine)
        app.state.embedder = embedder or await asyncio.to_thread(
            FastEmbedEmbedder, cache_dir=settings.models_cache_dir
        )
        try:
            app.state.llm = llm or build_chat_model(settings)
        except LLMNotConfiguredError:
            logger.warning("No LLM API key set: chat answers are disabled until one is added.")
            app.state.llm = None
        yield
        await engine.dispose()

    app = FastAPI(title="AskDocs API", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )
    for router in (health.router, documents.router, chat.router):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
