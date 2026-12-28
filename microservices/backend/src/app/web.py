"""What the services have in common: middleware, and errors as clean JSON.

Middleware (outermost → innermost): RequestContext (request id, security headers,
access log) → CORS → RateLimit → routes, so even a 429 carries CORS + security
headers. Domain ``ServiceError``s are mapped here so internals never leak.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.core.logging import get_logger
from app.core.middleware import RequestContextMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.services.errors import ServiceError

_settings = get_settings()
log = get_logger("app")


def build_app(title: str, routers: Iterable[APIRouter], lifespan: Callable) -> FastAPI:
    app = FastAPI(
        title=title,
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if _settings.is_production else "/docs",
        redoc_url=None if _settings.is_production else "/redoc",
        openapi_url=None if _settings.is_production else "/openapi.json",
    )

    # innermost first
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
    )
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(ServiceError)
    async def _service_error_handler(_request: Request, exc: ServiceError):
        return JSONResponse(
            {"detail": exc.detail, "code": exc.code},
            status_code=exc.status_code,
            headers={"Retry-After": str(exc.retry_after)} if exc.retry_after else None,
        )

    @app.exception_handler(IntegrityError)
    async def _conflict_handler(_request: Request, exc: IntegrityError):
        # two requests raced past the same existence check; the DB constraint caught it
        log.warning("db.integrity_error", error=str(exc.orig))
        return JSONResponse(
            {"detail": "Conflicting change. Please retry.", "code": "conflict"}, status_code=409
        )

    @app.exception_handler(Exception)
    async def _unhandled_handler(_request: Request, exc: Exception):
        log.error("http.unhandled", exc_info=exc)
        return JSONResponse(
            {"detail": "Internal server error.", "code": "internal_error"}, status_code=500
        )

    for router in routers:
        app.include_router(router)
    return app
