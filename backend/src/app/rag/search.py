"""The one retrieval path: hybrid search -> rerank -> de-duplicate -> expand.

Every query runs inside a ``Scope``. Scopes are only built by the constructors
below, which require the tenant identifiers, so no call site can forget the filter.
Treat any retrieval path without a scope as a critical bug.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from dataclasses import dataclass
from typing import Literal

from qdrant_client import models

from app.config import get_settings
from app.rag.embeddings import embed_dense_query, embed_sparse
from app.rag.index import LIBRARY, point_id
from app.rag.qdrant import DENSE, SPARSE, qdrant
from app.rag.rerank import rerank

_settings = get_settings()

SearchType = Literal["hybrid", "dense", "sparse"]
MAX_TOP_K = 20
# rank with the compressed vectors, then rescore three times the shortlist exactly
_PRECISE = models.SearchParams(
    hnsw_ef=128, quantization=models.QuantizationSearchParams(rescore=True, oversampling=3.0)
)


@dataclass(frozen=True)
class Scope:
    """What a caller may retrieve from. Bound by the server, never by the model."""

    filter: models.Filter


def _match(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


@dataclass(frozen=True)
class SearchFilter:
    """Narrows a search inside its scope. Never widens it."""

    file_type: str | None = None
    uploaded_from: dt.date | None = None    # both ends included, UTC days
    uploaded_to: dt.date | None = None

    def conditions(self) -> list[models.FieldCondition]:
        out = []
        if self.file_type:
            kind = self.file_type.lower().lstrip(".")
            kinds = ["html", "htm"] if kind == "html" else [kind]
            out.append(models.FieldCondition(key="file_type", match=models.MatchAny(any=kinds)))
        if self.uploaded_from or self.uploaded_to:
            end = self.uploaded_to and self.uploaded_to + dt.timedelta(days=1)
            out.append(
                models.FieldCondition(
                    key="uploaded_at",
                    range=models.DatetimeRange(gte=self.uploaded_from, lt=end),
                )
            )
        return out


def conversation_scope(
    *, tenant_id: str, user_id: str, session_id: str, document_ids: list[str] | None = None
) -> Scope:
    """The chat's own files plus the company library."""
    own = models.Filter(must=[_match("user_id", user_id), _match("session_id", session_id)])
    must: list = [
        _match("tenant_id", tenant_id),
        models.Filter(should=[own, _match("place", LIBRARY)]),
    ]
    if document_ids:
        must.append(
            models.FieldCondition(key="document_id", match=models.MatchAny(any=document_ids))
        )
    return Scope(models.Filter(must=must))


def library_scope(*, tenant_id: str) -> Scope:
    return Scope(
        models.Filter(must=[_match("tenant_id", tenant_id), _match("place", LIBRARY)])
    )


def agent_scope(*, tenant_id: str, agent_id: str, version_id: str) -> Scope:
    return Scope(
        models.Filter(
            must=[
                _match("tenant_id", tenant_id),
                _match("agent_id", agent_id),
                _match("version_id", version_id),
            ]
        )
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
        "suspicious": bool(payload.get("suspicious")),
        "verified": bool(payload.get("verified")),
    }


async def _candidates(
    flt: models.Filter, query: str, search_type: SearchType, limit: int
) -> list[dict]:
    common = {"query_filter": flt, "limit": limit, "with_payload": True}
    collection = _settings.qdrant_collection
    if search_type == "dense":
        res = await qdrant.query_points(
            collection,
            query=await embed_dense_query(query),
            using=DENSE,
            search_params=_PRECISE,
            **common,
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
                models.Prefetch(
                    query=dense_vec, using=DENSE, filter=flt, limit=limit, params=_PRECISE
                ),
                models.Prefetch(query=sparse_vec, using=SPARSE, filter=flt, limit=limit),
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
    scope: Scope,
    query: str,
    *,
    search_type: SearchType = "hybrid",
    top_k: int = 8,
    narrow: SearchFilter | None = None,
) -> list[dict]:
    top_k = max(1, min(top_k, MAX_TOP_K))
    shortlist = max(top_k, _settings.rerank_candidates) if _settings.rerank_model else top_k * 2
    flt = models.Filter(must=[*scope.filter.must, *(narrow.conditions() if narrow else [])])
    hits = await _candidates(flt, query, search_type, shortlist)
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
