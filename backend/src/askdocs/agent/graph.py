"""The AskDocs agent as a LangGraph state graph.

                 ┌─ documents ─► rewrite ─► retrieve ─► answer ──────────┐
                 │                                                       ├─► check_grounding ─► END
    START ─► route ─ both ───► plan ⇄ use_tools ─► answer_combined ───┘
                 │
                 └─ data ──────► write_sql ─► answer_from_data ─► END

- route: picks documents, tables or both (asks the model only when the session has both)
- rewrite: turns a follow-up ("and for part-time staff?") into a standalone search query
- retrieve: hybrid search (vector + keyword, RRF), only this session's chunks
- answer: streams a grounded answer with [n] citations, then checks every citation
- check_grounding: the model verifies the answer against the sources (typed verdict)
- write_sql: the model writes SQL, sqlglot validates it, DuckDB runs it read-only (one retry)
- answer_from_data: explains the result table in words; the database did the maths
- plan ⇄ use_tools: the multi-step path. The model picks a tool (search the documents or query
  the tables), sees the result and decides the next step, until it has what it needs or hits
  MAX_AGENT_STEPS. Example: "Who worked more overtime than the handbook allows?" needs the limit
  from the PDF first, then a SQL query that uses it.
- answer_combined: one cited answer from the passages and the query results

The fixed paths are fast and predictable; only questions that need several steps get the loop.
Every node pushes UI events (status, sources, text, SQL...) through runtime.stream_writer, and
the API forwards them to the browser as they happen.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.ai import UsageMetadata
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.agent.prompts import (
    agent_messages,
    combined_answer_messages,
    data_answer_messages,
    format_result_table,
    grounding_messages,
    rewrite_messages,
    router_messages,
    sql_messages,
)
from askdocs.agent.schemas import GroundingVerdict, RouteDecision, SqlQuery, StandaloneQuestion
from askdocs.agent.tools import (
    AGENT_TOOLS,
    QUERY_TABLES,
    SEARCH_DOCUMENTS,
    ExecutedQuery,
    merge_sources,
)
from askdocs.embeddings import Embedder
from askdocs.llm import LLM, user_facing_error
from askdocs.rag.citations import CitationCheck, check_citations
from askdocs.rag.prompting import REFUSAL, build_messages, format_numbered_sources
from askdocs.retrieval.rerank import Reranker, find_passages
from askdocs.retrieval.search import SearchResult
from askdocs.tables.sql_guard import UnsafeSQLError, validate_sql
from askdocs.tables.store import QueryResult, TableError, TableInfo, run_query

logger = logging.getLogger(__name__)

Event = dict[str, Any]
History = list[tuple[str, str]]

# Model turns in the tool loop. Stops a confused model from looping forever (cost, free quota).
MAX_AGENT_STEPS = 5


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
    # Optional cross-encoder: re-orders rerank_candidates search hits and keeps the best k.
    reranker: Reranker | None = None
    rerank_candidates: int = 20

    @property
    def helper_llm(self) -> LLM:
        return self.fast_llm or self.llm


class AgentState(TypedDict, total=False):
    question: str
    history: History
    route: Literal["documents", "data", "both"]
    search_query: str
    sources: list[SearchResult]
    answer: str
    refused: bool
    sql: str
    result: QueryResult
    sql_error: str
    # Multi-step path: the conversation with the model (tool calls + results), its turns so far,
    # and the queries that ran successfully.
    agent_messages: list[BaseMessage]
    agent_steps: int
    queries: list[ExecutedQuery]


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


def _sources_event(results: Sequence[SearchResult]) -> Event:
    # A fixed id: when the agent searches again, the UI replaces the list instead of adding one.
    return {
        "type": "data-sources",
        "id": "sources",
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


def _sql_event(sql: str, result: QueryResult) -> Event:
    return {
        "type": "data-sql",
        "data": {
            "sql": sql,
            "columns": result.columns,
            "rows": result.rows,
            "truncated": result.truncated,
        },
    }


def _citations_event(check: CitationCheck) -> Event:
    return {
        "type": "data-citations",
        "data": {"cited": check.cited, "invalid": check.invalid, "refused": check.refused},
    }


def _refuse(runtime: Runtime[AgentContext]) -> AgentState:
    """Nothing found: refuse without calling the model (saves quota, cannot hallucinate)."""
    for event in _text(REFUSAL):
        runtime.stream_writer(event)
    runtime.stream_writer(_citations_event(CitationCheck(cited=[], invalid=[], refused=True)))
    return {"answer": REFUSAL, "refused": True}


# Some models write citations with other brackets: OpenAI's gpt-oss (on Groq) uses 【1】
# (U+3010/U+3011); full-width [ ] (U+FF3B/U+FF3D) are mapped too.
# The UI and the citation check expect [1], so every streamed piece is normalised.
# Each bracket is one character, so mapping piece by piece is safe while streaming.
_CITATION_BRACKETS = str.maketrans(
    {chr(0x3010): "[", chr(0x3011): "]", chr(0xFF3B): "[", chr(0xFF3D): "]"}
)
_DAGGER = "†"
# A dagger with no closing bracket within this many characters was not a citation.
_MAX_CITATION_TAIL = 24


class CitationCleaner:
    """Normalises citations while the answer streams: 【1】 -> [1] and [1†L3-L9] -> [1].

    gpt-oss sometimes adds its own source-and-line tail after the number ("[1†L3-L9]"). The
    end-to-end eval caught it: a correct answer counted as uncited, because the citation check
    and the UI only read [1]. The tail can arrive split over several pieces, so the cleaner keeps
    state between pieces: after a dagger inside brackets it holds the text back until "]".
    """

    def __init__(self) -> None:
        self._in_brackets = False
        self._tail: str | None = None  # text held back after a dagger, or None

    def feed(self, piece: str) -> str:
        out: list[str] = []
        for ch in piece.translate(_CITATION_BRACKETS):
            if self._tail is not None:
                if ch == "]":
                    self._tail = None
                    self._in_brackets = False
                    out.append(ch)
                elif ch == "\n" or len(self._tail) >= _MAX_CITATION_TAIL:
                    out.append(_DAGGER + self._tail + ch)  # not a citation tail after all
                    self._tail = None
                    self._in_brackets = False
                else:
                    self._tail += ch
                continue
            if ch == _DAGGER and self._in_brackets:
                self._tail = ""
                continue
            if ch == "[":
                self._in_brackets = True
            elif ch in "]\n":
                self._in_brackets = False
            out.append(ch)
        return "".join(out)

    def finish(self) -> str:
        """Whatever is still held back when the stream ends."""
        tail, self._tail = self._tail, None
        return "" if tail is None else _DAGGER + tail


async def _stream_answer(runtime: Runtime[AgentContext], messages: Any) -> str:
    text_id = f"text-{uuid.uuid4().hex[:8]}"
    write = runtime.stream_writer
    write({"type": "text-start", "id": text_id})
    answer = ""
    cleaner = CitationCleaner()
    async for piece in runtime.context.llm.stream_text(messages):
        delta = cleaner.feed(piece)
        if delta:
            answer += delta
            write({"type": "text-delta", "id": text_id, "delta": delta})
    if rest := cleaner.finish():
        answer += rest
        write({"type": "text-delta", "id": text_id, "delta": rest})
    write({"type": "text-end", "id": text_id})
    return answer


async def _find(ctx: AgentContext, query: str) -> list[SearchResult]:
    return await find_passages(
        ctx.db,
        query=query,
        session_id=ctx.session_id,
        embedder=ctx.embedder,
        k=ctx.k,
        reranker=ctx.reranker,
        candidates=ctx.rerank_candidates,
    )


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
    results = await _find(ctx, state["search_query"])
    runtime.stream_writer(_sources_event(results))
    return {"sources": results}


async def answer(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    sources = state.get("sources", [])
    if not sources:
        return _refuse(runtime)
    runtime.stream_writer(_status("answering", "Writing the answer..."))
    text = await _stream_answer(
        runtime, build_messages(state["search_query"], sources, state.get("history", []))
    )
    check = check_citations(text, len(sources))
    runtime.stream_writer(_citations_event(check))
    return {"answer": text, "refused": check.refused}


async def check_grounding(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    ctx = runtime.context
    sources, queries = state.get("sources", []), state.get("queries", [])
    if not ctx.grounding_check or state.get("refused") or not (sources or queries):
        return {}
    runtime.stream_writer(_status("checking", "Checking the answer against the sources..."))
    try:
        verdict = await ctx.helper_llm.structured(
            grounding_messages(state["answer"], sources, queries), GroundingVerdict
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
        write(_sql_event(safe_sql, result))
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


# ------------------------------------------------------------------- multi-step path (route both)


def _tool_calls(message: BaseMessage) -> list[Any]:
    return list(getattr(message, "tool_calls", None) or [])


async def plan(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    """One model turn: it either asks for tools or says it has enough (no tool calls)."""
    ctx = runtime.context
    messages = state.get("agent_messages") or agent_messages(
        state["question"], state.get("history", []), ctx.tables
    )
    runtime.stream_writer(_status("planning", "Planning the next step..."))
    reply = await ctx.llm.call_tools(messages, AGENT_TOOLS)
    return {"agent_messages": [*messages, reply], "agent_steps": state.get("agent_steps", 0) + 1}


async def use_tools(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    """Run the tools the model asked for and give it the results (errors included)."""
    ctx = runtime.context
    write = runtime.stream_writer
    messages = state["agent_messages"]
    sources = state.get("sources", [])
    queries = state.get("queries", [])
    results: list[BaseMessage] = []
    for call in _tool_calls(messages[-1]):
        args = call.get("args") or {}
        if call["name"] == SEARCH_DOCUMENTS:
            query = str(args.get("query", "")).strip()
            write(_status("searching", f"Searching your documents for “{query}”..."))
            found = await _find(ctx, query) if query else []
            sources, numbered = merge_sources(sources, found)
            write(_sources_event(sources))
            content = format_numbered_sources(numbered) if numbered else "No matching passages."
        elif call["name"] == QUERY_TABLES:
            write(_status("running_sql", "Running SQL on your tables..."))
            try:
                safe_sql = validate_sql(
                    str(args.get("sql", "")), {t.name for t in ctx.tables}, ctx.sql_max_rows
                )
                result = await asyncio.to_thread(
                    run_query, ctx.tables_db, safe_sql, ctx.sql_timeout_seconds, ctx.sql_max_rows
                )
            except (UnsafeSQLError, TableError) as exc:
                # The error goes back to the model, which can fix the query on its next turn.
                content = f"The query failed: {exc}\nFix it and try again."
            else:
                queries = [*queries, ExecutedQuery(safe_sql, result)]
                write(_sql_event(safe_sql, result))
                content = f"SQL that ran:\n{safe_sql}\n\nResult:\n{format_result_table(result)}"
        else:
            content = f"Unknown tool: {call['name']}. Use {SEARCH_DOCUMENTS} or {QUERY_TABLES}."
        results.append(ToolMessage(content, tool_call_id=call["id"]))
    return {"agent_messages": [*messages, *results], "sources": sources, "queries": queries}


async def answer_combined(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
    sources, queries = state.get("sources", []), state.get("queries", [])
    if not sources and not queries:
        return _refuse(runtime)
    runtime.stream_writer(_status("answering", "Writing the answer..."))
    text = await _stream_answer(
        runtime,
        combined_answer_messages(state["question"], state.get("history", []), sources, queries),
    )
    check = check_citations(text, len(sources))
    runtime.stream_writer(_citations_event(check))
    return {"answer": text, "refused": check.refused}


# ----------------------------------------------------------------------------- graph


def _choose_path(state: AgentState) -> str:
    return state["route"]


def _after_plan(state: AgentState) -> str:
    """Loop while the model asks for tools, up to MAX_AGENT_STEPS turns."""
    wants_tools = bool(_tool_calls(state["agent_messages"][-1]))
    if wants_tools and state.get("agent_steps", 0) < MAX_AGENT_STEPS:
        return "use_tools"
    return "answer_combined"


def build_graph() -> Any:
    builder = StateGraph(AgentState, context_schema=AgentContext)
    nodes = (
        route,
        rewrite,
        retrieve,
        answer,
        check_grounding,
        write_sql,
        answer_from_data,
        plan,
        use_tools,
        answer_combined,
    )
    for node in nodes:
        builder.add_node(node.__name__, node)
    builder.add_edge(START, "route")
    builder.add_conditional_edges(
        "route", _choose_path, {"documents": "rewrite", "data": "write_sql", "both": "plan"}
    )
    builder.add_edge("rewrite", "retrieve")
    builder.add_edge("retrieve", "answer")
    builder.add_edge("answer", "check_grounding")
    builder.add_edge("check_grounding", END)
    builder.add_edge("write_sql", "answer_from_data")
    builder.add_edge("answer_from_data", END)
    # The loop: plan -> use_tools -> plan ... until the model stops asking for tools.
    builder.add_conditional_edges(
        "plan", _after_plan, {"use_tools": "use_tools", "answer_combined": "answer_combined"}
    )
    builder.add_edge("use_tools", "plan")
    builder.add_edge("answer_combined", "check_grounding")
    return builder.compile()


GRAPH = build_graph()


def _usage_event(usage: dict[str, UsageMetadata], seconds: float) -> Event:
    """Tokens per model for this answer (evaluation, stats page). Not shown in the chat."""
    return {
        "type": "data-usage",
        "data": {
            "inputTokens": sum(u.get("input_tokens", 0) for u in usage.values()),
            "outputTokens": sum(u.get("output_tokens", 0) for u in usage.values()),
            "totalTokens": sum(u.get("total_tokens", 0) for u in usage.values()),
            "byModel": {model: u.get("total_tokens", 0) for model, u in usage.items()},
            "seconds": round(seconds, 3),
        },
        "transient": True,
    }


async def agent_events(question: str, history: History, ctx: AgentContext) -> AsyncIterator[Event]:
    """Run the graph and yield UI message stream events (AI SDK protocol)."""
    yield {"type": "start", "messageId": f"msg-{uuid.uuid4().hex}"}
    started = time.perf_counter()
    # Adds up the token usage of every model call made inside this block (all graph nodes).
    with get_usage_metadata_callback() as usage:
        try:
            async for event in GRAPH.astream(
                {"question": question, "history": history}, context=ctx, stream_mode="custom"
            ):
                yield event
        except Exception as exc:
            logger.warning("Agent run failed: %s", type(exc).__name__, exc_info=True)
            yield {"type": "error", "errorText": user_facing_error(exc)}
            return
        yield _usage_event(usage.usage_metadata, time.perf_counter() - started)
    yield {"type": "finish"}
