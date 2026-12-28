"""Direct semantic search: retrieval without an LLM call (no token budget cost)."""

from __future__ import annotations

from app.api.schemas.common import SearchRequest
from app.core.logging import get_logger
from app.data.models import AgentVersion, Conversation
from app.rag.search import Scope, agent_scope, conversation_scope, search
from app.services.errors import ServiceError

log = get_logger("search")


async def _search(scope: Scope, body: SearchRequest) -> list[dict]:
    try:
        return await search(scope, body.query, search_type=body.search_type, top_k=body.top_k)
    except Exception as exc:  # noqa: BLE001 — embedding provider / Qdrant failure
        log.error("search.failed", error=str(exc))
        raise ServiceError(
            "Search is temporarily unavailable.", status_code=503, code="search_unavailable"
        ) from exc


async def in_conversation(conv: Conversation, body: SearchRequest) -> list[dict]:
    scope = conversation_scope(
        user_id=str(conv.user_id),
        session_id=str(conv.id),
        document_ids=[str(d) for d in body.document_ids] if body.document_ids else None,
    )
    return await _search(scope, body)


async def in_agent_version(version: AgentVersion, body: SearchRequest) -> list[dict]:
    scope = agent_scope(agent_id=str(version.agent_id), version_id=str(version.id))
    return await _search(scope, body)
