"""FastAPI dependencies.

C# comparison: Depends(...) is FastAPI's dependency injection, like constructor injection in
ASP.NET Core. Annotated[...] aliases let routes ask for `db: DbSession` the way a controller
asks for a DbContext.
"""

import re
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from askdocs.config import Settings
from askdocs.embeddings import Embedder
from askdocs.llm import LLM
from askdocs.retrieval.rerank import Reranker

_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    return factory


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with get_session_factory(request)() as session:
        yield session


def get_embedder(request: Request) -> Embedder:
    embedder: Embedder = request.app.state.embedder
    return embedder


def get_llm(request: Request) -> LLM | None:
    llm: LLM | None = request.app.state.llm
    return llm


def get_fast_llm(request: Request) -> LLM | None:
    llm: LLM | None = request.app.state.fast_llm
    return llm


def get_reranker(request: Request) -> Reranker | None:
    reranker: Reranker | None = getattr(request.app.state, "reranker", None)
    return reranker


def get_session_id(x_session_id: Annotated[str, Header()]) -> str:
    """Each browser sends its own random id. Every query filters by it (tenant isolation)."""
    if not _SESSION_ID.fullmatch(x_session_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid X-Session-ID header.")
    return x_session_id


AppSettings = Annotated[Settings, Depends(get_app_settings)]
DbSession = Annotated[AsyncSession, Depends(get_db)]
SessionFactory = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
LlmDep = Annotated[LLM | None, Depends(get_llm)]
FastLlmDep = Annotated[LLM | None, Depends(get_fast_llm)]
RerankerDep = Annotated[Reranker | None, Depends(get_reranker)]
SessionId = Annotated[str, Depends(get_session_id)]
