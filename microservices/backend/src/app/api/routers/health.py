"""Liveness + readiness probes.

``/live`` touches nothing: a dependency blip must not get the process restarted.
``/ready`` (alias ``/health``) checks Postgres and Qdrant for load balancers. The
broker is reported but doesn't fail readiness — chat works without it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core import broker
from app.core.db import system_session
from app.rag.qdrant import qdrant

router = APIRouter(prefix="/api/health", tags=["health"])
_TIMEOUT_S = 3


async def _ping_postgres() -> None:
    async with system_session() as db:
        await db.execute(text("SELECT 1"))


async def _check(probe: Awaitable) -> str:
    try:
        await asyncio.wait_for(probe, _TIMEOUT_S)
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}"


@router.get("/live")
async def live():
    return {"status": "ok"}


@router.get("")
@router.get("/ready")
async def ready():
    postgres, vectors = await asyncio.gather(
        _check(_ping_postgres()), _check(qdrant.get_collections())
    )
    healthy = postgres == vectors == "ok"
    return JSONResponse(
        {
            "status": "ok" if healthy else "degraded",
            "checks": {
                "postgres": postgres,
                "qdrant": vectors,
                "rabbitmq": "ok" if broker.connected else "disconnected",
            },
        },
        status_code=200 if healthy else 503,
    )
