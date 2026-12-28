"""Integration test of the RAG index/search path against real Qdrant, asserting
version-scoped isolation (embeddings mocked)."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from qdrant_client import models

from app.data.models import AgentDocument, Document
from app.rag import search as search_module
from app.rag.chunking import Chunk
from app.rag.index import index_agent_document, index_document, point_id
from app.rag.search import (
    SearchFilter,
    agent_scope,
    conversation_scope,
    library_scope,
    read_chunks,
    search,
    with_neighbours,
)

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
    [expanded] = await with_neighbours(scope, [first])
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


async def test_the_same_text_everywhere_is_found_only_where_it_belongs(monkeypatch):
    """Two companies, two people in each, a library in each, and two agents with two
    versions in each, all holding the same sentence."""
    now = dt.datetime.now(dt.UTC)
    scopes = {}

    def common(name: str) -> dict:
        return {"id": uuid.uuid4(), "filename": name, "file_type": "txt", "created_at": now}

    for company in "AB":
        tenant = str(uuid.uuid4())
        for person in "12":
            user, chat, name = str(uuid.uuid4()), str(uuid.uuid4()), f"{company}-chat-{person}"
            doc = Document(**common(name), tenant_id=tenant, user_id=user, conversation_id=chat)
            await index_document(doc, [Chunk(f"The secret is {name}.", None, 1, 1)])
            scopes[name] = (
                conversation_scope(tenant_id=tenant, user_id=user, session_id=chat),
                {name, f"{company}-library"},
            )
        name = f"{company}-library"
        doc = Document(
            **common(name), tenant_id=tenant, user_id=user, conversation_id=None, origin="upload"
        )
        await index_document(doc, [Chunk(f"The secret is {name}.", None, 1, 1)])
        scopes[name] = (library_scope(tenant_id=tenant), {name})
        for agent in "12":
            agent_id = str(uuid.uuid4())
            for version in "12":
                name, version_id = f"{company}-agent-{agent}-v{version}", str(uuid.uuid4())
                doc = AgentDocument(
                    **common(name), tenant_id=tenant, agent_id=agent_id,
                    version_id=version_id, owner_id=user,
                )
                await index_agent_document(doc, [Chunk(f"The secret is {name}.", None, 1, 1)])
                scopes[name] = (
                    agent_scope(tenant_id=tenant, agent_id=agent_id, version_id=version_id), {name}
                )
    assert len(scopes) == 14
    for name, (scope, allowed) in scopes.items():
        for kind in ("hybrid", "dense", "sparse"):
            hits = await search(scope, "the secret", search_type=kind, top_k=20)
            assert {h["source"] for h in hits} == allowed, (name, kind)

    # the filter gone, as if by a bug: the second check still lets nothing else through
    monkeypatch.setattr(search_module.Scope, "filter", property(lambda _self: models.Filter(must=[])))
    for name, (scope, allowed) in scopes.items():
        hits = await search(scope, "the secret", top_k=20)
        assert {h["source"] for h in hits} <= allowed, name


async def test_neighbours_stay_in_the_scope():
    ids = {"tenant_id": str(uuid.uuid4()), "agent_id": str(uuid.uuid4())}
    version = str(uuid.uuid4())
    doc = AgentDocument(
        **ids, id=uuid.uuid4(), version_id=version, owner_id=uuid.uuid4(), filename="a.txt",
        file_type="txt", created_at=dt.datetime.now(dt.UTC),
    )
    await index_agent_document(doc, [Chunk("One.", None, 1, 1), Chunk("Two.", None, 1, 1)])
    hit = {"document_id": str(doc.id), "chunk_index": 0}
    assert point_id(str(doc.id), 1) != point_id(str(doc.id), 0)
    [own] = await with_neighbours(agent_scope(**ids, version_id=version), [hit])
    [other] = await with_neighbours(agent_scope(**ids, version_id=str(uuid.uuid4())), [hit])
    assert own["after"] == "Two." and other["after"] is None
