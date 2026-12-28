"""FastAPI application factory + middleware wiring.

Middleware (outermost → innermost): RequestContext (request id, security headers,
access log) → CORS → RateLimit → routes, so even a 429 carries CORS + security
headers. Domain ``ServiceError``s are mapped to clean JSON so internals never leak.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.routing import Route

from app.agents.providers import close_providers
from app.api.routers import (
    admin,
    agents,
    auth,
    chat,
    config,
    documents,
    health,
    library,
    me,
    sessions,
)
from app.config import get_llm_config, get_settings
from app.core import broker, token_cache
from app.core.db import engine, system_session
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.mcp_server import mcp_app
from app.rag.qdrant import ensure_collection, qdrant
from app.services import upgrade
from app.services.errors import ServiceError

_settings = get_settings()
configure_logging(production=_settings.is_production)
log = get_logger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_collection()
    await upgrade.run()
    # subscribe to revocations first, then load the existing ones: the other way
    # round, a logout landing in between would be missed
    await broker.connect()
    async with system_session() as db:
        token_cache.bulk_load(await token_cache.load_active(db))
    log.info(
        "startup.ready",
        env=_settings.app_env,
        chat_model=get_llm_config().llm.model,
        revocations_loaded=token_cache.size(),
    )
    async with mcp_app.lifespan(app):
        yield
    await close_providers()
    await broker.close()
    await qdrant.close()
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="OpenRAG",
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

    for r in (
        auth.router,
        me.router,
        sessions.router,
        documents.router,
        chat.router,
        agents.router,
        library.router,
        library.feedback_router,
        admin.router,
        config.router,
        health.router,
    ):
        app.include_router(r)

    # a route rather than a mount, which would redirect /mcp to /mcp/
    app.router.routes.append(Route("/mcp", endpoint=mcp_app))
    return app


app = create_app()
