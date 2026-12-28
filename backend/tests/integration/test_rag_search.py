"""Integration test of the RAG index/search path against real Qdrant, asserting
version-scoped isolation (embeddings mocked)."""

from __future__ import annotations

import uuid

import pytest

from app.rag.chunking import Chunk
from app.rag.index import index_agent_chunks
from app.rag.search import agent_scope, read_chunks, search, with_neighbours

pytestmark = pytest.mark.integration


async def test_index_then_search_and_version_isolation():
    agent_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    document_id = str(uuid.uuid4())
    scope = agent_scope(agent_id=agent_id, version_id=version_id)

    n = await index_agent_chunks(
        agent_id=agent_id,
        version_id=version_id,
        document_id=document_id,
        owner_id=str(uuid.uuid4()),
        source="france.txt",
        chunks=[
            Chunk("The capital of France is Paris.", "Geography", 1, 1),
            Chunk("Paris is on the Seine.", "Geography", 2, 2),
        ],
    )
    assert n == 2

    hits = await search(scope, "capital of France", top_k=5)
    assert len(hits) >= 1
    assert all(h["source"] == "france.txt" for h in hits)

    assert {h["page"] for h in hits} == {1, 2} and hits[0]["section"] == "Geography"

    # reading order + neighbour expansion
    assert [h["page"] for h in await read_chunks(scope, document_id, 0, 8)] == [1, 2]
    first = next(h for h in hits if h["page"] == 1)
    [expanded] = await with_neighbours([first])
    assert expanded["after"] == "Paris is on the Seine." and expanded["before"] is None

    # a different version of the same agent must see nothing (isolation)
    other = agent_scope(agent_id=agent_id, version_id=str(uuid.uuid4()))
    assert await search(other, "capital", top_k=5) == []
    assert await read_chunks(other, document_id, 0, 8) == []
