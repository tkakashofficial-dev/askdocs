"""Usage numbers for the stats page: one ChatEvent row per question, numbers only.

EventTally watches the events the agent streams to the browser and keeps what the stats need
(route, refused, grounding verdict, tokens). The question text is never stored.
"""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.db.models import ChatEvent


class EventTally:
    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.first_token_ms: int | None = None
        self.steps: set[str] = set()
        self.refused = False
        self.grounded: bool | None = None
        self.error = False
        self.input_tokens = 0
        self.output_tokens = 0

    def observe(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        data = event.get("data") or {}
        if kind == "text-delta" and self.first_token_ms is None:
            self.first_token_ms = self._elapsed_ms()
        elif kind == "data-status":
            self.steps.add(str(data.get("step")))
        elif kind == "data-citations":
            self.refused = bool(data.get("refused"))
        elif kind == "data-grounding":
            self.grounded = bool(data.get("supported"))
        elif kind == "data-usage":
            self.input_tokens = int(data.get("inputTokens", 0))
            self.output_tokens = int(data.get("outputTokens", 0))
        elif kind == "error":
            self.error = True

    @property
    def route(self) -> str | None:
        if "planning" in self.steps:
            return "both"
        if "sql" in self.steps:
            return "data"
        if "searching" in self.steps:
            return "documents"
        return None

    def _elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)

    def to_row(self) -> ChatEvent:
        return ChatEvent(
            route=self.route,
            refused=self.refused,
            grounded=self.grounded,
            error=self.error,
            latency_ms=self._elapsed_ms(),
            first_token_ms=self.first_token_ms,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
        )


async def get_stats(db: AsyncSession, daily_cap: int, days: int = 14) -> dict[str, Any]:
    now = datetime.now(UTC)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    e = ChatEvent
    totals = (
        await db.execute(
            select(
                func.count(),
                func.percentile_cont(0.5).within_group(e.latency_ms),
                func.percentile_cont(0.95).within_group(e.latency_ms),
                func.percentile_cont(0.5).within_group(e.first_token_ms),
                func.avg(e.input_tokens + e.output_tokens),
                func.sum(cast(e.refused, Integer)),
                func.sum(cast(e.error, Integer)),
                func.sum(cast(e.grounded.is_(False), Integer)),
            )
        )
    ).one()
    today = await db.scalar(select(func.count()).select_from(e).where(e.created_at >= midnight))
    routes = dict((await db.execute(select(e.route, func.count()).group_by(e.route))).all())
    day = func.date_trunc("day", e.created_at)
    per_day = (
        await db.execute(
            select(day, func.count())
            .where(e.created_at >= midnight - timedelta(days=days - 1))
            .group_by(day)
            .order_by(day)
        )
    ).all()
    count, p50, p95, ttft, tokens, refused, errors, flagged = totals
    return {
        "questions": count,
        "questionsToday": int(today or 0),
        "dailyCap": daily_cap,
        "latencyP50Ms": round(p50) if p50 is not None else None,
        "latencyP95Ms": round(p95) if p95 is not None else None,
        "firstTokenP50Ms": round(ttft) if ttft is not None else None,
        "tokensPerQuestion": round(float(tokens)) if tokens is not None else None,
        "refused": int(refused or 0),
        "errors": int(errors or 0),
        "groundingFlagged": int(flagged or 0),
        "routes": {str(k): v for k, v in routes.items() if k},
        "perDay": [{"day": d.date().isoformat(), "questions": n} for d, n in per_day],
    }
