"""What a company's admin sees: counts and quality signals, not other people's chats."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.catalog import DocumentFilter, GroupBy, Totals, totals
from app.data.models import (
    AgentDocument,
    Document,
    GuardrailEvent,
    Message,
    MessageFeedback,
    User,
)
from app.data.repositories import library as library_repo

_ALL = DocumentFilter(corrections=True)


async def _total(db: AsyncSession, base: Select, model=Document) -> Totals:
    [row] = await totals(db, base, model, _ALL, None)
    return row


async def _count_since(db: AsyncSession, model, since: dt.datetime, *where) -> int:
    stmt = select(func.count()).select_from(model).where(model.created_at >= since, *where)
    return int(await db.scalar(stmt) or 0)


async def document_stats(
    db: AsyncSession, admin: User, flt: DocumentFilter, group_by: GroupBy | None
) -> list[Totals]:
    """Library and chat uploads of the whole company."""
    return await totals(db, select(Document), Document, flt, admin.id, group_by)


async def overview(db: AsyncSession, admin: User) -> dict:
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=30)
    documents = select(Document)
    grouped = {
        f"by_{name}": await totals(db, documents, Document, _ALL, None, group_by=group)
        for name, group in (("type", "file_type"), ("month", "month"), ("status", "status"))
    }
    return {
        "company": admin.company,
        "library": await _total(db, library_repo.query()),
        "chats": await _total(db, documents.where(Document.conversation_id.is_not(None))),
        "agents": await _total(db, select(AgentDocument), AgentDocument),
        **grouped,
        "members": int(await db.scalar(select(func.count(User.id))) or 0),
        "questions_30d": await _count_since(db, Message, since, Message.role == "user"),
        "helpful_30d": await _count_since(
            db, MessageFeedback, since, MessageFeedback.rating == 1
        ),
        "not_helpful_30d": await _count_since(
            db, MessageFeedback, since, MessageFeedback.rating == -1
        ),
        "guardrails_30d": await _count_since(db, GuardrailEvent, since),
    }


async def guardrail_events(db: AsyncSession, limit: int, offset: int) -> list[dict]:
    rows = await db.execute(
        select(GuardrailEvent, User.email)
        .outerjoin(User, User.id == GuardrailEvent.user_id)
        .order_by(GuardrailEvent.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        {
            "id": e.id, "kind": e.kind, "detail": e.detail, "user": email,
            "created_at": e.created_at,
        }
        for e, email in rows
    ]


async def companies(db: AsyncSession) -> list:
    """Every company on this server, as counts. For the server's operator."""
    columns = (
        "id", "name", "created_at", "members", "documents", "pages", "chunks", "bytes",
        "waiting", "failed",
    )
    return list((await db.execute(select(func.company_totals().table_valued(*columns)))).all())
