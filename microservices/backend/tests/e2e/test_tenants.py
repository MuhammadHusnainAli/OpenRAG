"""Companies are kept apart by Postgres itself, not only by the application's queries."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.db import SessionLocal, bind_tenant, system_session, tenant_session
from app.data.models import Conversation, Document, Message, User
from tests._support import PASSWORD, as_owner, ingest, upload_file

pytestmark = pytest.mark.e2e


async def _company(c) -> uuid.UUID:
    me = (await c.get("/api/me")).json()
    [(tenant,)] = await as_owner("SELECT tenant_id FROM users WHERE id = :i", i=me["id"])
    return tenant


async def _with_content(make_user):
    c, email = await make_user()
    sid = (await c.post("/api/sessions", json={"title": "secret"})).json()["id"]
    await c.post(f"/api/sessions/{sid}/chat", json={"message": "hi"})
    await c.post("/api/library", files=upload_file())
    return c, email, await _company(c)


async def test_the_app_login_is_restricted():
    async with SessionLocal() as db:
        row = (
            await db.execute(
                text("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles "
                     "WHERE rolname = current_user")
            )
        ).one()
    assert tuple(row) == ("openrag_app", False, False)


async def test_every_table_has_a_policy():
    rows = await as_owner(
        "SELECT relname FROM pg_class WHERE relkind = 'r' AND NOT relrowsecurity "
        "AND relnamespace = 'public'::regnamespace"
    )
    # counters keyed by address; they hold nothing that belongs to a company
    assert {r[0] for r in rows} == {
        "login_attempts", "rate_limit_counters", "alembic_version"
    }


async def test_a_query_without_a_where_clause_stays_in_the_company(make_user):
    _, _, first = await _with_content(make_user)
    _, _, second = await _with_content(make_user)
    for model in (Conversation, Document, Message, User):
        async with tenant_session(first) as db:
            rows = (await db.scalars(select(model))).all()
        assert rows and {r.tenant_id for r in rows} == {first}
        async with SessionLocal() as db:        # nobody said who is asking
            assert (await db.scalars(select(model))).all() == []
    async with system_session() as db:          # signing in opens accounts, not content
        assert len((await db.scalars(select(User))).all()) == 2
        assert (await db.scalars(select(Document))).all() == []
    assert first != second


async def test_writing_into_another_company_is_refused(make_user):
    _, _, first = await _with_content(make_user)
    _, _, second = await _with_content(make_user)
    async with tenant_session(first) as db:
        changed = await db.execute(
            text("UPDATE documents SET filename = 'x' WHERE tenant_id = :t"), {"t": second}
        )
        assert changed.rowcount == 0
        with pytest.raises(DBAPIError, match="row-level security"):
            await db.execute(
                text("UPDATE documents SET tenant_id = :t"), {"t": second}
            )


async def test_the_company_does_not_leak_through_the_connection_pool(make_user):
    _, _, first = await _with_content(make_user)
    async with SessionLocal() as db:
        await bind_tenant(db, first)
        assert (await db.scalars(select(Document))).all()
        await db.commit()
        # still bound after a commit, which starts a new transaction
        assert (await db.scalars(select(Document))).all()
    for _ in range(12):     # more than the pool keeps
        async with SessionLocal() as db:
            assert (await db.scalars(select(Document))).all() == []


async def test_joining_takes_an_invitation(make_user, client):
    admin, _ = await make_user()
    assert (await admin.get("/api/me")).json()["role"] == "admin"
    member, email = await make_user(colleague_of=admin)
    me = (await member.get("/api/me")).json()
    assert me["role"] == "member"
    assert me["company"] == (await admin.get("/api/me")).json()["company"]
    assert await _company(member) == await _company(admin)
    assert (await admin.get("/api/admin/invites")).json() == []     # used up

    # someone else's invitation
    r = await admin.post("/api/admin/invites", json={"email": "new@example.com"})
    token = r.json()["link"].split("invite=")[1]
    body = {"email": "thief@example.com", "password": PASSWORD, "invite_token": token}
    assert (await client.post("/api/auth/register", json=body)).status_code == 401

    # an address alone proves nothing: without the link it is a new company
    await client.post("/api/auth/register", json={"email": "new@example.com", "password": PASSWORD})
    rows = await as_owner("SELECT tenant_id FROM users WHERE email = 'new@example.com'")
    assert rows[0][0] != await _company(admin)


async def test_colleagues_share_the_library_but_not_chats(make_user):
    admin, _ = await make_user()
    colleague, _ = await make_user(colleague_of=admin)
    stranger, _ = await make_user()
    sid = (await admin.post("/api/sessions", json={"title": "private"})).json()["id"]
    doc = (await admin.post("/api/library", files=upload_file())).json()
    await ingest(doc["id"])

    assert (await colleague.get(f"/api/sessions/{sid}")).status_code == 404
    search = {"query": "capital"}
    assert len((await colleague.post("/api/library/search", json=search)).json()) == 1
    assert (await stranger.post("/api/library/search", json=search)).json() == []
    assert (await stranger.get("/api/library")).json()["items"] == []
    for method, path in (("GET", "/file"), ("POST", "/reindex"), ("DELETE", "")):
        r = await stranger.request(method, f"/api/library/{doc['id']}{path}")
        assert r.status_code == 404
    # members add documents, but only remove their own
    assert (await colleague.delete(f"/api/library/{doc['id']}")).status_code == 403


async def test_agents_are_shared_inside_the_company_or_by_public_link(make_user, client):
    owner, _ = await make_user()
    stranger, email = await make_user()
    aid = (await owner.post("/api/agents", json={"name": "A"})).json()["id"]
    await owner.post(f"/api/agents/{aid}/deploy", json={"mode": "live"})
    r = await owner.post(f"/api/agents/{aid}/access", json={"email": email})
    assert r.status_code == 404
    r = await owner.patch(f"/api/agents/{aid}/sharing", json={"visibility": "public"})
    slug = r.json()["public_slug"]
    r = await stranger.post(f"/api/agents/{aid}/chat", json={"message": "hi"})
    assert r.status_code == 404
    for who in (client, stranger):
        r = await who.post(f"/api/agents/public/{slug}/chat", json={"message": "hi"})
        assert r.status_code == 200 and "Test answer." in r.text
    await owner.patch(f"/api/agents/{aid}/sharing", json={"visibility": "private"})
    assert (await client.get(f"/api/agents/public/{slug}")).status_code == 404
