"""Guardrails for the public demo: per-visitor rate limits and a daily question cap.

- slowapi counts requests per client IP in memory (one server process, so memory is enough).
  Behind the hosting proxy the real IP comes from X-Forwarded-For: run uvicorn with
  --proxy-headers (see the Dockerfile).
- The daily cap counts today's rows in chat_events, so it survives restarts and protects the
  free LLM quota even if many different visitors arrive at once.

C# comparison: like ASP.NET Core's rate-limiting middleware with a fixed-window policy.
"""

from datetime import UTC, datetime

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from askdocs.config import Settings
from askdocs.db.models import ChatEvent

limiter = Limiter(key_func=get_remote_address)

# Filled from Settings by configure(); read when a request arrives.
_limits = {"chat": "10/minute", "upload": "30/hour"}

DAILY_CAP_MESSAGE = (
    "The demo has reached its daily question limit (it runs on free AI quotas). "
    "Please try again tomorrow."
)


def configure(settings: Settings) -> None:
    _limits["chat"] = settings.rate_limit_chat
    _limits["upload"] = settings.rate_limit_upload
    limiter.enabled = settings.rate_limit_enabled
    limiter.reset()


def chat_limit() -> str:
    return _limits["chat"]


def upload_limit() -> str:
    return _limits["upload"]


def rate_limit_handler(request: Request, exc: Exception) -> JSONResponse:
    limit = exc.detail if isinstance(exc, RateLimitExceeded) else "rate limit"
    return JSONResponse(
        {"detail": f"Too many requests ({limit}). Please wait a moment and try again."},
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
    )


async def questions_today(db: AsyncSession) -> int:
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    count = await db.scalar(
        select(func.count()).select_from(ChatEvent).where(ChatEvent.created_at >= midnight)
    )
    return int(count or 0)


async def enforce_daily_cap(db: AsyncSession, cap: int) -> None:
    if cap > 0 and await questions_today(db) >= cap:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, DAILY_CAP_MESSAGE)
