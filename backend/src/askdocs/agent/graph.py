"""The AskDocs agent as a LangGraph state graph.

                 ┌─ documents ─► rewrite ─► retrieve ─► answer ─► check_grounding ─► END
    START ─► route
                 └─ data ──────► write_sql ─► answer_from_data ─► END

- route: picks documents or tables (asks the model only when the session has both)
- rewrite: turns a follow-up ("and for part-time staff?") into a standalone search query
- retrieve: hybrid search (vector + keyword, RRF), only this session's chunks
- answer: streams a grounded answer with [n] citations, then checks every citation
- check_grounding: the model verifies the answer against the sources (typed verdict)
- write_sql: the model writes SQL, sqlglot validates it, DuckDB runs it read-only (one retry)
- answer_from_data: explains the result table in words; the database did the maths

Every node pushes UI events (status, sources, text, SQL...) through runtime.stream_writer, and
the API forwards them to the browser as they happen.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.agent.prompts import (
    data_answer_messages,
    grounding_messages,
    rewrite_messages,
    router_messages,
    sql_messages,
)
from askdocs.agent.schemas import GroundingVerdict, RouteDecision, SqlQuery, StandaloneQuestion
from askdocs.embeddings import Embedder
from askdocs.llm import LLM, user_facing_error
from askdocs.rag.citations import check_citations
from askdocs.rag.prompting import REFUSAL, build_messages
from askdocs.retrieval.search import SearchResult, search
from askdocs.tables.sql_guard import UnsafeSQLError, validate_sql
from askdocs.tables.store import QueryResult, TableError, TableInfo, run_query

logger = logging.getLogger(__name__)

Event = dict[str, Any]
History = list[tuple[str, str]]


@dataclass
class AgentContext:
    """Per-request dependencies (LangGraph "runtime context"). C#: a scoped service bag."""

    db: AsyncSession
    session_id: str
    embedder: Embedder
    llm: LLM
    tables: Sequence[TableInfo]
    tables_db: Path
    has_documents: bool
    k: int = 5
    grounding_check: bool = True
    sql_timeout_seconds: float = 5.0
    sql_max_rows: int = 200
    # Lighter model for helper steps; falls back to `llm` when not set.
    fast_llm: LLM | None = None

    @property
    def helper_llm(self) -> LLM:
        return self.fast_llm or self.llm


class AgentState(TypedDict, total=False):
    question: str
    history: History
    route: Literal["documents", "data"]
    search_query: str
    sources: list[SearchResult]
    answer: str
    refused: bool
    sql: str
    result: QueryResult
    sql_error: str


def _status(step: str, label: str) -> Event:
    # transient: shown live in the UI, not saved in the chat history.
    return {"type": "data-status", "data": {"step": step, "label": label}, "transient": True}


def _text(text: str) -> list[Event]:
    text_id = f"text-{uuid.uuid4().hex[:8]}"
    return [
        {"type": "text-start", "id": text_id},
        {"type": "text-delta", "id": text_id, "delta": text},
        {"type": "text-end", "id": text_id},
    ]


# Some models write citations with other brackets: OpenAI's gpt-oss (on Groq) uses 【1】
# (U+3010/U+3011); full-width [ ] (U+FF3B/U+FF3D) are mapped too.
# The UI and the citation check expect [1], so every streamed piece is normalised.
# Each bracket is one character, so mapping piece by piece is safe while streaming.
_CITATION_BRACKETS = str.maketrans(
    {chr(0x3010): "[", chr(0x3011): "]", chr(0xFF3B): "[", chr(0xFF3D): "]"}
)


async def _stream_answer(runtime: Runtime[AgentContext], messages: Any) -> str:
    text_id = f"text-{uuid.uuid4().hex[:8]}"
    write = runtime.stream_writer
    write({"type": "text-start", "id": text_id})
    answer = ""
    async for piece in runtime.context.llm.stream_text(messages):
        delta = piece.translate(_CITATION_BRACKETS)
        answer += delta
        write({"type": "text-delta", "id": text_id, "delta": delta})
    write({"type": "text-end", "id": text_id})
    return answer


# ----------------------------------------------------------------------------- nodes


