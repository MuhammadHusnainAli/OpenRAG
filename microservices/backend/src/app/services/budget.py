"""Token limits per person over the last 5 hours, 24 hours and 7 days.

The windows roll: what was used five hours ago stops counting now, not at midnight.
Defaults come from the settings (``USAGE_LIMIT_*``); the server's operator can give a
company others. 0 means no limit.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.data.repositories import tenants as tenant_repo
from app.services.errors import BudgetExceeded

_settings = get_settings()
BUCKET = dt.timedelta(minutes=5)
WINDOWS = {"5h": dt.timedelta(hours=5), "24h": dt.timedelta(hours=24), "7d": dt.timedelta(days=7)}
NAMES = {"5h": "5-hour", "24h": "24-hour", "7d": "7-day"}


@dataclass(frozen=True)
class Window:
    name: str                   # a key of WINDOWS
    used: int
    limit: int                  # 0: none
    frees_at: dt.datetime | None    # when there is room again; None while there is

    @property
    def exhausted(self) -> bool:
        return self.frees_at is not None


def default_limits() -> dict[str, int]:
    return {
        "5h": _settings.usage_limit_5h,
        "24h": _settings.usage_limit_24h,
        "7d": _settings.usage_limit_7d,
    }


async def company_limits(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, int]:
    tenant = await tenant_repo.get(db, tenant_id)
    return default_limits() | {
        name: own for name in WINDOWS if (own := getattr(tenant, f"limit_{name}")) is not None
    }


async def usage_by_member(db: AsyncSession) -> list:
    """Everyone in the session's company, the heaviest use first."""
    now = dt.datetime.now(dt.UTC)
    since = {f"since_{name}": now - length - BUCKET for name, length in WINDOWS.items()}
    sums = ", ".join(
        f"COALESCE(sum(t.tokens) FILTER (WHERE t.bucket > :since_{name}), 0)::bigint AS used_{name}"
        for name in WINDOWS
    )
    rows = await db.execute(
        text(f"SELECT u.id, u.email, {sums} FROM users u "
             "LEFT JOIN token_usage t ON t.user_id = u.id AND t.bucket > :since_7d "
             "GROUP BY u.id ORDER BY used_7d DESC, u.email"),
        since,
    )
    return list(rows.all())


def _window(
    name: str, buckets: list[tuple[dt.datetime, int]], limit: int, now: dt.datetime
) -> Window:
    """``buckets`` are ordered by time."""
    length = WINDOWS[name]
    inside = [(at, tokens) for at, tokens in buckets if at + BUCKET > now - length]
    used = left = sum(tokens for _, tokens in inside)
    if not limit or used < limit:
        return Window(name, used, limit, None)
    for at, tokens in inside:
        left -= tokens
        if left < limit:
            return Window(name, used, limit, at + BUCKET + length)
    return Window(name, used, limit, now + length)


async def windows(db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID) -> list[Window]:
    now = dt.datetime.now(dt.UTC)
    rows = await db.execute(
        text("SELECT bucket, tokens FROM token_usage WHERE user_id = :u AND bucket > :since "
             "ORDER BY bucket"),
        {"u": user_id, "since": now - WINDOWS["7d"] - BUCKET},
    )
    buckets = [(at, int(tokens)) for at, tokens in rows]
    limits = await company_limits(db, tenant_id)
    return [_window(name, buckets, limits[name], now) for name in WINDOWS]


def _wait(seconds: int) -> str:
    minutes = max(1, -(-seconds // 60))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h" if hours else f"{days} d"


async def ensure_available(db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    """Call BEFORE the streaming response starts: once SSE headers are sent the
    status code is fixed and an exception only truncates the stream."""
    full = [w for w in await windows(db, user_id, tenant_id) if w.exhausted]
    if not full:
        return
    last = max(full, key=lambda w: w.frees_at)
    seconds = max(1, int((last.frees_at - dt.datetime.now(dt.UTC)).total_seconds()))
    raise BudgetExceeded(
        f"The {NAMES[last.name]} usage limit is reached. It frees up in {_wait(seconds)}.",
        retry_after=seconds,
    )


async def charge(db: AsyncSession, user_id: uuid.UUID, tokens: int) -> None:
    """In a session that is bound to the person's company."""
    if tokens > 0:
        await db.execute(
            text(
                "INSERT INTO token_usage (user_id, bucket, tokens) "
                "VALUES (:u, date_bin('5 minutes', now(), 'epoch'), :t) "
                "ON CONFLICT (user_id, bucket) DO UPDATE SET tokens = token_usage.tokens + :t"
            ),
            {"u": user_id, "t": tokens},
        )


def estimate_tokens(*texts: str) -> int:
    """Rough count (~4 chars/token) for turns that ended before usage was reported,
    so aborting a stream is not a way around the budget."""
    return sum(len(t) for t in texts) // 4
