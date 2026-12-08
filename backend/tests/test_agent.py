"""The LangGraph agent end to end: real Postgres + DuckDB, scripted fake LLM."""

from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.agent.graph import MAX_AGENT_STEPS, AgentContext, CitationCleaner, agent_events
from askdocs.agent.schemas import GroundingVerdict, RouteDecision, SqlQuery, StandaloneQuestion
from askdocs.ingestion.pipeline import ingest_pdf
from askdocs.llm import RATE_LIMIT_MESSAGE
from askdocs.tables.store import describe_tables, import_table
from tests.helpers import FailingLLM, FakeEmbedder, FakeLLM, make_pdf

pytestmark = pytest.mark.integration

PAGES = ["Article 1. Annual leave is 30 days.", "Article 2. Part-time staff get leave pro rata."]


async def add_pdf(db: AsyncSession, tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "law.pdf", PAGES)
    await ingest_pdf(db, session_id="s1", filename="law.pdf", path=pdf, embedder=FakeEmbedder())


def sales_db(tmp_path: Path) -> Path:
    csv = tmp_path / "sales.csv"
    csv.write_text("region,amount\nNorth,100\nSouth,80\nNorth,120\n", encoding="utf-8")
    db_path = tmp_path / "s1.duckdb"
    import_table(db_path, "sales", csv, max_rows=1000)
    return db_path


def context(db: AsyncSession, llm: FakeLLM, tmp_path: Path, **overrides: Any) -> AgentContext:
    values: dict[str, Any] = {
        "db": db,
        "session_id": "s1",
        "embedder": FakeEmbedder(),
        "llm": llm,
        "tables": [],
        "tables_db": tmp_path / "none.duckdb",
        "has_documents": True,
    }
    values.update(overrides)
    return AgentContext(**values)


async def run(
    question: str, ctx: AgentContext, history: list[tuple[str, str]] | None = None
) -> list[Any]:
    return [event async for event in agent_events(question, history or [], ctx)]


def find(events: list[Any], event_type: str) -> Any:
    return next(e["data"] for e in events if e["type"] == event_type)


def text_of(events: list[Any]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "text-delta")


