"""E2E: search, re-index, export, usage/budget, agent guards, health."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from app.config import get_settings
from app.core.db import tenant_session
from app.data.repositories import messages as msg_repo
from app.rag.qdrant import qdrant
from app.services import ingestion, turns
from tests._support import as_owner, ingest, set_tokens_used, upload_file

pytestmark = pytest.mark.e2e


async def _session_with_doc(c):
    sid = (await c.post("/api/sessions", json={"title": "T"})).json()["id"]
    doc = (await c.post(f"/api/sessions/{sid}/documents", files=upload_file())).json()
    await ingest(doc["id"])
    return sid, doc["id"]


async def _points(document_id: str) -> int:
    from qdrant_client import models

    flt = models.Filter(
        must=[
            models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))
        ]
    )
    return (await qdrant.count(get_settings().qdrant_collection, count_filter=flt)).count


async def test_search_is_scoped_to_owner(make_user):
    a, _ = await make_user()
    b, _ = await make_user()
    sid, doc_id = await _session_with_doc(a)
    r = await a.post(f"/api/sessions/{sid}/search", json={"query": "capital"})
    assert r.status_code == 200
    assert [h["document_id"] for h in r.json()] == [doc_id]
    assert "Paris" in r.json()[0]["text"]
    r = await b.post(f"/api/sessions/{sid}/search", json={"query": "capital"})
    assert r.status_code == 404


async def test_reindex_is_idempotent(make_user):
    c, _ = await make_user()
    sid, doc_id = await _session_with_doc(c)
    before = await _points(doc_id)
    r = await c.post(f"/api/sessions/{sid}/documents/{doc_id}/reindex")
    assert r.status_code == 202 and r.json()["status"] == "pending"
    await ingest(doc_id)
    await ingest(doc_id)  # redelivery
    assert await _points(doc_id) == before == 1


async def test_transient_failure_retries_then_fails_cleanly(make_user, monkeypatch):
    c, _ = await make_user()
    sid = (await c.post("/api/sessions", json={})).json()["id"]
    doc = (await c.post(f"/api/sessions/{sid}/documents", files=upload_file())).json()

    async def boom(_texts):
        raise RuntimeError("https://internal-endpoint said no")

    monkeypatch.setattr("app.rag.index.embed_dense", boom)
    with pytest.raises(ingestion.TransientIngestError):
        await ingest(doc["id"], can_retry=True)
    [d] = (await c.get(f"/api/sessions/{sid}/documents")).json()
    assert d["status"] == "pending"
    await ingest(doc["id"])
    [d] = (await c.get(f"/api/sessions/{sid}/documents")).json()
    assert d["status"] == "failed" and "internal-endpoint" not in d["error"]


async def test_broker_outage_marks_upload_failed(make_user, monkeypatch):
    async def down(*_args):
        return False

    monkeypatch.setattr("app.services.document_service.enqueue", down)
    c, _ = await make_user()
    sid = (await c.post("/api/sessions", json={})).json()["id"]
    r = await c.post(f"/api/sessions/{sid}/documents", files=upload_file())
    assert r.status_code == 201 and r.json()["status"] == "failed"


async def test_export(make_user):
    c, _ = await make_user()
    sid, _ = await _session_with_doc(c)
    await c.post(f"/api/sessions/{sid}/chat", json={"message": "hello there"})
    r = await c.get(f"/api/sessions/{sid}/export")
    assert r.headers["content-type"].startswith("text/markdown")
    assert "attachment" in r.headers["content-disposition"]
    assert "hello there" in r.text and "Test answer." in r.text
    r = await c.get(f"/api/sessions/{sid}/export", params={"format": "json"})
    assert len(r.json()["messages"]) == 2


async def test_usage_and_budget(make_user):
    c, email = await make_user()
    sid = (await c.post("/api/sessions", json={})).json()["id"]
    await c.post(f"/api/sessions/{sid}/chat", json={"message": "hi"})
    windows = (await c.get("/api/me/usage")).json()["windows"]
    assert [(w["name"], w["used"], w["limit"], w["frees_at"]) for w in windows] == [
        ("5h", 2, 1_000_000, None), ("24h", 2, 10_000_000, None), ("7d", 2, 100_000_000, None)
    ]

    await set_tokens_used(email, 1_000_000)
    r = await c.post(f"/api/sessions/{sid}/chat", json={"message": "hi"})
    assert r.status_code == 429 and r.json()["code"] == "token_budget_exceeded"
    assert "5-hour usage limit" in r.json()["detail"]
    assert 4.9 * 3600 < int(r.headers["retry-after"]) <= 5.1 * 3600


async def test_the_windows_roll_and_a_company_can_have_its_own(make_user):
    c, email = await make_user()
    sid = (await c.post("/api/sessions", json={})).json()["id"]

    async def ask() -> int:
        return (await c.post(f"/api/sessions/{sid}/chat", json={"message": "hi"})).status_code

    await set_tokens_used(email, 1_000_000, ago="5 hours 10 minutes")
    used = {w["name"]: w["used"] for w in (await c.get("/api/me/usage")).json()["windows"]}
    assert used == {"5h": 0, "24h": 1_000_000, "7d": 1_000_000}
    assert await ask() == 200
    await as_owner("UPDATE tenants SET limit_24h = 1000000")
    assert await ask() == 429
    await as_owner("UPDATE tenants SET limit_24h = 0")      # none at all
    assert await ask() == 200


async def _live_agent(c):
    aid = (await c.post("/api/agents", json={"name": "A"})).json()["id"]
    await c.post(f"/api/agents/{aid}/deploy", json={"mode": "live"})
    return aid


async def test_public_chat_is_charged_to_the_owner(make_user, client):
    owner, email = await make_user()
    aid = await _live_agent(owner)
    r = await owner.patch(f"/api/agents/{aid}/sharing", json={"visibility": "public"})
    url = f"/api/agents/public/{r.json()['public_slug']}/chat"
    assert (await client.post(url, json={"message": "hi"})).status_code == 200
    usage = (await owner.get("/api/me/usage")).json()
    assert usage["windows"][0]["used"] == 2
    await set_tokens_used(email, 1_000_000)
    assert (await client.post(url, json={"message": "hi"})).status_code == 429


async def test_signing_in_does_not_bypass_the_public_key(make_user):
    owner, _ = await make_user()
    other, _ = await make_user(colleague_of=owner)
    aid = await _live_agent(owner)
    sharing = f"/api/agents/{aid}/sharing"
    await owner.patch(sharing, json={"visibility": "public", "public_key": "k"})
    chat = f"/api/agents/{aid}/chat"
    assert (await other.post(chat, json={"message": "hi"})).status_code == 404
    await owner.patch(sharing, json={"visibility": "public", "public_key": ""})
    assert (await other.post(chat, json={"message": "hi"})).status_code == 200


async def test_agent_model_restriction(make_user):
    c, _ = await make_user()
    aid = (await c.post("/api/agents", json={"name": "A"})).json()["id"]
    r = await c.patch(f"/api/agents/{aid}/draft", json={"model": "groq/llama"})
    assert r.status_code == 400 and r.json()["code"] == "model_not_allowed"
    r = await c.patch(f"/api/agents/{aid}/draft", json={"model": "openai/gpt-4o-mini"})
    assert r.status_code == 200


async def test_access_list_and_bad_ids(make_user):
    owner, _ = await make_user()
    _, email = await make_user(colleague_of=owner)
    aid = (await owner.post("/api/agents", json={"name": "A"})).json()["id"]
    await owner.post(f"/api/agents/{aid}/access", json={"email": email})
    [grant] = (await owner.get(f"/api/agents/{aid}/access")).json()
    assert grant["email"] == email
    assert (await owner.delete(f"/api/agents/{aid}/access/not-a-uuid")).status_code == 422


@pytest.mark.parametrize("how", ["close", "cancel"])
async def test_disconnect_saves_partial_answer_and_charges(make_user, how):
    c, _ = await make_user()
    sid = uuid.UUID((await c.post("/api/sessions", json={})).json()["id"])
    uid = uuid.UUID((await c.get("/api/me")).json()["id"])
    [(tenant,)] = await as_owner("SELECT tenant_id FROM users WHERE id = :i", i=uid)

    async def endless():
        while True:
            yield {"type": "token", "data": "partial answer "}
            yield {"type": "step", "id": "s1", "tool": "t", "label": "l", "status": "running"}
            await asyncio.sleep(0)

    first = asyncio.Event()
    gen = turns.run(
        endless(),
        tenant_id=tenant,
        payer_id=uid,
        message="q" * 40,
        history=[],
        conversation_id=sid,
    )

    async def consume():
        async for _ in gen:
            first.set()

    if how == "close":
        await anext(gen)
        await gen.aclose()
    else:
        task = asyncio.create_task(consume())
        await first.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    await asyncio.gather(*turns._tasks)

    async with tenant_session(tenant) as db:
        [msg] = await msg_repo.list_for_conversation(db, sid)
    assert msg.role == "assistant" and msg.content.startswith("partial answer")
    assert msg.complete is False
    assert not msg.steps or msg.steps[0]["status"] == "failed"  # never stored as running
    assert (await c.get("/api/me/usage")).json()["windows"][0]["used"] > 0


async def test_pagination_and_recent_first(make_user):
    c, _ = await make_user()
    ids = [
        (await c.post("/api/sessions", json={"title": str(i)})).json()["id"] for i in range(3)
    ]
    await c.post(f"/api/sessions/{ids[0]}/chat", json={"message": "bump"})
    page = (await c.get("/api/sessions", params={"limit": 1})).json()
    assert [s["id"] for s in page] == [ids[0]]
    assert len((await c.get("/api/sessions", params={"offset": 1})).json()) == 2


async def test_nul_is_rejected_and_long_filename_is_stored(make_user):
    c, _ = await make_user()
    sid = (await c.post("/api/sessions", json={})).json()["id"]
    r = await c.post(f"/api/sessions/{sid}/chat", json={"message": "a\x00b"})
    assert r.status_code == 422
    r = await c.post(f"/api/sessions/{sid}/documents", files=upload_file("x" * 400 + ".txt"))
    assert r.status_code == 201 and len(r.json()["filename"]) == 255


async def test_health(client):
    assert (await client.get("/api/health/live")).status_code == 200
    r = await client.get("/api/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["postgres"] == "ok"
