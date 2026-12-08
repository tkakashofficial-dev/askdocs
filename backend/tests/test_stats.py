"""EventTally: what the stats keep from the streamed events (numbers only)."""

from askdocs.stats import EventTally


def test_tally_keeps_route_tokens_and_verdicts() -> None:
    tally = EventTally()
    for event in (
        {"type": "data-status", "data": {"step": "routing"}},
        {"type": "data-status", "data": {"step": "planning"}},
        {"type": "text-delta", "delta": "Ben worked 24 hours [1]."},
        {"type": "data-citations", "data": {"cited": [1], "invalid": [], "refused": False}},
        {"type": "data-grounding", "data": {"supported": False, "unsupportedClaims": ["x"]}},
        {"type": "data-usage", "data": {"inputTokens": 900, "outputTokens": 120}},
    ):
        tally.observe(event)

    row = tally.to_row()
    assert row.route == "both"
    assert row.refused is False
    assert row.grounded is False
    assert (row.input_tokens, row.output_tokens) == (900, 120)
    assert row.first_token_ms is not None
    assert row.latency_ms >= row.first_token_ms


def test_tally_route_from_steps() -> None:
    data, documents, nothing = EventTally(), EventTally(), EventTally()
    data.observe({"type": "data-status", "data": {"step": "sql"}})
    documents.observe({"type": "data-status", "data": {"step": "searching"}})
    assert (data.route, documents.route, nothing.route) == ("data", "documents", None)
