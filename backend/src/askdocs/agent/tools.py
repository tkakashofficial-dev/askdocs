"""The tools the model can call in the multi-step agent path (route "both").

The model never runs anything itself. It sees each tool as a name, a description and a JSON
schema (OpenAI function format; LangChain converts it for Groq and Gemini) and can only ASK for a
call. Our code runs the call with the same safety as the fixed paths (search is filtered to the
caller's session; SQL goes through the sqlglot guard and a read-only DuckDB) and sends the result
back to the model as a ToolMessage.
C#: like an interface the model may "invoke": the contract is public, the implementation is ours.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from askdocs.retrieval.search import SearchResult
from askdocs.tables.store import QueryResult

SEARCH_DOCUMENTS = "search_documents"
QUERY_TABLES = "query_tables"

AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": SEARCH_DOCUMENTS,
            "description": (
                "Search the user's PDF documents. Returns numbered passages with file and page. "
                "Use it to find rules, limits, definitions and policies."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "What to look for, in a few words."}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": QUERY_TABLES,
            "description": (
                "Run one read-only DuckDB SELECT query on the user's tables and get the rows back."
            ),
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string", "description": "One SELECT statement."}},
                "required": ["sql"],
            },
        },
    },
]


@dataclass(frozen=True, slots=True)
class ExecutedQuery:
    """A query the agent ran successfully, kept for the final answer and the grounding check."""

    sql: str
    result: QueryResult


def merge_sources(
    known: Sequence[SearchResult], found: Sequence[SearchResult]
) -> tuple[list[SearchResult], list[tuple[int, SearchResult]]]:
    """Add newly found passages to the numbered list.

    Returns the full list and the found passages with their numbers. A passage that an earlier
    search already found keeps its first number, so a citation like [2] always means one passage.
    """
    merged = list(known)
    numbers = {r.chunk_id: i for i, r in enumerate(merged, start=1)}
    numbered: list[tuple[int, SearchResult]] = []
    for result in found:
        if result.chunk_id not in numbers:
            merged.append(result)
            numbers[result.chunk_id] = len(merged)
        numbered.append((numbers[result.chunk_id], result))
    return merged, numbered
