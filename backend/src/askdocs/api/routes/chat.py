"""POST /api/chat: runs the agent and streams Server-Sent Events in the AI SDK UI message format."""

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from askdocs.agent.graph import AgentContext, Event, agent_events
from askdocs.api.deps import (
    AppSettings,
    DbSession,
    EmbedderDep,
    FastLlmDep,
    LlmDep,
    RerankerDep,
    SessionFactory,
    SessionId,
)
from askdocs.api.limits import chat_limit, enforce_daily_cap, limiter
from askdocs.api.schemas import ChatRequest
from askdocs.db.models import Document, DocumentKind, DocumentStatus
from askdocs.stats import EventTally
from askdocs.tables.store import database_path, describe_tables

router = APIRouter(tags=["chat"])

MAX_QUESTION_CHARS = 2000


def _sse(event: Event) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/chat")
@limiter.limit(chat_limit)
async def chat(
    request: Request,  # used by the rate limiter (client IP)
    body: ChatRequest,
    db: DbSession,
    session_id: SessionId,
    settings: AppSettings,
    session_factory: SessionFactory,
    embedder: EmbedderDep,
    llm: LlmDep,
    fast_llm: FastLlmDep,
    reranker: RerankerDep,
) -> StreamingResponse:
    turns: list[tuple[str, str]] = [
        (m.role, m.text()) for m in body.messages if m.role in ("user", "assistant")
    ]
    if not turns or turns[-1][0] != "user" or not turns[-1][1]:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The last message must be a user question."
        )
    question = turns[-1][1]
    if len(question) > MAX_QUESTION_CHARS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The question is too long.")
    history = [t for t in turns[:-1] if t[1]][-settings.chat_history_messages :]
    await enforce_daily_cap(db, settings.daily_question_cap)

    async def stream() -> AsyncIterator[str]:
        # The stream outlives this function, so it opens its own DB session.
        async with session_factory() as db:
            ready = (
                await db.scalars(
                    select(Document).where(
                        Document.session_id == session_id,
                        Document.status == DocumentStatus.READY,
                    )
                )
            ).all()
            if llm is None:
                yield _sse(
                    {"type": "error", "errorText": "No AI model is configured on the server."}
                )
                yield "data: [DONE]\n\n"
                return
            table_names = {
                d.table_name for d in ready if d.kind == DocumentKind.TABLE and d.table_name
            }
            tables_db = database_path(settings.tables_dir, session_id)
            tables = await asyncio.to_thread(describe_tables, tables_db, table_names)
            ctx = AgentContext(
                db=db,
                session_id=session_id,
                embedder=embedder,
                llm=llm,
                fast_llm=fast_llm,
                tables=tables,
                tables_db=tables_db,
                has_documents=any(d.kind == DocumentKind.PDF for d in ready),
                k=settings.retrieval_k,
                grounding_check=settings.grounding_check,
                reranker=reranker,
                rerank_candidates=settings.rerank_candidates,
                sql_timeout_seconds=settings.sql_timeout_seconds,
                sql_max_rows=settings.sql_max_rows,
            )
            tally = EventTally()
            async for event in agent_events(question, history, ctx):
                tally.observe(event)
                yield _sse(event)
            # Numbers only (route, timings, tokens): never the question or the answer.
            db.add(tally.to_row())
            await db.commit()
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "x-vercel-ai-ui-message-stream": "v1",
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # stop proxies from buffering the stream
        },
    )
