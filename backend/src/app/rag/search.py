"""The one retrieval path: hybrid search -> rerank -> de-duplicate -> expand.

Every query runs inside a ``Scope``. Scopes are only built by the two constructors
below, which require the tenant identifiers, so no call site can forget the filter.
Treat any retrieval path without a scope as a critical bug.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal

from qdrant_client import models

from app.config import get_settings
from app.rag.embeddings import embed_dense_query, embed_sparse
from app.rag.index import point_id
from app.rag.qdrant import DENSE, SPARSE, qdrant
from app.rag.rerank import rerank

_settings = get_settings()

SearchType = Literal["hybrid", "dense", "sparse"]
MAX_TOP_K = 20


@dataclass(frozen=True)
class Scope:
    """What a caller may retrieve from. Bound by the server, never by the model."""

    filter: models.Filter


def _match(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _tenant_filter(
    user_id: str, session_id: str, document_ids: list[str] | None
) -> models.Filter:
    must = [_match("user_id", user_id), _match("session_id", session_id)]
    if document_ids:
        must.append(
            models.FieldCondition(key="document_id", match=models.MatchAny(any=document_ids))
        )
    return models.Filter(must=must)


def conversation_scope(
    *, user_id: str, session_id: str, document_ids: list[str] | None = None
) -> Scope:
    return Scope(_tenant_filter(user_id, session_id, document_ids))


def agent_scope(*, agent_id: str, version_id: str) -> Scope:
    return Scope(
        models.Filter(must=[_match("agent_id", agent_id), _match("version_id", version_id)])
    )


def _hit(payload: dict, score: float) -> dict:
    return {
        "text": payload["text"],
        "document_id": payload["document_id"],
        "chunk_index": payload["chunk_index"],
        "source": payload["source"],
        "section": payload.get("section") or None,
        "page": payload.get("page_start"),
        "page_end": payload.get("page_end"),
        "score": score,
    }


async def _candidates(
    scope: Scope, query: str, search_type: SearchType, limit: int
) -> list[dict]:
    common = {"query_filter": scope.filter, "limit": limit, "with_payload": True}
    collection = _settings.qdrant_collection
    if search_type == "dense":
        res = await qdrant.query_points(
            collection, query=await embed_dense_query(query), using=DENSE, **common
        )
    elif search_type == "sparse":
        [sparse_vec] = await asyncio.to_thread(embed_sparse, [query])
        res = await qdrant.query_points(collection, query=sparse_vec, using=SPARSE, **common)
    else:  # hybrid — prefetch from both, fuse with RRF
        dense_vec, [sparse_vec] = await asyncio.gather(
            embed_dense_query(query), asyncio.to_thread(embed_sparse, [query])
        )
        res = await qdrant.query_points(
            collection,
            prefetch=[
                models.Prefetch(query=vec, using=name, filter=scope.filter, limit=limit)
                for vec, name in ((dense_vec, DENSE), (sparse_vec, SPARSE))
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            **common,
        )
    return [_hit(p.payload, p.score) for p in res.points]


def _distinct(hits: list[dict]) -> list[dict]:
    """The same passage often exists in several uploaded versions of a document."""
    seen: set[str] = set()
    out = []
    for hit in hits:
        key = " ".join(hit["text"].lower().split())
        if key not in seen:
            seen.add(key)
            out.append(hit)
    return out


async def search(
    scope: Scope, query: str, *, search_type: SearchType = "hybrid", top_k: int = 8
) -> list[dict]:
    top_k = max(1, min(top_k, MAX_TOP_K))
    shortlist = max(top_k, _settings.rerank_candidates) if _settings.rerank_model else top_k * 2
    hits = await _candidates(scope, query, search_type, shortlist)
    return (await rerank(query, _distinct(hits)))[:top_k]


async def read_chunks(scope: Scope, document_id: str, start: int, count: int) -> list[dict]:
    """Consecutive chunks of one document, in reading order."""
    points, _ = await qdrant.scroll(
        _settings.qdrant_collection,
        scroll_filter=models.Filter(
            must=[
                *scope.filter.must,
                _match("document_id", document_id),
                models.FieldCondition(
                    key="chunk_index", range=models.Range(gte=start, lt=start + count)
                ),
            ]
        ),
        limit=count,
        with_payload=True,
    )
    return sorted((_hit(p.payload, 1.0) for p in points), key=lambda h: h["chunk_index"])


async def with_neighbours(hits: list[dict]) -> list[dict]:
    """Small chunks rank precisely but can cut an explanation short. Add the text just
    before and after the best hits as ``context`` for the model."""
    taken = {(h["document_id"], h["chunk_index"]) for h in hits}
    wanted: dict[str, tuple[str, int]] = {}
    for hit in hits[: _settings.expand_top_hits]:
        for index in (hit["chunk_index"] - 1, hit["chunk_index"] + 1):
            key = (hit["document_id"], index)
            if index >= 0 and key not in taken:
                wanted[point_id(*key)] = key
    if not wanted:
        return hits
    # ids derive from the hit's own document, so this can't leave the hit's scope
    points = await qdrant.retrieve(
        _settings.qdrant_collection, ids=list(wanted), with_payload=["text"]
    )
    texts = {wanted[str(p.id)]: p.payload["text"] for p in points}
    return [
        {
            **h,
            "before": texts.get((h["document_id"], h["chunk_index"] - 1)),
            "after": texts.get((h["document_id"], h["chunk_index"] + 1)),
        }
        for h in hits
    ]
