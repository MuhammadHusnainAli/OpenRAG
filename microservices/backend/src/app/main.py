"""The API for people, agents and MCP clients. Administration is its own service."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route

from app.agents.providers import close_providers
from app.api.routers import (
    agents,
    auth,
    chat,
    config,
    documents,
    evals,
    health,
    library,
    me,
    sessions,
)
from app.config import get_llm_config, get_settings
from app.core import broker, token_cache
from app.core.db import engine, system_session
from app.core.logging import configure_logging, get_logger
from app.mcp_server import mcp_app
from app.rag.qdrant import ensure_collection, qdrant
from app.services import upgrade
from app.web import build_app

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


app = build_app(
    "OpenRAG",
    (
        auth.router,
        me.router,
        sessions.router,
        documents.router,
        chat.router,
        agents.router,
        evals.router,
        library.router,
        library.feedback_router,
        config.router,
        health.router,
    ),
    lifespan,
)
# a route rather than a mount, which would redirect /mcp to /mcp/
app.router.routes.append(Route("/mcp", endpoint=mcp_app))
