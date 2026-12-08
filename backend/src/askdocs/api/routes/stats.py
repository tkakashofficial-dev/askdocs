"""GET /api/stats: usage numbers for the public stats page (no personal data)."""

from typing import Any

from fastapi import APIRouter

from askdocs.api.deps import AppSettings, DbSession
from askdocs.stats import get_stats

router = APIRouter(tags=["stats"])


@router.get("/stats")
async def stats(db: DbSession, settings: AppSettings) -> dict[str, Any]:
    return await get_stats(db, settings.daily_question_cap)
