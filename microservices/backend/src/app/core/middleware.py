"""Security headers, request-id and access logging.

Pure ASGI (not ``BaseHTTPMiddleware``) so SSE responses stream straight through
and a client disconnect reaches the endpoint. HSTS is only emitted in production
(it would be wrong over plain-HTTP local dev).
"""

from __future__ import annotations

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings
from app.core.logging import get_logger

_settings = get_settings()
log = get_logger("http")

_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "object-src 'none'"
)
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
_DOCS_PATHS = ("/docs", "/redoc")  # dev only; they load assets from a CDN


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        supplied = Headers(scope=scope).get("x-request-id", "")
        request_id = supplied if _REQUEST_ID_RE.fullmatch(supplied) else uuid.uuid4().hex
        status = 500
        started = time.perf_counter()

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                if not path.startswith(_DOCS_PATHS):
                    headers["Content-Security-Policy"] = _CSP
                if _settings.is_production:
                    headers["Strict-Transport-Security"] = (
                        "max-age=63072000; includeSubDomains; preload"
                    )
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self.app(scope, receive, send_with_headers)
            finally:
                if not path.startswith("/api/health"):
                    # path only — query strings carry verification tokens / OAuth codes
                    log.info(
                        "http.request",
                        method=scope["method"],
                        path=path,
                        status=status,
                        duration_ms=round((time.perf_counter() - started) * 1000, 1),
                    )