async def test_document_question_streams_a_checked_grounded_answer(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    await add_pdf(db_session, tmp_path)
    llm = FakeLLM(
        answers=["Annual leave is 30 days [1]."], outputs=[GroundingVerdict(supported=True)]
    )

    events = await run("How long is annual leave?", context(db_session, llm, tmp_path))

    assert events[0]["type"] == "start" and events[-1]["type"] == "finish"
    assert text_of(events) == "Annual leave is 30 days [1]."
    assert find(events, "data-citations") == {"cited": [1], "invalid": [], "refused": False}
    assert find(events, "data-grounding") == {"supported": True, "unsupportedClaims": []}
    # No tables -> no routing call; no history -> no rewrite call.
    assert llm.called("RouteDecision") == 0 and llm.called("StandaloneQuestion") == 0


async def test_other_citation_brackets_are_normalised(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    # gpt-oss (Groq) writes citations in lenticular brackets (U+3010/U+3011); the UI needs [1].
    await add_pdf(db_session, tmp_path)
    llm = FakeLLM(
        answers=["Annual leave is 30 days 【1】."],
        outputs=[GroundingVerdict(supported=True)],
    )

    events = await run("How long is annual leave?", context(db_session, llm, tmp_path))

    assert text_of(events) == "Annual leave is 30 days [1]."
    assert find(events, "data-citations") == {"cited": [1], "invalid": [], "refused": False}


async def test_citation_line_tails_are_removed(db_session: AsyncSession, tmp_path: Path) -> None:
    # Seen in the end-to-end eval: gpt-oss wrote [1†L3-L9][2†L1-L3], so the check found nothing.
    await add_pdf(db_session, tmp_path)
    llm = FakeLLM(
        answers=["Annual leave is 30 days 【1†L3-L9】【2†L1-L3】."],
        outputs=[GroundingVerdict(supported=True)],
    )

    events = await run("How long is annual leave?", context(db_session, llm, tmp_path))

    assert text_of(events) == "Annual leave is 30 days [1][2]."
    assert find(events, "data-citations")["cited"] == [1, 2]


def test_citation_cleaner_handles_tails_split_over_pieces() -> None:
    cleaner = CitationCleaner()
    pieces = ["Paid in full [1", "†L3", "-L9] and ", "a dagger † outside", " [x†", "\nnot one"]

    text = "".join(cleaner.feed(p) for p in pieces) + cleaner.finish()

    assert text == "Paid in full [1] and a dagger † outside [x†\nnot one"


async def test_follow_up_question_is_rewritten_before_searching(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    await add_pdf(db_session, tmp_path)
    rewritten = "How much annual leave do part-time staff get?"
    llm = FakeLLM(
        answers=["Part-time staff get leave pro rata [1]."],
        outputs=[StandaloneQuestion(question=rewritten), GroundingVerdict(supported=True)],
    )
    history = [("user", "How long is annual leave?"), ("assistant", "30 days [1].")]

    events = await run("And for part-time staff?", context(db_session, llm, tmp_path), history)

    assert find(events, "data-rewrite") == {"query": rewritten}
    answer_prompt = next(msgs for kind, msgs in llm.calls if kind == "stream")
    assert f"Question: {rewritten}" in str(answer_prompt[-1].content)  # type: ignore[index]


async def test_unsupported_answer_is_flagged(db_session: AsyncSession, tmp_path: Path) -> None:
    await add_pdf(db_session, tmp_path)
    verdict = GroundingVerdict(supported=False, unsupported_claims=["Leave is 45 days."])
    llm = FakeLLM(answers=["Leave is 45 days [1]."], outputs=[verdict])

    events = await run("How long is annual leave?", context(db_session, llm, tmp_path))

    assert find(events, "data-grounding") == {
        "supported": False,
        "unsupportedClaims": ["Leave is 45 days."],
    }


async def test_table_question_runs_safe_sql_in_duckdb(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    db_path = sales_db(tmp_path)
    tables = describe_tables(db_path, {"sales"})
    llm = FakeLLM(
        answers=["North has the highest total: 220."],
        outputs=[
            SqlQuery(
                sql="SELECT region, SUM(amount) AS total FROM sales "
                "GROUP BY region ORDER BY total DESC"
            )
        ],
    )
    ctx = context(db_session, llm, tmp_path, tables=tables, tables_db=db_path, has_documents=False)

    events = await run("Which region sold the most?", ctx)

    sql = find(events, "data-sql")
    assert sql["columns"] == ["region", "total"]
    assert sql["rows"] == [["North", 220], ["South", 80]]
    assert sql["sql"].endswith("LIMIT 200")
    assert text_of(events) == "North has the highest total: 220."


async def test_bad_sql_gets_one_retry_with_the_error(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    db_path = sales_db(tmp_path)
    llm = FakeLLM(
        answers=["There are 3 sales."],
        outputs=[
            SqlQuery(sql="DROP TABLE sales"),
            SqlQuery(sql="SELECT COUNT(*) AS sales_count FROM sales"),
        ],
    )
    ctx = context(
        db_session,
        llm,
        tmp_path,
        tables=describe_tables(db_path, {"sales"}),
        tables_db=db_path,
        has_documents=False,
    )

    events = await run("How many sales are there?", ctx)

    assert llm.called("SqlQuery") == 2
    retry_prompt = [msgs for kind, msgs in llm.calls if kind == "SqlQuery"][1]
    assert "Only SELECT queries are allowed" in str(retry_prompt[-1].content)  # type: ignore[index]
    assert find(events, "data-sql")["rows"] == [[3]]


async def test_with_documents_and_tables_the_model_chooses_the_route(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    await add_pdf(db_session, tmp_path)
    db_path = sales_db(tmp_path)
    llm = FakeLLM(
        answers=["Total sales are 300."],
        outputs=[
            RouteDecision(route="data", reason="Needs a sum."),
            SqlQuery(sql="SELECT SUM(amount) AS total FROM sales"),
        ],
    )
    ctx = context(
        db_session, llm, tmp_path, tables=describe_tables(db_path, {"sales"}), tables_db=db_path
    )

    events = await run("What are total sales?", ctx)

    assert llm.called("RouteDecision") == 1
    assert find(events, "data-sql")["rows"] == [[300]]


async def test_quota_errors_become_a_friendly_message(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    await add_pdf(db_session, tmp_path)

    events = await run("How long is annual leave?", context(db_session, FailingLLM(), tmp_path))

    assert events[-1] == {"type": "error", "errorText": RATE_LIMIT_MESSAGE}


async def test_helper_steps_use_the_fast_model(db_session: AsyncSession, tmp_path: Path) -> None:
    await add_pdf(db_session, tmp_path)
    main = FakeLLM(answers=["Part-time staff get leave pro rata [1]."])
    fast = FakeLLM(
        outputs=[
            StandaloneQuestion(question="Leave for part-time staff?"),
            GroundingVerdict(supported=True),
        ]
    )
    history = [("user", "How long is annual leave?"), ("assistant", "30 days [1].")]

    await run("And part-time?", context(db_session, main, tmp_path, fast_llm=fast), history)

    # The quota-limited main model only wrote the answer; rewrite + grounding used the fast one.
    assert [kind for kind, _ in main.calls] == ["stream"]
    assert [kind for kind, _ in fast.calls] == ["StandaloneQuestion", "GroundingVerdict"]


# ----------------------------------------------------------------------------- multi-step agent


def leave_db(tmp_path: Path) -> Path:
    csv = tmp_path / "leave.csv"
    csv.write_text("employee,days_taken\nAna,32\nBo,20\nCy,31\n", encoding="utf-8")
    db_path = tmp_path / "s1.duckdb"
    import_table(db_path, "leave", csv, max_rows=1000)
    return db_path


def tool_call(name: str, call_id: str, **args: str) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": call_id}])


def route_both() -> RouteDecision:
    return RouteDecision(route="both", reason="Needs a rule from the PDF and the table rows.")


OVER_LIMIT_SQL = 'SELECT "employee", "days_taken" FROM leave WHERE "days_taken" > 30'


async def both_context(db: AsyncSession, llm: FakeLLM, tmp_path: Path) -> AgentContext:
    await add_pdf(db, tmp_path)
    db_path = leave_db(tmp_path)
    return context(db, llm, tmp_path, tables=describe_tables(db_path, {"leave"}), tables_db=db_path)


def steps_of(events: list[Any]) -> list[str]:
    return [e["data"]["step"] for e in events if e["type"] == "data-status"]


def tool_results(llm: FakeLLM, turn: int) -> list[str]:
    """The ToolMessages the model saw on a given call_tools turn (0-based)."""
    messages = [m for kind, m in llm.calls if kind == "tools"][turn]
    return [str(m.content) for m in messages if isinstance(m, ToolMessage)]  # type: ignore[attr-defined]


async def test_combined_question_reads_the_rule_then_queries_the_table(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    llm = FakeLLM(
        outputs=[route_both(), GroundingVerdict(supported=True)],
        tool_turns=[
            tool_call("search_documents", "c1", query="annual leave days"),
            tool_call("query_tables", "c2", sql=OVER_LIMIT_SQL),
            AIMessage("READY"),
        ],
        answers=["Annual leave is 30 days [1]. The table shows Ana (32) and Cy (31) above it."],
    )
    ctx = await both_context(db_session, llm, tmp_path)

    events = await run("Who took more leave than allowed?", ctx)

    # The loop is visible in the live steps: plan -> tool -> plan -> tool -> plan -> answer.
    assert steps_of(events) == [
        "routing",
        "planning",
        "searching",
        "planning",
        "running_sql",
        "planning",
        "answering",
        "checking",
    ]
    # The model saw the passage before it wrote the SQL, and the rows after.
    assert any("Annual leave is 30 days" in r for r in tool_results(llm, 1))
    assert any("Ana | 32" in r for r in tool_results(llm, 2))
    assert find(events, "data-sql")["rows"] == [["Ana", 32], ["Cy", 31]]
    assert find(events, "data-citations") == {"cited": [1], "invalid": [], "refused": False}
    # The grounding check gets the query results as evidence, not only the passages.
    grounding_prompt = next(m for kind, m in llm.calls if kind == "GroundingVerdict")
    assert "QUERY RESULTS" in str(grounding_prompt[-1].content)  # type: ignore[index]
    assert find(events, "data-grounding")["supported"] is True


async def test_a_failed_tool_query_goes_back_to_the_model(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    llm = FakeLLM(
        outputs=[route_both(), GroundingVerdict(supported=True)],
        tool_turns=[
            tool_call("query_tables", "c1", sql="DROP TABLE leave"),
            tool_call("query_tables", "c2", sql=OVER_LIMIT_SQL),
            AIMessage("READY"),
        ],
        answers=["Ana and Cy took more than 30 days."],
    )
    ctx = await both_context(db_session, llm, tmp_path)

    events = await run("Who took more than 30 days?", ctx)

    assert "Only SELECT queries are allowed" in tool_results(llm, 1)[0]
    sql_events = [e for e in events if e["type"] == "data-sql"]
    assert len(sql_events) == 1  # only the query that ran is shown
    assert sql_events[0]["data"]["rows"] == [["Ana", 32], ["Cy", 31]]


async def test_the_tool_loop_stops_at_the_step_limit(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    endless = [tool_call("search_documents", f"c{i}", query="leave") for i in range(10)]
    llm = FakeLLM(
        outputs=[route_both(), GroundingVerdict(supported=True)],
        tool_turns=endless,
        answers=["Annual leave is 30 days [1]."],
    )
    ctx = await both_context(db_session, llm, tmp_path)

    events = await run("Who took more leave than allowed?", ctx)

    assert llm.called("tools") == MAX_AGENT_STEPS
    assert text_of(events) == "Annual leave is 30 days [1]."
    # Repeated searches find the same passages: they keep their numbers, no duplicates.
    sources = [e for e in events if e["type"] == "data-sources"][-1]["data"]["sources"]
    assert len({s["chunkId"] for s in sources}) == len(sources)


async def test_combined_path_with_nothing_found_refuses_without_writing(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    llm = FakeLLM(
        outputs=[route_both()],
        tool_turns=[AIMessage("READY")],
    )
    ctx = await both_context(db_session, llm, tmp_path)

    events = await run("Who took more leave than allowed?", ctx)

    assert find(events, "data-citations")["refused"] is True
    assert llm.called("stream") == 0
