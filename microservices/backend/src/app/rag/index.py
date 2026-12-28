"""Upsert chunks into Qdrant as points with dense + sparse named vectors and a
scoped payload. Used by the ingestion worker.

Embeds and upserts batch by batch, so a large document neither exceeds the
provider's per-request token limit nor sits in memory as one giant vector list.
"""

from __future__ import annotations

import asyncio
import uuid

from qdrant_client import models

from app.config import get_settings
from app.data.models import AgentDocument, Document
from app.guardrails.injection import find_embedded_instruction
from app.rag.chunking import Chunk
from app.rag.embeddings import embed_dense, embed_sparse
from app.rag.qdrant import DENSE, SPARSE, qdrant

_settings = get_settings()
_BATCH = 32
LIBRARY = "library"      # payload value of `place`


def point_id(document_id: str, chunk_index: int) -> str:
    """Deterministic: a redelivered task overwrites instead of duplicating, and a
    chunk's neighbours can be fetched without a search."""
    return str(uuid.uuid5(uuid.UUID(document_id), str(chunk_index)))


async def _index(
    doc: Document | AgentDocument, scope: dict[str, object], chunks: list[Chunk]
) -> int:
    document_id, source = str(doc.id), doc.filename
    scope = {
        **scope,
        "tenant_id": str(doc.tenant_id),
        "file_type": doc.file_type or "",
        "uploaded_at": doc.created_at.isoformat(),
    }
    for start in range(0, len(chunks), _BATCH):
        batch = chunks[start : start + _BATCH]
        texts = [c.embedding_text(source) for c in batch]
        dense, sparse = await asyncio.gather(
            embed_dense(texts), asyncio.to_thread(embed_sparse, texts)
        )
        points = [
            models.PointStruct(
                id=point_id(document_id, start + i),
                vector={DENSE: dense[i], SPARSE: sparse[i]},
                payload={
                    **scope,
                    "document_id": document_id,
                    "chunk_index": start + i,
                    "text": chunk.text,
                    "source": source,
                    "section": chunk.section,
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                    "suspicious": find_embedded_instruction(chunk.text) is not None,
                },
            )
            for i, chunk in enumerate(batch)
        ]
        await qdrant.upsert(_settings.qdrant_collection, points=points, wait=True)
    return len(chunks)


async def index_document(doc: Document, chunks: list[Chunk]) -> int:
    """A chat's or the library's document."""
    scope: dict[str, object] = {"user_id": str(doc.user_id)}
    if doc.conversation_id is None:
        scope["place"] = LIBRARY
        scope["verified"] = doc.origin == "correction"
    else:
        scope["session_id"] = str(doc.conversation_id)
    return await _index(doc, scope, chunks)


async def index_agent_document(doc: AgentDocument, chunks: list[Chunk]) -> int:
    """Custom-agent knowledge, scoped to its version (own vectors)."""
    scope = {
        "agent_id": str(doc.agent_id),
        "version_id": str(doc.version_id),
        "owner_id": str(doc.owner_id),
    }
    return await _index(doc, scope, chunks)
