"""Qdrant client + collection bootstrap.

One shared collection, two named vectors (dense + sparse), tenant isolation by
payload filtering: ``tenant_id`` is the tenant index, so each company gets its own
search graph and its points are stored together.

Sized for millions of documents: full vectors and texts stay on disk, and only an
8-bit copy of each vector is held in memory. Searches rank with the copy, then rescore
the shortlist with the originals.
"""

from __future__ import annotations

import asyncio
import uuid

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from app.config import get_llm_config, get_settings
from app.core.logging import get_logger
from app.data.models import AgentDocument, Document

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
_QUANTIZATION = models.ScalarQuantization(
    scalar=models.ScalarQuantizationConfig(
        type=models.ScalarType.INT8, quantile=0.99, always_ram=True
    )
)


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
                    DENSE: models.VectorParams(
                        size=dim, distance=models.Distance.COSINE, on_disk=True
                    ),
                },
                sparse_vectors_config={
                    SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF),
                },
                # multitenant-friendly HNSW: keep the per-tenant payload graph hot
                hnsw_config=models.HnswConfigDiff(payload_m=16, m=0),
                quantization_config=_QUANTIZATION,
                on_disk_payload=True,
                shard_number=_settings.qdrant_shards,
            )
        except UnexpectedResponse:
            if not await qdrant.collection_exists(name):  # else: another process won
                raise

    config = (await qdrant.get_collection(name)).config
    vectors = config.params.vectors
    actual = vectors[DENSE].size if isinstance(vectors, dict) and DENSE in vectors else None
    if actual != dim:
        raise RuntimeError(
            f"Qdrant collection {name!r} has dimension {actual} but EMBEDDING_DIM is {dim}. "
            "Use a new QDRANT_COLLECTION and re-index after changing embedding models."
        )

    if config.quantization_config is None:  # created by an earlier version
        await qdrant.update_collection(
            name,
            quantization_config=_QUANTIZATION,
            vectors_config={DENSE: models.VectorParamsDiff(on_disk=True)},
            collection_params=models.CollectionParamsDiff(on_disk_payload=True),
        )

    # idempotent; also completes a bootstrap that was interrupted half-way
    await qdrant.create_payload_index(
        name,
        field_name="tenant_id",
        field_schema=models.KeywordIndexParams(type="keyword", is_tenant=True),
    )
    for field in (
        "user_id", "session_id", "document_id", "agent_id", "version_id", "place", "file_type"
    ):
        await qdrant.create_payload_index(
            name,
            field_name=field,
            field_schema=models.KeywordIndexParams(type="keyword"),
        )
    await qdrant.create_payload_index(
        name, field_name="chunk_index", field_schema=models.PayloadSchemaType.INTEGER
    )
    await qdrant.create_payload_index(
        name, field_name="uploaded_at", field_schema=models.PayloadSchemaType.DATETIME
    )


async def _delete_where(tenant_id: uuid.UUID, **conditions: object) -> None:
    """Delete one company's points matching every condition."""
    conditions = {"tenant_id": tenant_id, **conditions}
    await qdrant.delete(
        _settings.qdrant_collection,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(key=key, match=models.MatchValue(value=str(value)))
                    for key, value in conditions.items()
                ]
            )
        ),
    )


async def delete_by_document(tenant_id: uuid.UUID, document_id: uuid.UUID) -> None:
    await _delete_where(tenant_id, document_id=document_id)


async def delete_by_session(tenant_id: uuid.UUID, session_id: uuid.UUID) -> None:
    await _delete_where(tenant_id, session_id=session_id)


async def delete_by_agent(tenant_id: uuid.UUID, agent_id: uuid.UUID) -> None:
    """Delete all points for every version of an agent."""
    await _delete_where(tenant_id, agent_id=agent_id)


async def count_unlabelled() -> int:
    """Points indexed before companies existed."""
    missing = models.IsEmptyCondition(is_empty=models.PayloadField(key="tenant_id"))
    result = await qdrant.count(
        _settings.qdrant_collection, count_filter=models.Filter(must=[missing]), exact=False
    )
    return result.count


async def label_document(doc: Document | AgentDocument) -> None:
    await qdrant.set_payload(
        _settings.qdrant_collection,
        payload={
            "tenant_id": str(doc.tenant_id),
            "file_type": doc.file_type or "",
            "uploaded_at": doc.created_at.isoformat(),
        },
        points=models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id", match=models.MatchValue(value=str(doc.id))
                )
            ]
        ),
    )
