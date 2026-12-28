"""Every search is bound to a company, and to a chat, the library or an agent in it."""

from __future__ import annotations

import datetime as dt

from qdrant_client import models

from app.rag.search import SearchFilter, agent_scope, conversation_scope, library_scope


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
    assert (library.key, library.match.value) == ("place", "library")


def test_selected_documents_narrow_a_chat():
    scope = conversation_scope(tenant_id="t", user_id="u", session_id="s", document_ids=["d"])
    assert any(getattr(c, "key", None) == "document_id" for c in scope.filter.must)
    assert _required(scope.filter)["tenant_id"] == "t"


def test_dates_include_both_ends():
    [kind, days] = SearchFilter(".HTML", dt.date(2025, 12, 1), dt.date(2025, 12, 31)).conditions()
    assert kind.match.any == ["html", "htm"]
    assert days.range.gte.day == 1 and str(days.range.lt)[:10] == "2026-01-01"
