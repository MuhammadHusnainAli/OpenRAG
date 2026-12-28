"""The API behind the admin portal, as a service of its own.

It shares the backend's data layer and sign-in, so the same row-level security applies,
but it can be placed, restricted and restarted separately. The main API has none of
these routes.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from admin_api import routes
from app.api.routers import auth, config, health, me
from app.api.schemas.auth import MessageResponse
from app.api.schemas.common import UserOut
from app.config import get_settings
from app.core import broker, token_cache
from app.core.db import engine, system_session
from app.core.logging import configure_logging
from app.rag.qdrant import qdrant
from app.web import build_app

configure_logging(production=get_settings().is_production)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # subscribe first, then load: a logout landing in between would be missed otherwise
    await broker.connect()
    async with system_session() as db:
        token_cache.bulk_load(await token_cache.load_active(db))
    yield
    await broker.close()
    await qdrant.close()
    await engine.dispose()


# signing in and out, and nothing else of the main API's account routes
session = APIRouter(tags=["auth"])
for name, handler, out in (
    ("login", auth.login, UserOut),
    ("refresh", auth.refresh, MessageResponse),
    ("logout", auth.logout, MessageResponse),
):
    session.add_api_route(f"/api/auth/{name}", handler, methods=["POST"], response_model=out)
session.add_api_route("/api/me", me.get_me, response_model=UserOut)

app = build_app(
    "OpenRAG administration", (session, routes.router, config.router, health.router), lifespan
)
