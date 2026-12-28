"""Per-user daily token budget — the cost guardrail for every LLM call."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core import cache
from app.services.errors import BudgetExceeded

_settings = get_settings()


async def ensure_available(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Call BEFORE the streaming response starts: once SSE headers are sent the
    status code is fixed and an exception only truncates the stream."""
    if await cache.get_daily_tokens(db, user_id) >= _settings.max_tokens_per_user_day:
        raise BudgetExceeded("Daily token budget exhausted. Try again tomorrow.")


async def charge(db: AsyncSession, user_id: uuid.UUID, tokens: int) -> None:
    if tokens > 0:
        await cache.add_daily_tokens(db, user_id, tokens)


def estimate_tokens(*texts: str) -> int:
    """Rough count (~4 chars/token) for turns that ended before usage was reported,
    so aborting a stream is not a way around the budget."""
    return sum(len(t) for t in texts) // 4
