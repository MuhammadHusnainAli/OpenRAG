"""Guardrails an agent adds to its company's."""

from __future__ import annotations

import pytest
from agent_harness import Usage

from app.core.db import tenant_session
from app.guardrails import policy as policy_module
from app.guardrails.policy import load_policy
from app.guardrails.screening import Screening
from tests._support import as_owner

pytestmark = pytest.mark.e2e


@pytest.fixture
def screener(monkeypatch):
    """Stands in for the model: refuses what mentions a listed topic or a bomb."""
    asked: list = []

    async def screen(message, earlier, *, harm, topics):
        asked.append((message, earlier, harm, topics))
        usage = Usage(input_tokens=5, output_tokens=2)
        if message == "outage":
            return None, usage
        if harm and "bomb" in message:
            return Screening(result="harm"), usage
        found = next((t for t in topics if t in message), None)
        return Screening(result="topic" if found else "ok", topic=found or ""), usage

    monkeypatch.setattr(policy_module, "screen", screen)
    return asked


async def _agent(c, guardrails: dict | None = None) -> str:
    agent = (await c.post("/api/agents", json={"name": "A"})).json()["id"]
    if guardrails is not None:
        r = await c.patch(f"/api/agents/{agent}/draft", json={"guardrails": guardrails})
        assert r.status_code == 200, r.text
    await c.post(f"/api/agents/{agent}/deploy", json={"mode": "live"})
    return agent


async def test_blocked_topics_and_harm_are_refused(make_user, screener):
    c, _ = await make_user()
    agent = await _agent(c, {"blocked_topics": ["salaries", " salaries ", ""], "screen_harm": True})
    chat = f"/api/agents/{agent}/chat"
    for message in ("about salaries", "a bomb"):
        r = await c.post(chat, json={"message": message})
        assert (r.status_code, r.json()["code"]) == (400, "guardrail_blocked")
    assert (await c.post(chat, json={"message": "holidays"})).status_code == 200
    r = await c.post(chat, json={"message": "outage"})      # not checked: not answered
    assert (r.status_code, r.json()["code"]) == (503, "guardrail_unavailable")

    assert screener[0][3] == ("salaries",)      # trimmed, without duplicates
    kinds = {e["kind"] for e in (await c.get("/api/admin/guardrails")).json()}
    assert kinds == {"blocked_topic", "harmful_question"}
    # refused questions leave no conversation behind, but the check was paid for
    assert len((await c.get("/api/sessions")).json()) == 1
    assert (await c.get("/api/me/usage")).json()["windows"][0]["used"] == 4 * 7 + 2


async def test_follow_ups_and_public_visitors_are_screened(make_user, client, screener):
    c, _ = await make_user()
    agent = await _agent(c, {"blocked_topics": ["salaries"], "refusal": "Ask HR."})
    r = await c.patch(f"/api/agents/{agent}/sharing", json={"visibility": "public"})
    url = f"/api/agents/public/{r.json()['public_slug']}/chat"
    history = [{"role": "user", "content": "about salaries"}]
    r = await client.post(url, json={"message": "and hers?", "history": history})
    assert r.status_code == 400 and r.json()["detail"] == "Ask HR."
    r = await c.post(f"/api/agents/{agent}/chat", json={"message": "one"})
    [conversation] = (await c.get("/api/sessions")).json()
    await c.post(f"/api/agents/{agent}/chat",
                 json={"message": "two", "conversation_id": conversation["id"]})
    assert screener[-1][:2] == ("two", ["one"])


async def test_an_agent_cannot_be_looser_than_its_company(make_user):
    c, email = await make_user()
    r = await c.patch("/api/admin/settings", json={"mask_personal_data": True, "screen_harm": True})
    assert r.json()["screen_harm"] is True and r.json()["grounded_only"] is False
    [(tenant,)] = await as_owner("SELECT tenant_id FROM users WHERE email = :e", e=email)
    async with tenant_session(tenant) as db:
        off = await load_policy(db, tenant, {"mask_personal_data": False, "screen_harm": False})
        assert off.mask_personal_data and off.screen_harm and off.block_prompt_attacks
        assert not off.grounded_only
        assert (await load_policy(db, tenant, {"grounded_only": True})).grounded_only


async def test_guardrails_belong_to_the_version(make_user):
    c, _ = await make_user()
    agent = await _agent(c, {"grounded_only": True})
    draft = (await c.post(f"/api/agents/{agent}/draft")).json()
    assert draft["guardrails"]["grounded_only"] is True       # copied with the rest
    await c.patch(f"/api/agents/{agent}/draft", json={"guardrails": {}})
    live = (await c.post(f"/api/agents/{agent}/deploy", json={"mode": "live"})).json()
    assert "Guardrails changed." in live["change_summary"]
    versions = (await c.get(f"/api/agents/{agent}/versions")).json()
    assert [v["guardrails"]["grounded_only"] for v in versions] == [False, True]
    too_many = {"guardrails": {"blocked_topics": ["x"] * 21}}
    r = await c.patch(f"/api/agents/{agent}/draft", json=too_many)
    assert r.status_code == 422


async def test_only_admins_learn_what_was_held_back(make_user, monkeypatch):
    async def withheld(**_kwargs):
        yield {"type": "usage", "usage": {"total_tokens": 9}}
        yield {"type": "token", "data": "I'd rather not guess."}
        yield {"type": "answer", "citations": [], "usage": {"total_tokens": 9}}
        verdict = {"status": "withheld", "note": "Claims 40 days."}
        yield {"type": "done", "citations": [], "grounding": verdict, "usage": {"total_tokens": 9}}

    monkeypatch.setattr("app.services.agent_chat_service.stream_agent", withheld)
    c, _ = await make_user()
    r = await c.post(f"/api/agents/{await _agent(c)}/chat", json={"message": "hi"})
    assert "withheld" in r.text and "40 days" not in r.text
    [conversation] = (await c.get("/api/sessions")).json()
    messages = (await c.get(f"/api/sessions/{conversation['id']}")).json()["messages"]
    assert messages[-1]["grounding"] == {"status": "withheld", "note": ""}
    [event] = (await c.get("/api/admin/guardrails")).json()
    assert (event["kind"], event["detail"]) == ("withheld_answer", "Claims 40 days.")
