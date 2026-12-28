"""Qdrant client + collection bootstrap.

One shared collection, two named vectors (dense + sparse), tenant isolation by
payload filtering. ``user_id`` is registered as a tenant payload index so
per-tenant filtering stays fast and hot.
"""

from __future__ import annotations

import asyncio

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from app.config import get_llm_config, get_settings
from app.core.logging import get_logger

_settings = get_settings()

log = get_logger("qdrant")

qdrant = AsyncQdrantClient(
    url=_settings.qdrant_url,
    api_key=_settings.qdrant_api_key,
    timeout=30,
    check_compatibility=False,  # would do blocking network IO at import time
)

DENSE = "dense"
SPARSE = "sparse"


_STARTUP_ATTEMPTS = 10


async def ensure_collection() -> None:
    """Create the collection + indexes if needed. Waits for Qdrant to come up, and
    tolerates several API/worker processes doing this at the same time."""
    for attempt in range(1, _STARTUP_ATTEMPTS + 1):
        try:
            await _ensure_collection()
            return
        except (ResponseHandlingException, UnexpectedResponse) as exc:
            denied = getattr(exc, "status_code", None) in (401, 403)  # waiting won't help
            if denied or attempt == _STARTUP_ATTEMPTS:
                raise
            log.warning("qdrant.not_ready", attempt=attempt, error=type(exc).__name__)
            await asyncio.sleep(min(attempt, 5))


async def _ensure_collection() -> None:
    name = _settings.qdrant_collection
    dim = get_llm_config().embedding.dimensions or 3072
    if not await qdrant.collection_exists(name):
        try:
            await qdrant.create_collection(
                collection_name=name,
                vectors_config={
                    DENSE: models.VectorParams(size=dim, distance=models.Distance.COSINE),
                },
                sparse_vectors_config={
                    SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF),
                },
                # multitenant-friendly HNSW: keep the per-tenant payload graph hot
                hnsw_config=models.HnswConfigDiff(payload_m=16, m=0),
            )
        except UnexpectedResponse:
            if not await qdrant.collection_exists(name):  # else: another process won
                raise

    vectors = (await qdrant.get_collection(name)).config.params.vectors
    actual = vectors[DENSE].size if isinstance(vectors, dict) and DENSE in vectors else None
    if actual != dim:
        raise RuntimeError(
            f"Qdrant collection {name!r} has dimension {actual} but EMBEDDING_DIM is {dim}. "
            "Use a new QDRANT_COLLECTION and re-index after changing embedding models."
        )

    # idempotent; also completes a bootstrap that was interrupted half-way
    await qdrant.create_payload_index(
        name,
        field_name="user_id",
        field_schema=models.KeywordIndexParams(type="keyword", is_tenant=True),
    )
    for field in ("session_id", "document_id", "agent_id", "version_id"):
        await qdrant.create_payload_index(
            name,
            field_name=field,
            field_schema=models.KeywordIndexParams(type="keyword"),
        )
    await qdrant.create_payload_index(
        name, field_name="chunk_index", field_schema=models.PayloadSchemaType.INTEGER
    )


async def _delete_where(**conditions: str) -> None:
    """Delete all points matching every condition."""
    await qdrant.delete(
        _settings.qdrant_collection,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(key=key, match=models.MatchValue(value=value))
                    for key, value in conditions.items()
                ]
            )
        ),
    )


async def delete_by_document(user_id: str, document_id: str) -> None:
    """Delete all points for one document (tenant-scoped)."""
    await _delete_where(user_id=user_id, document_id=document_id)


async def delete_by_session(user_id: str, session_id: str) -> None:
    """Delete all points for a whole conversation (tenant-scoped)."""
    await _delete_where(user_id=user_id, session_id=session_id)


async def delete_by_agent(agent_id: str) -> None:
    """Delete all points for every version of an agent."""
    await _delete_where(agent_id=agent_id)


async def delete_by_agent_document(version_id: str, document_id: str) -> None:
    """Delete points for one document within a version."""
    await _delete_where(version_id=version_id, document_id=document_id)
