"""Brings documents indexed before companies existed up to date.

``migrations/`` upgrades the tables. The search index needs the company on every passage,
or nothing indexed earlier would be found again; page counts and upload dates are
filled in along the way so that counting covers old files too.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.core.db import system_session, tenant_session
from app.core.logging import get_logger
from app.data.models import AgentDocument, Document, User
from app.rag.parsing import ParseError, count_pages
from app.rag.qdrant import count_unlabelled, label_document

log = get_logger("upgrade")


def _pages(path: str) -> int | None:
    try:
        return count_pages(path)
    except (OSError, ParseError):
        return None


async def run() -> None:
    """At startup. Safe to repeat and to run in several processes at once."""
    if not (points := await count_unlabelled()):
        return
    log.info("upgrade.started", points=points)
    async with system_session() as db:
        tenant_ids = (await db.scalars(select(User.tenant_id).distinct())).all()
    documents = 0
    for tenant_id in tenant_ids:
        async with tenant_session(tenant_id) as db:
            for model in (Document, AgentDocument):
                for doc in (await db.scalars(select(model))).all():
                    if doc.page_count is None:
                        doc.page_count = await asyncio.to_thread(_pages, doc.storage_path)
                    await label_document(doc)
                    documents += 1
            await db.commit()
    log.info("upgrade.finished", documents=documents)
