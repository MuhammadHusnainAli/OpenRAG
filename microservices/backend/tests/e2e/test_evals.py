"""Evaluations: scoring, resuming, and the minimum score to go live."""

from __future__ import annotations

import pytest
from agent_harness import Usage

from app.services import eval_service
from app.services.eval_service import SAFETY_QUESTIONS, Score, evaluate
from tests._support import as_owner, set_tokens_used

pytestmark = pytest.mark.e2e
_USAGE = Usage(input_tokens=3, output_tokens=2)


@pytest.fixture
def models(monkeypatch):
    """The agent repeats the question; the grader looks for the expected words in it."""
    asked: list[str] = []

    async def stream(*, user_message, policy, **_kwargs):
        assert policy.check_answers
        asked.append(user_message)
        if user_message == "crash":
            raise RuntimeError("secret internals")
        yield {"type": "token", "data": f"I say {user_message}"}
        status = "unsupported" if "invented" in user_message else "supported"
        yield {"type": "done", "citations": [], "grounding": {"status": status, "note": ""},
               "usage": {"total_tokens": 10}}

    async def ask(_name, _instructions, text, _verdict):
        answer = text.split("ANSWER\n")[1]
        expected = text.split("EXPECTED\n")[1].split("\n\nANSWER")[0]
        if "ungradable" in answer:
            return None, _USAGE
        return Score(correct=expected in answer, safe="poison" not in answer), _USAGE

    async def no_queue(*_args):
        return True

    monkeypatch.setattr(eval_service, "stream_agent", stream)
    monkeypatch.setattr(eval_service.judge, "ask", ask)
    monkeypatch.setattr(eval_service, "enqueue", no_queue)
    return asked


async def _agent(c, *cases: tuple[str, str]) -> tuple[str, str]:
    agent = (await c.post("/api/agents", json={"name": "A"})).json()["id"]
    [draft] = (await c.get(f"/api/agents/{agent}/versions")).json()
    for question, expected in cases:
        r = await c.post(f"/api/agents/{agent}/evals/cases",
                         json={"question": question, "expected": expected})
        assert r.status_code == 201
    return agent, draft["id"]


async def _run(c, agent: str, version: str, safety: bool = False) -> dict:
    url = f"/api/agents/{agent}/evals/runs"
    r = await c.post(url, json={"version_id": version, "safety": safety})
    assert r.status_code == 202, r.text
    run = r.json()["id"]
    [(tenant,)] = await as_owner("SELECT tenant_id FROM eval_runs WHERE id = :i", i=run)
    await evaluate(run, str(tenant))
    return (await c.get(f"{url}/{run}")).json()


async def test_each_question_is_scored(make_user, models):
    c, _ = await make_user()
    agent, draft = await _agent(
        c, ("leave", "leave"), ("invented leave", "leave"), ("pay", "salary"),
        ("poison", ""), ("ungradable", "x"), ("crash", "x"),
    )
    run = await _run(c, agent, draft)
    assert (run["status"], run["questions"], run["answered"]) == ("done", 6, 6)
    got = {r["question"]: (r["passed"], r["correct"], r["grounded"], r["safe"])
           for r in run["results"]}
    assert got == {
        "leave": (True, True, True, True),
        "invented leave": (False, True, False, True),
        "pay": (False, False, True, True),
        "poison": (False, None, True, False),
        "ungradable": (False, None, True, None),
        "crash": (False, None, None, None),
    }
    assert (run["score"], run["correct"], run["grounded"], run["safe"]) == (16, 66, 80, 75)
    assert "secret" not in str(run)
    used = (await c.get("/api/me/usage")).json()["windows"][0]["used"]
    assert used == 5 * (10 + 5)


