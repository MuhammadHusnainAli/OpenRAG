"""Integration test of the RAG index/search path against real Qdrant, asserting
version-scoped isolation (embeddings mocked)."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest

from app.data.models import AgentDocument
from app.rag.chunking import Chunk
from app.rag.index import index_agent_document
from app.rag.search import SearchFilter, agent_scope, read_chunks, search, with_neighbours

pytestmark = pytest.mark.integration


async def test_index_then_search_and_version_isolation():
    agent_id, version_id, tenant_id = (str(uuid.uuid4()) for _ in range(3))
    document = AgentDocument(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        agent_id=agent_id,
        version_id=version_id,
        owner_id=uuid.uuid4(),
        filename="france.txt",
        file_type="txt",
        created_at=dt.datetime(2025, 12, 31, 23, 30, tzinfo=dt.UTC),
    )
    document_id = str(document.id)
    scope = agent_scope(tenant_id=tenant_id, agent_id=agent_id, version_id=version_id)

    n = await index_agent_document(
        document,
        [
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

    # filters narrow, with both days included
    december = SearchFilter("txt", dt.date(2025, 12, 1), dt.date(2025, 12, 31))
    assert len(await search(scope, "capital", narrow=december)) == 2
    assert await search(scope, "capital", narrow=SearchFilter("pdf")) == []
    assert await search(scope, "capital", narrow=SearchFilter(None, dt.date(2026, 1, 1))) == []

    # another version of the same agent, or the same ids in another company, see nothing
    ids = {"tenant_id": tenant_id, "agent_id": agent_id, "version_id": version_id}
    for key in ("version_id", "tenant_id"):
        other = agent_scope(**{**ids, key: str(uuid.uuid4())})
        assert await search(other, "capital", top_k=5) == []
        assert await read_chunks(other, document_id, 0, 8) == []
