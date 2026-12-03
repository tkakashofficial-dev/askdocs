"""POST /api/chat: streams the answer as Server-Sent Events in the AI SDK UI message format."""

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from askdocs.api.deps import AppSettings, EmbedderDep, LlmDep, SessionFactory, SessionId
from askdocs.api.schemas import ChatRequest
from askdocs.rag.chat import Event, answer_events

router = APIRouter(tags=["chat"])

MAX_QUESTION_CHARS = 2000


def _sse(event: Event) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(
    body: ChatRequest,
    session_id: SessionId,
    settings: AppSettings,
    session_factory: SessionFactory,
    embedder: EmbedderDep,
    llm: LlmDep,
) -> StreamingResponse:
    turns = [(m.role, m.text()) for m in body.messages if m.role in ("user", "assistant")]
    if not turns or turns[-1][0] != "user" or not turns[-1][1]:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The last message must be a user question."
        )
    question = turns[-1][1]
    if len(question) > MAX_QUESTION_CHARS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The question is too long.")
    history = [t for t in turns[:-1] if t[1]][-settings.chat_history_messages :]

    async def stream() -> AsyncIterator[str]:
        # The stream outlives this function, so it opens its own DB session.
        async with session_factory() as db:
            async for event in answer_events(
                question=question,
                history=history,
                db=db,
                session_id=session_id,
                embedder=embedder,
                llm=llm,
                k=settings.retrieval_k,
            ):
                yield _sse(event)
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
