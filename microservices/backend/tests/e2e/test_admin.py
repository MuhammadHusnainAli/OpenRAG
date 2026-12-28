"""The admin service: who may use it, and limits per company."""

from __future__ import annotations

import pytest
from admin_api.main import app as admin_app
from httpx import ASGITransport, AsyncClient

from app.main import app
from tests._support import BASE_URL, as_owner, set_tokens_used

pytestmark = pytest.mark.e2e


def _paths(service) -> set[str]:
    return set(service.openapi()["paths"])


async def test_the_main_api_has_no_admin_routes(make_user):
    assert not [p for p in _paths(app) if p.startswith("/api/admin")]
    c, _ = await make_user()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE_URL, cookies=c.cookies
    ) as main:
        assert (await main.get("/api/admin/overview")).status_code == 404


async def test_the_admin_api_has_only_administration_and_sign_in():
    others = {p for p in _paths(admin_app) if not p.startswith(("/api/admin/", "/api/health"))}
    assert others == {
        "/api/auth/login", "/api/auth/refresh", "/api/auth/logout", "/api/me",
        "/api/config", "/api/config/models",
    }


async def test_every_admin_route_is_closed_to_members(make_user):
    admin, _ = await make_user()
    member, _ = await make_user(colleague_of=admin)
    some_id = "00000000-0000-0000-0000-000000000000"
    checked = 0
    for path, methods in admin_app.openapi()["paths"].items():
        if not path.startswith("/api/admin/") or path == "/api/admin/portal":
            continue
        for method in methods:
            url = path
            for name in ("user_id", "invite_id", "feedback_id", "company_id"):
                url = url.replace("{" + name + "}", some_id)
            body = {"email": "x@example.com", "answer": "x"} if method != "get" else None
            r = await member.request(method.upper(), url, json=body)
            assert r.status_code == 403, (method, path, r.text)
            checked += 1
    assert checked >= 14


async def test_usage_per_person_stays_in_the_company(make_user):
    admin, email = await make_user()
    _, colleague = await make_user(colleague_of=admin)
    _, stranger = await make_user()
    await set_tokens_used(colleague, 700)
    await set_tokens_used(colleague, 300, ago="6 hours")
    await set_tokens_used(stranger, 999)
    report = (await admin.get("/api/admin/usage")).json()
    assert report["limits"] == {"5h": 1_000_000, "24h": 10_000_000, "7d": 100_000_000}
    assert [(m["email"], m["used_5h"], m["used_24h"], m["used_7d"]) for m in report["members"]] == [
        (colleague, 700, 1000, 1000), (email, 0, 0, 0)
    ]


async def test_the_operator_sets_limits_per_company(make_user):
    operator, operator_email = await make_user()
    other, email = await make_user()
    [(company,)] = await as_owner("SELECT tenant_id FROM users WHERE email = :e", e=email)
    url = f"/api/admin/companies/{company}/limits"
    assert (await other.patch(url, json={"limit_5h": 0})).status_code == 403

    await as_owner("UPDATE users SET is_superuser = true WHERE email = :e", e=operator_email)
    r = await operator.patch(url, json={"limit_5h": 500, "limit_7d": 0})
    assert r.status_code == 204, r.text
    listed = {c["id"]: c for c in (await operator.get("/api/admin/companies")).json()}
    assert listed[str(company)]["limit_5h"] == 500 and listed[str(company)]["limit_24h"] is None
    limits = {w["name"]: w["limit"] for w in (await other.get("/api/me/usage")).json()["windows"]}
    assert limits == {"5h": 500, "24h": 10_000_000, "7d": 0}
    mine = {w["name"]: w["limit"] for w in (await operator.get("/api/me/usage")).json()["windows"]}
    assert mine["5h"] == 1_000_000

    await operator.patch(url, json={"limit_5h": None})      # back to the server's setting
    limits = {w["name"]: w["limit"] for w in (await other.get("/api/me/usage")).json()["windows"]}
    assert limits["5h"] == 1_000_000 and limits["7d"] == 0
    assert (await operator.patch(url, json={"limit_5h": -1})).status_code == 422