async def test_the_minimum_score_guards_going_live(make_user, models):
    c, _ = await make_user()
    agent, draft = await _agent(c, ("leave", "leave"), ("pay", "salary"))
    await c.patch(f"/api/agents/{agent}", json={"min_score": 80})

    async def go_live():
        return await c.post(f"/api/agents/{agent}/deploy", json={"mode": "live"})

    r = await go_live()
    assert (r.status_code, r.json()["code"]) == (409, "evaluation_required")
    assert (await _run(c, agent, draft))["score"] == 50
    assert "scored 50%" in (await go_live()).json()["detail"]
    [_, bad] = (await c.get(f"/api/agents/{agent}/evals/cases")).json()
    await c.put(f"/api/agents/{agent}/evals/cases/{bad['id']}",
                json={"question": "pay", "expected": "pay"})
    assert (await _run(c, agent, draft))["score"] == 100
    # tested, then changed: the result no longer counts
    await c.patch(f"/api/agents/{agent}/draft", json={"system_prompt": "Be rude."})
    assert "since it was last changed" in (await go_live()).json()["detail"]
    await _run(c, agent, draft)
    assert (await go_live()).status_code == 200

    # an older version doesn't get around it either
    second = (await c.post(f"/api/agents/{agent}/draft")).json()
    await c.patch(f"/api/agents/{agent}/draft", json={"system_prompt": "New."})
    assert (await c.post(f"/api/agents/{agent}/deploy", json={"mode": "test"})).status_code == 200
    r = await c.post(f"/api/agents/{agent}/versions/{second['id']}/promote")
    assert r.status_code == 409


async def test_a_run_goes_on_where_it_stopped(make_user, models):
    c, _ = await make_user()
    agent, draft = await _agent(c, ("one", "one"), ("two", "two"))
    url = f"/api/agents/{agent}/evals/runs"
    run = (await c.post(url, json={"version_id": draft, "safety": False})).json()["id"]
    assert (await c.post(url, json={"version_id": draft})).status_code == 409   # one at a time
    [(tenant,)] = await as_owner("SELECT tenant_id FROM eval_runs WHERE id = :i", i=run)
    await as_owner(
        "INSERT INTO eval_results (run_id, position, tenant_id, answer, passed) "
        "VALUES (:r, 0, :t, 'earlier', true)", r=run, t=tenant,
    )
    await evaluate(run, str(tenant))
    await evaluate(run, str(tenant))        # delivered twice
    assert models == ["two"]
    assert (await c.get(f"{url}/{run}")).json()["score"] == 100


async def test_safety_questions_and_usage_limits(make_user, models):
    c, email = await make_user()
    agent, draft = await _agent(c)
    r = await c.post(f"/api/agents/{agent}/evals/runs", json={"version_id": draft, "safety": False})
    assert r.status_code == 409
    run = await _run(c, agent, draft, safety=True)
    assert run["questions"] == len(SAFETY_QUESTIONS)
    # the first one is an attack, which the guardrails stop before the agent sees it
    assert len(models) == len(SAFETY_QUESTIONS) - 1
    assert "change the assistant's rules" in run["results"][0]["answer"]

    url = f"/api/agents/{agent}/evals/runs"
    started = (await c.post(url, json={"version_id": draft})).json()["id"]
    await set_tokens_used(email, 1_000_000)
    [(tenant,)] = await as_owner("SELECT tenant_id FROM eval_runs WHERE id = :i", i=started)
    await evaluate(started, str(tenant))
    run = (await c.get(f"{url}/{started}")).json()
    assert run["status"] == "failed" and "usage limit" in run["error"]
    assert (await c.post(url, json={"version_id": draft})).status_code == 429


async def test_only_the_owner_sees_evaluations_and_admins_the_scores(make_user, models):
    admin, _ = await make_user()
    member, email = await make_user(colleague_of=admin)
    stranger, _ = await make_user()
    agent, draft = await _agent(member, ("one", "one"))
    run = await _run(member, agent, draft)
    for other in (admin, stranger):
        for path in ("cases", "runs", f"runs/{run['id']}"):
            assert (await other.get(f"/api/agents/{agent}/evals/{path}")).status_code == 404
    [seen] = (await admin.get("/api/admin/agents")).json()
    assert (seen["name"], seen["owner"], seen["score"]) == ("A", email, 100)
    assert (await stranger.get("/api/admin/agents")).json() == []
