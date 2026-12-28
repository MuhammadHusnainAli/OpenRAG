"""Every search is bound to a company, and to a chat, the library or an agent in it."""

from __future__ import annotations

import datetime as dt

import pytest
from qdrant_client import models

from app.rag.search import Scope, SearchFilter, agent_scope, conversation_scope, library_scope


def _required(flt: models.Filter) -> dict:
    return {c.key: c.match.value for c in flt.must if isinstance(c, models.FieldCondition)
            and isinstance(c.match, models.MatchValue)}


def test_every_scope_requires_the_company():
    scopes = [
        conversation_scope(tenant_id="t", user_id="u", session_id="s"),
        library_scope(tenant_id="t"),
        agent_scope(tenant_id="t", agent_id="a", version_id="v"),
    ]
    assert all(_required(s.filter)["tenant_id"] == "t" for s in scopes)


def test_a_chat_reads_its_own_files_and_the_library():
    scope = conversation_scope(tenant_id="t", user_id="u", session_id="s")
    [either] = [c for c in scope.filter.must if isinstance(c, models.Filter)]
    own, library = either.should
    assert _required(own) == {"user_id": "u", "session_id": "s"}
    assert _required(library) == {"place": "library"}


def test_an_agent_reads_one_version_of_itself():
    scope = agent_scope(tenant_id="t", agent_id="a", version_id="v")
    [place] = [c for c in scope.filter.must if isinstance(c, models.Filter)]
    assert [_required(p) for p in place.should] == [{"agent_id": "a", "version_id": "v"}]


def test_a_passage_is_checked_again_after_the_search():
    chat = conversation_scope(tenant_id="t", user_id="u", session_id="s")
    mine = {"tenant_id": "t", "user_id": "u", "session_id": "s", "document_id": "d"}
    shared = {"tenant_id": "t", "user_id": "other", "place": "library", "document_id": "d"}
    assert chat.owns(mine) and chat.owns(shared)
    for wrong in ({"tenant_id": "x"}, {"user_id": "x"}, {"session_id": "x"}):
        assert not chat.owns(mine | wrong)
    assert not chat.owns(shared | {"tenant_id": "x"})
    assert not chat.owns({"document_id": "d"})
    picked = conversation_scope(tenant_id="t", user_id="u", session_id="s", document_ids=["d"])
    assert picked.owns(mine) and not picked.owns(mine | {"document_id": "e"})

    agent = agent_scope(tenant_id="t", agent_id="a", version_id="v")
    passage = {"tenant_id": "t", "agent_id": "a", "version_id": "v"}
    assert agent.owns(passage) and not agent.owns(mine)
    assert not any(agent.owns(passage | {key: "x"}) for key in passage)


def test_a_scope_without_ids_is_refused():
    for bad in (
        lambda: library_scope(tenant_id=""),
        lambda: agent_scope(tenant_id="t", agent_id="", version_id="v"),
        lambda: Scope("t", ()),
        lambda: Scope("t", ({},)),
    ):
        with pytest.raises(ValueError):
            bad()


def test_selected_documents_narrow_a_chat():
    scope = conversation_scope(tenant_id="t", user_id="u", session_id="s", document_ids=["d"])
    assert any(getattr(c, "key", None) == "document_id" for c in scope.filter.must)
    assert _required(scope.filter)["tenant_id"] == "t"


def test_dates_include_both_ends():
    [kind, days] = SearchFilter(".HTML", dt.date(2025, 12, 1), dt.date(2025, 12, 31)).conditions()
    assert kind.match.any == ["html", "htm"]
    assert days.range.gte.day == 1 and str(days.range.lt)[:10] == "2026-01-01"
