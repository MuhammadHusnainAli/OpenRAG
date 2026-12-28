"""Postgres-backed fixed-window rate limiting.

A sliding window in Redis is replaced by a fixed-window counter table. For each
``(bucket_key, window_start)`` we atomically upsert+increment and compare to the
limit. Keying is per-IP; per-account brute force is handled separately by the
login lockout (``data/repositories/login.py``).

``X-Forwarded-For`` is only honoured when ``TRUSTED_PROXY_COUNT`` says how many of
our own proxies append to it — otherwise anyone could mint a fresh IP per request.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings
from app.core.db import system_session

_settings = get_settings()

_UNITS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}


def parse_rate(spec: str) -> tuple[int, int]:
    """'5/minute' -> (5, 60). Returns (limit, window_seconds)."""
    count, _, unit = spec.partition("/")
    unit = unit.strip().rstrip("s") or "minute"
    return int(count), _UNITS.get(unit, 60)


def client_ip(request: Request) -> str:
    """The peer address, or the entry our outermost trusted proxy appended to
    ``X-Forwarded-For``. Entries further left are client-supplied and ignored."""
    hops = _settings.trusted_proxy_count
    if hops > 0:
        forwarded = [
            p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()
        ]
        if forwarded:
            return forwarded[-min(hops, len(forwarded))]
    return request.client.host if request.client else "unknown"


async def enforce_limit(
    db: AsyncSession, bucket_key: str, spec: str
) -> tuple[bool, int]:
    """Increment the counter for ``bucket_key``. Returns (allowed, retry_after_s)."""
    limit, window = parse_rate(spec)
    now = dt.datetime.now(dt.UTC)
    window_start = dt.datetime.fromtimestamp(
        (int(now.timestamp()) // window) * window, tz=dt.UTC
    )
    row = await db.execute(
        text(
            "INSERT INTO rate_limit_counters (bucket_key, window_start, count) "
            "VALUES (:k, :w, 1) "
            "ON CONFLICT (bucket_key, window_start) "
            "DO UPDATE SET count = rate_limit_counters.count + 1 "
            "RETURNING count"
        ),
        {"k": bucket_key, "w": window_start},
    )
    count = int(row.scalar() or 0)
    if count > limit:
        retry_after = int((window_start.timestamp() + window) - now.timestamp())
        return False, max(retry_after, 1)
    return True, 0


_CREDENTIAL_PATHS = (
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/password-reset",
    "/api/auth/verify/resend",
    "/api/me/password",
)


def spec_for(method: str, path: str) -> tuple[str, str] | None:
    """(bucket, rate) for a request, or None when it is not limited."""
    path = path.rstrip("/")
    if path.startswith(_CREDENTIAL_PATHS):
        return "auth", _settings.rate_limit_auth
    if path.startswith("/api/auth/"):
        return "session", _settings.rate_limit_session
    if method != "POST":
        return None
    if path == "/mcp":
        return "mcp", _settings.rate_limit_mcp
    if path.startswith("/api/library"):
        # before "/search" and "/documents": those limits are for single chats
        kind = "search" if path.endswith("/search") else "library"
        return kind, getattr(_settings, f"rate_limit_{kind}")
    if path.endswith("/chat"):
        return "chat", _settings.rate_limit_chat
    if path.endswith("/search"):
        return "search", _settings.rate_limit_search
    if path.endswith(("/documents", "/knowledge", "/reindex")):
        return "upload", _settings.rate_limit_upload
    return None


class RateLimitMiddleware:
    """Per-IP limits on auth, chat, search and upload routes (pure ASGI)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        match = spec_for(scope["method"], scope["path"]) if scope["type"] == "http" else None
        if match is None:
            await self.app(scope, receive, send)
            return

        bucket, spec = match
        key = f"{bucket}:ip:{client_ip(Request(scope))}"[:255]
        async with system_session() as db:
            allowed, retry_after = await enforce_limit(db, key, spec)
            await db.commit()

        if not allowed:
            response = JSONResponse(
                {"detail": "Rate limit exceeded. Try again later.", "code": "rate_limited"},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
