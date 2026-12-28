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
from app.rag.chunking import Chunk
from app.rag.embeddings import embed_dense, embed_sparse
from app.rag.qdrant import DENSE, SPARSE, qdrant

_settings = get_settings()
_BATCH = 32


def point_id(document_id: str, chunk_index: int) -> str:
    """Deterministic: a redelivered task overwrites instead of duplicating, and a
    chunk's neighbours can be fetched without a search."""
    return str(uuid.uuid5(uuid.UUID(document_id), str(chunk_index)))


async def _index(
    document_id: str, scope: dict[str, str], source: str, chunks: list[Chunk]
) -> int:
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
                },
            )
            for i, chunk in enumerate(batch)
        ]
        await qdrant.upsert(_settings.qdrant_collection, points=points, wait=True)
    return len(chunks)


async def index_chunks(
    *, user_id: str, session_id: str, document_id: str, source: str, chunks: list[Chunk]
) -> int:
    """Index a conversation document, scoped to its user + session."""
    return await _index(document_id, {"user_id": user_id, "session_id": session_id}, source, chunks)


async def index_agent_chunks(
    *,
    agent_id: str,
    version_id: str,
    document_id: str,
    owner_id: str,
    source: str,
    chunks: list[Chunk],
) -> int:
    """Index a custom-agent knowledge document, scoped to its version (own vectors)."""
    scope = {"agent_id": agent_id, "version_id": version_id, "owner_id": owner_id}
    return await _index(document_id, scope, source, chunks)