async def route(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    ctx = runtime.context
    if not ctx.tables:
        return {"route": "documents"}
    if not ctx.has_documents:
        return {"route": "data"}
    runtime.stream_writer(_status("routing", "Choosing between your documents and tables..."))
    decision = await ctx.helper_llm.structured(
        router_messages(state["question"], state.get("history", []), ctx.tables), RouteDecision
    )
    return {"route": decision.route}


async def rewrite(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    history = state.get("history", [])
    if not history:
        return {"search_query": state["question"]}
    runtime.stream_writer(_status("rewriting", "Understanding your follow-up question..."))
    result = await runtime.context.helper_llm.structured(
        rewrite_messages(state["question"], history), StandaloneQuestion
    )
    query = result.question.strip() or state["question"]
    runtime.stream_writer({"type": "data-rewrite", "data": {"query": query}})
    return {"search_query": query}


async def retrieve(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    ctx = runtime.context
    runtime.stream_writer(_status("searching", "Searching your files..."))
    results = await search(
        ctx.db,
        query=state["search_query"],
        session_id=ctx.session_id,
        embedder=ctx.embedder,
        k=ctx.k,
    )
    runtime.stream_writer(
        {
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
    )
    return {"sources": results}


async def answer(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    sources = state.get("sources", [])
    write = runtime.stream_writer
    if not sources:
        # Nothing retrieved: refuse without calling the model (saves quota, cannot hallucinate).
        for event in _text(REFUSAL):
            write(event)
        write({"type": "data-citations", "data": {"cited": [], "invalid": [], "refused": True}})
        return {"answer": REFUSAL, "refused": True}

    write(_status("answering", "Writing the answer..."))
    text = await _stream_answer(
        runtime, build_messages(state["search_query"], sources, state.get("history", []))
    )
    check = check_citations(text, len(sources))
    write(
        {
            "type": "data-citations",
            "data": {"cited": check.cited, "invalid": check.invalid, "refused": check.refused},
        }
    )
    return {"answer": text, "refused": check.refused}


async def check_grounding(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    ctx = runtime.context
    if not ctx.grounding_check or state.get("refused") or not state.get("sources"):
        return {}
    runtime.stream_writer(_status("checking", "Checking the answer against the sources..."))
    try:
        verdict = await ctx.helper_llm.structured(
            grounding_messages(state["answer"], state["sources"]), GroundingVerdict
        )
    except Exception:
        # The answer is already shown; a failed check (e.g. quota) should not turn it into an error.
        logger.warning("Grounding check failed", exc_info=True)
        return {}
    runtime.stream_writer(
        {
            "type": "data-grounding",
            "data": {
                "supported": verdict.supported,
                "unsupportedClaims": verdict.unsupported_claims,
            },
        }
    )
    return {}


async def write_sql(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    ctx = runtime.context
    write = runtime.stream_writer
    write(_status("sql", "Writing SQL for your tables..."))
    allowed = {t.name for t in ctx.tables}
    messages = sql_messages(state["question"], state.get("history", []), ctx.tables)
    sql, error = "", ""
    for _attempt in range(2):  # one retry, with the error message as feedback
        sql = (await ctx.llm.structured(messages, SqlQuery)).sql
        try:
            safe_sql = validate_sql(sql, allowed, ctx.sql_max_rows)
            write(_status("running_sql", "Running the query..."))
            result = await asyncio.to_thread(
                run_query, ctx.tables_db, safe_sql, ctx.sql_timeout_seconds, ctx.sql_max_rows
            )
        except (UnsafeSQLError, TableError) as exc:
            error = str(exc)
            messages = [
                *messages,
                AIMessage(sql),
                HumanMessage(f"That query failed: {error}\nWrite a corrected query."),
            ]
            continue
        write(
            {
                "type": "data-sql",
                "data": {
                    "sql": safe_sql,
                    "columns": result.columns,
                    "rows": result.rows,
                    "truncated": result.truncated,
                },
            }
        )
        return {"sql": safe_sql, "result": result}
    write({"type": "data-sql", "data": {"sql": sql, "error": error}})
    return {"sql": sql, "sql_error": error}


async def answer_from_data(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    if state.get("sql_error") or "result" not in state:
        message = f"I could not answer this from your tables. {state.get('sql_error', '')}".strip()
        for event in _text(message):
            runtime.stream_writer(event)
        return {"answer": message, "refused": True}
    runtime.stream_writer(_status("answering", "Explaining the result..."))
    text = await _stream_answer(
        runtime, data_answer_messages(state["question"], state["sql"], state["result"])
    )
    return {"answer": text, "refused": False}


# ----------------------------------------------------------------------------- graph


def _choose_path(state: AgentState) -> str:
    return state["route"]


def build_graph() -> Any:
    builder = StateGraph(AgentState, context_schema=AgentContext)
    for node in (route, rewrite, retrieve, answer, check_grounding, write_sql, answer_from_data):
        builder.add_node(node.__name__, node)
    builder.add_edge(START, "route")
    builder.add_conditional_edges(
        "route", _choose_path, {"documents": "rewrite", "data": "write_sql"}
    )
    builder.add_edge("rewrite", "retrieve")
    builder.add_edge("retrieve", "answer")
    builder.add_edge("answer", "check_grounding")
    builder.add_edge("check_grounding", END)
    builder.add_edge("write_sql", "answer_from_data")
    builder.add_edge("answer_from_data", END)
    return builder.compile()


GRAPH = build_graph()


async def agent_events(question: str, history: History, ctx: AgentContext) -> AsyncIterator[Event]:
    """Run the graph and yield UI message stream events (AI SDK protocol)."""
    yield {"type": "start", "messageId": f"msg-{uuid.uuid4().hex}"}
    try:
        async for event in GRAPH.astream(
            {"question": question, "history": history}, context=ctx, stream_mode="custom"
        ):
            yield event
    except Exception as exc:
        logger.warning("Agent run failed: %s", type(exc).__name__, exc_info=True)
        yield {"type": "error", "errorText": user_facing_error(exc)}
        return
    yield {"type": "finish"}
