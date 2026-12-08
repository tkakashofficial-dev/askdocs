"""Choosing the k passages after the cross-encoder: ranking order plus file variety."""

import uuid
from collections.abc import Sequence
from typing import Any

import pytest

from askdocs.agent.prompts import format_cell, format_result_table
from askdocs.retrieval import rerank
from askdocs.retrieval.rerank import keep_file_variety
from askdocs.retrieval.search import SearchResult
from askdocs.tables.store import QueryResult

LAW, HANDBOOK, GUIDE = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def passage(document_id: uuid.UUID, label: str) -> SearchResult:
    return SearchResult(uuid.uuid4(), document_id, str(document_id), 1, 0, label, 0.0, 1, 1)


def labels(results: Sequence[SearchResult]) -> list[str]:
    return [r.content for r in results]


def test_a_file_ranked_just_below_the_top_k_still_gets_one_slot() -> None:
    # The comparison question from the eval: six law passages ranked above the handbook's.
    ranked = [passage(LAW, f"law{i}") for i in range(1, 7)] + [passage(HANDBOOK, "hb1")]

    picked = keep_file_variety(ranked, k=5)

    assert labels(picked) == ["law1", "law2", "law3", "law4", "hb1"]


def test_nothing_changes_when_every_file_is_already_in_the_top_k() -> None:
    ranked = [passage(HANDBOOK, "hb1"), passage(LAW, "law1")] + [
        passage(LAW, f"law{i}") for i in range(2, 9)
    ]

    assert labels(keep_file_variety(ranked, k=5)) == labels(ranked[:5])


def test_files_ranked_outside_the_window_get_no_slot() -> None:
    ranked = [passage(LAW, f"law{i}") for i in range(1, 11)] + [passage(HANDBOOK, "hb1")]

    assert labels(keep_file_variety(ranked, k=5, window=10)) == labels(ranked[:5])


def test_at_most_half_of_the_slots_change() -> None:
    others = [passage(uuid.uuid4(), f"other{i}") for i in range(1, 5)]
    ranked = [passage(LAW, f"law{i}") for i in range(1, 6)] + others

    picked = keep_file_variety(ranked, k=5)

    assert labels(picked) == ["law1", "law2", "law3", "other1", "other2"]


def test_a_file_never_loses_its_only_passage() -> None:
    ranked = [
        passage(LAW, "law1"),
        passage(HANDBOOK, "hb1"),
        passage(GUIDE, "guide1"),
        passage(uuid.uuid4(), "x1"),
    ]

    assert labels(keep_file_variety(ranked, k=3)) == ["law1", "hb1", "guide1"]


class ReversingReranker:
    def __init__(self) -> None:
        self.top_k: int | None = None

    def rerank(self, query: str, results: Sequence[SearchResult], top_k: int) -> list[SearchResult]:
        self.top_k = top_k
        return list(reversed(results))[:top_k]


async def test_find_passages_reranks_every_candidate_then_keeps_k(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidates = [passage(LAW, f"law{i}") for i in range(1, 7)] + [passage(HANDBOOK, "hb1")]

    async def fake_search(*_: Any, **kwargs: Any) -> list[SearchResult]:
        return candidates[: kwargs["k"]]

    monkeypatch.setattr(rerank, "search", fake_search)
    reranker = ReversingReranker()

    found = await rerank.find_passages(
        None,  # type: ignore[arg-type]  # the fake search needs no database
        query="q",
        session_id="s1",
        embedder=None,  # type: ignore[arg-type]
        k=3,
        reranker=reranker,
        candidates=7,
    )

    assert reranker.top_k == 7
    assert labels(found) == ["hb1", "law6", "law5"]


def test_query_results_are_rounded_for_the_model_only() -> None:
    result = QueryResult(
        columns=["department", "avg_overtime", "total"],
        rows=[["Sales", 13.333333333333334, 40]],
        truncated=False,
    )

    assert format_result_table(result) == "department | avg_overtime | total\nSales | 13.33 | 40"
    assert result.rows[0][1] == 13.333333333333334
    values = (6.0, 100.0, 187.5, 0.004, 0.0)
    assert [format_cell(v) for v in values] == ["6", "100", "187.5", "0.004", "0"]
