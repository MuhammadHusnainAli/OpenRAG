"""Direct semantic search: retrieval without an LLM call (no token budget cost)."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.common import SearchRequest
from app.core.logging import get_logger
from app.data.models import AgentVersion, Conversation
from app.guardrails.personal_data import mask_hit
from app.guardrails.policy import load_policy
from app.rag.search import (
    Scope,
    SearchFilter,
    agent_scope,
    conversation_scope,
    library_scope,
    search,
)
from app.services.errors import ServiceError

log = get_logger("search")


async def _search(
    db: AsyncSession, tenant_id: uuid.UUID, scope: Scope, body: SearchRequest
) -> list[dict]:
    policy = await load_policy(db, tenant_id)
    narrow = SearchFilter(body.file_type, body.uploaded_from, body.uploaded_to)
    try:
        hits = await search(
            scope, body.query, search_type=body.search_type, top_k=body.top_k, narrow=narrow
        )
    except Exception as exc:  # noqa: BLE001 — embedding provider / Qdrant failure
        log.error("search.failed", error=str(exc))
        raise ServiceError(
            "Search is temporarily unavailable.", status_code=503, code="search_unavailable"
        ) from exc
    return [mask_hit(h) for h in hits] if policy.mask_personal_data else hits


async def in_conversation(
    db: AsyncSession, conv: Conversation, body: SearchRequest
) -> list[dict]:
    scope = conversation_scope(
        tenant_id=str(conv.tenant_id),
        user_id=str(conv.user_id),
        session_id=str(conv.id),
        document_ids=[str(d) for d in body.document_ids] if body.document_ids else None,
    )
    return await _search(db, conv.tenant_id, scope, body)


async def in_library(
    db: AsyncSession, tenant_id: uuid.UUID, body: SearchRequest
) -> list[dict]:
    return await _search(db, tenant_id, library_scope(tenant_id=str(tenant_id)), body)


async def in_agent_version(
    db: AsyncSession, version: AgentVersion, body: SearchRequest
) -> list[dict]:
    scope = agent_scope(
        tenant_id=str(version.tenant_id),
        agent_id=str(version.agent_id),
        version_id=str(version.id),
    )
    return await _search(db, version.tenant_id, scope, body)
