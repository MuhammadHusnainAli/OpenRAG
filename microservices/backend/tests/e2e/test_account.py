"""E2E account security: lockout, refresh reuse, password change, API keys."""

from __future__ import annotations

import pytest

from app.core import rate_limit
from app.core.db import system_session
from app.data.models import AuthProvider
from app.data.repositories import login as login_repo
from app.data.repositories import tenants as tenant_repo
from app.data.repositories import users as user_repo
from app.services import oauth_service
from tests._support import PASSWORD

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _no_ip_limit(monkeypatch):
    """These flows make many credential calls; the per-IP limit has its own test."""
    monkeypatch.setattr(rate_limit._settings, "rate_limit_auth", "1000/minute")


async def test_repeated_failures_lock_the_account(make_user, client):
    _, email = await make_user()
    for _ in range(login_repo.LOCK_THRESHOLD):
        r = await client.post("/api/auth/login", json={"email": email, "password": "nope"})
        assert r.status_code == 401
    # even the right password is refused while locked
    r = await client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 429
    assert r.json()["code"] == "account_locked"


async def test_refresh_reuse_revokes_the_family(make_user):
    c, _ = await make_user()
    stolen = c.cookies["refresh_token"]
    assert (await c.post("/api/auth/refresh")).status_code == 200
    current = c.cookies["refresh_token"]
    assert current != stolen

    c.cookies.clear()
    r = await c.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={stolen}"})
    assert r.status_code == 401
    # the legitimate successor is dead too
    r = await c.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={current}"})
    assert r.status_code == 401


async def test_change_password(make_user, client):
    c, email = await make_user()
    old_refresh = c.cookies["refresh_token"]
    new = "anotherlongpassword2"

    r = await c.post(
        "/api/me/password", json={"current_password": "wrong", "new_password": new}
    )
    assert r.status_code == 400 and r.json()["code"] == "wrong_password"

    r = await c.post(
        "/api/me/password", json={"current_password": PASSWORD, "new_password": new}
    )
    assert r.status_code == 200
    assert (await c.post("/api/auth/refresh")).status_code == 200  # this session survives

    r = await client.post(
        "/api/auth/refresh", headers={"Cookie": f"refresh_token={old_refresh}"}
    )
    assert r.status_code == 401
    r = await client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 401
    r = await client.post("/api/auth/login", json={"email": email, "password": new})
    assert r.status_code == 200


async def test_api_key_lifecycle(make_user, client):
    c, email = await make_user()
    r = await c.post("/api/me/api-keys", json={"name": "ci", "expires_in_days": 30})
    assert r.status_code == 201
    created = r.json()
    raw = created["key"]
    assert raw.startswith("orag_") and raw.startswith(created["key_prefix"])
    auth = {"Authorization": f"Bearer {raw}"}

    assert (await client.get("/api/me", headers=auth)).json()["email"] == email
    r = await client.post("/api/sessions", json={"title": "via key"}, headers=auth)
    assert r.status_code == 201

    # a leaked key must not be able to manage credentials
    r = await client.post("/api/me/api-keys", json={"name": "x"}, headers=auth)
    assert r.status_code == 403

    [listed] = (await c.get("/api/me/api-keys")).json()
    assert "key" not in listed and listed["last_used_at"] is not None

    # someone else can't revoke it; the owner can
    other, _ = await make_user()
    assert (await other.delete(f"/api/me/api-keys/{created['id']}")).status_code == 404
    assert (await c.delete(f"/api/me/api-keys/{created['id']}")).status_code == 204
    assert (await client.get("/api/me", headers=auth)).status_code == 401


async def test_oauth_link_drops_unproven_password(client):
    """Pre-registering a victim's address must not leave a working password behind."""
    async with system_session() as db:
        company = await tenant_repo.create(db, "Squatter")
        squatted = await user_repo.create(
            db, email="victim@example.com", tenant_id=company.id, role="admin", password_hash="h"
        )
        await db.commit()
        identity = oauth_service.Identity("g-1", "victim@example.com", True, "V", None)
        user = await oauth_service.login_or_create(db, AuthProvider.google, identity)
        await db.commit()
        assert user.id == squatted.id
        assert user.email_verified is True
        assert user.password_hash is None


async def test_ip_rate_limit(client, monkeypatch):
    monkeypatch.setattr(rate_limit._settings, "rate_limit_auth", "2/minute")
    body = {"email": "a@example.com", "password": "x"}
    codes = []
    for i in range(3):
        # a spoofed X-Forwarded-For must not buy a fresh allowance
        r = await client.post(
            "/api/auth/login", json=body, headers={"X-Forwarded-For": f"10.0.0.{i}"}
        )
        codes.append(r.status_code)
    assert codes == [401, 401, 429]
    assert "retry-after" in r.headers and "x-request-id" in r.headers
