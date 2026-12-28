"""Periodic housekeeping, scheduled by Celery beat (see ``core/celery_app.py``)."""

from __future__ import annotations

from sqlalchemy import text

from app.core.celery_app import celery_app
from app.core.db import system_session
from app.core.logging import get_logger
from app.services.ingestion import run_async

log = get_logger("maintenance")


async def _prune() -> None:
    async with system_session() as db:
        await db.execute(text("SELECT prune_expired(), prune_token_usage()"))
        await db.commit()
    log.info("maintenance.pruned")


@celery_app.task(name="app.services.maintenance.prune_expired")
def prune_expired() -> None:
    run_async(_prune())
