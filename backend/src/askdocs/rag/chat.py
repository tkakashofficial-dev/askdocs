"""One chat turn as a stream of events: search -> sources -> streamed answer -> citation check.

The events follow the Vercel AI SDK "UI message stream" protocol, so the Next.js useChat hook
can render them directly. Custom events use the "data-<name>" type.
"""

import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.embeddings import Embedder
from askdocs.llm import ChatModel, user_facing_error
from askdocs.rag.citations import check_citations
from askdocs.rag.prompting import REFUSAL, build_messages
from askdocs.retrieval.search import SearchResult, search

Event = dict[str, Any]


def _status(step: str, label: str) -> Event:
    # transient: the UI shows it live (onData) but does not save it in the message history.
    return {"type": "data-status", "data": {"step": step, "label": label}, "transient": True}


def _sources_event(results: Sequence[SearchResult]) -> Event:
    return {
        "type": "data-sources",
        "data": {
            "sources": [
                {
                    "id": i,
                    "chunkId": str(r.chunk_id),
                    "documentId": str(r.document_id),
                    "filename": r.filename,
                    "page": r.page,
                    "content": r.content,
                }
                for i, r in enumerate(results, start=1)
            ]
        },
    }


def _text_events(text_id: str, text: str) -> list[Event]:
    return [
        {"type": "text-start", "id": text_id},
        {"type": "text-delta", "id": text_id, "delta": text},
        {"type": "text-end", "id": text_id},
    ]


async def answer_events(
    *,
    question: str,
    history: Sequence[tuple[str, str]],
    db: AsyncSession,
    session_id: str,
    embedder: Embedder,
    llm: ChatModel | None,
    k: int = 5,
) -> AsyncIterator[Event]:
    text_id = f"text-{uuid.uuid4().hex[:8]}"
    yield {"type": "start", "messageId": f"msg-{uuid.uuid4().hex}"}
    yield _status("searching", "Searching your files...")

    results = await search(db, query=question, session_id=session_id, embedder=embedder, k=k)
    yield _sources_event(results)

    if not results:
        # Nothing retrieved: refuse without calling the model (saves quota, cannot hallucinate).
        for event in _text_events(text_id, REFUSAL):
            yield event
        yield {"type": "data-citations", "data": {"cited": [], "invalid": [], "refused": True}}
        yield {"type": "finish"}
        return

    if llm is None:
        yield {"type": "error", "errorText": "No AI model is configured on the server."}
        return

    yield _status("answering", "Writing the answer...")
    answer = ""
    yield {"type": "text-start", "id": text_id}
    try:
        async for chunk in llm.astream(build_messages(question, results, history)):
            delta = str(chunk.text)
            if delta:
                answer += delta
                yield {"type": "text-delta", "id": text_id, "delta": delta}
    except Exception as exc:
        yield {"type": "error", "errorText": user_facing_error(exc)}
        return
    yield {"type": "text-end", "id": text_id}

    check = check_citations(answer, len(results))
    yield {
        "type": "data-citations",
        "data": {"cited": check.cited, "invalid": check.invalid, "refused": check.refused},
    }
    yield {"type": "finish"}
