"""The record admins see of what the guardrails did."""

from __future__ import annotations

import uuid

from app.core.db import tenant_session
from app.core.logging import get_logger
from app.data.models import GuardrailEvent

log = get_logger("guardrails")


async def record(
    tenant_id: uuid.UUID, kind: str, detail: str, user_id: uuid.UUID | None = None
) -> None:
    """In its own transaction: the request it belongs to is often about to fail."""
    log.warning("guardrail", kind=kind, tenant_id=str(tenant_id))
    async with tenant_session(tenant_id) as db:
        db.add(GuardrailEvent(kind=kind, detail=detail[:500], user_id=user_id))
        await db.commit()
