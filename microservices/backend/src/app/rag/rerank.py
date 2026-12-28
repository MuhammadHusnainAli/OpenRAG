"""Cross-encoder reranking (local, CPU, ONNX via FastEmbed).

Vector search compares a query and a passage that were embedded separately; a
cross-encoder reads them together and orders the shortlist far more precisely.
"""

from __future__ import annotations

import asyncio
import math
from functools import lru_cache

from app.config import get_settings
from app.core.logging import get_logger

log = get_logger("rerank")
_settings = get_settings()
_MAX_CHARS = 2000   # the model reads ~512 tokens; don't tokenise what it will drop


@lru_cache
def _model():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(_settings.rerank_model)


def _scores(query: str, texts: list[str]) -> list[float]:
    raw = _model().rerank(query, [t[:_MAX_CHARS] for t in texts], batch_size=8)
    return [1 / (1 + math.exp(-s)) for s in raw]


async def rerank(query: str, hits: list[dict]) -> list[dict]:
    """Best first, with ``score`` replaced by relevance in 0..1. Falls back to the
    fused order if the model is disabled or fails — worse ranking beats no answer."""
    if not _settings.rerank_model or len(hits) < 2:
        return hits
    try:
        scores = await asyncio.to_thread(
            _scores, query, [f"{h['section'] or h['source']}\n{h['text']}" for h in hits]
        )
    except Exception as exc:  # noqa: BLE001
        log.error("rerank.failed", error=str(exc))
        return hits
    ranked = sorted(zip(scores, hits, strict=True), key=lambda pair: pair[0], reverse=True)
    return [{**hit, "score": round(score, 4)} for score, hit in ranked]
