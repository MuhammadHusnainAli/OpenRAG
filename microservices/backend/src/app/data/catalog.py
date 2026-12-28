"""Exact answers about the document collection: lists, counts, pages, dates.

"How many PDFs did I upload in December 2025?" is a database question. Searching
passages can't answer it, so the agent gets this instead. It chooses filters from a
fixed set; it never writes SQL, and what it may see is bound by the server.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import tenant_session
from app.data.models import AgentDocument, DocStatus, Document, User

GroupBy = Literal["file_type", "month", "status", "uploader"]
_FILE_TYPES = {"html": ("html", "htm")}


@dataclass(frozen=True)
class DocumentInfo:
    id: str
    name: str
    status: str
    passages: int
    pages: int | None = None
    uploaded: dt.date | None = None


@dataclass(frozen=True)
class DocumentFilter:
    name: str | None = None
    file_type: str | None = None            # "pdf"
    uploaded_from: dt.date | None = None    # both ends included, UTC days
    uploaded_to: dt.date | None = None
    mine: bool = False
    status: str | None = None
    corrections: bool = False               # include answers corrected by an admin
    folder: str | None = None               # "root", a folder id, or None for everywhere


@dataclass(frozen=True)
class Totals:
    documents: int
    pages: int
    without_pages: int      # files whose format has no pages, or that aren't read yet
    passages: int
    size_bytes: int
    group: str | None = None


def _midnight(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(), tzinfo=dt.UTC)


def like_pattern(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def apply_filter(stmt: Select, model, flt: DocumentFilter, user_id: uuid.UUID | None) -> Select:
    if flt.name:
        pattern = like_pattern(flt.name)
        if model is Document:   # through the trigram index, see match_documents in migrations/
            matches = func.match_documents(pattern).column_valued("matched")
            stmt = stmt.where(model.id.in_(select(matches)))
        else:
            stmt = stmt.where(model.filename.ilike(pattern))
    if flt.file_type:
        kind = flt.file_type.lower().lstrip(".")
        stmt = stmt.where(model.file_type.in_(_FILE_TYPES.get(kind, (kind,))))
    if flt.uploaded_from:
        stmt = stmt.where(model.created_at >= _midnight(flt.uploaded_from))
    if flt.uploaded_to:
        stmt = stmt.where(model.created_at < _midnight(flt.uploaded_to + dt.timedelta(days=1)))
    if flt.status:
        stmt = stmt.where(model.status == DocStatus(flt.status))
    if model is Document:
        if not flt.corrections:
            stmt = stmt.where(model.origin == "upload")
        if flt.mine:
            stmt = stmt.where(model.user_id == user_id)
        if flt.folder == "root":
            stmt = stmt.where(model.folder_id.is_(None))
        elif flt.folder:
            stmt = stmt.where(model.folder_id == uuid.UUID(flt.folder))
    return stmt


async def totals(
    db: AsyncSession,
    base: Select,
    model,
    flt: DocumentFilter,
    user_id: uuid.UUID | None,
    group_by: GroupBy | None = None,
) -> list[Totals]:
    """``base`` selects from ``model`` and limits it to what the caller may see."""
    if group_by == "month":
        group = func.to_char(func.timezone("UTC", model.created_at), text("'YYYY-MM'"))
    elif group_by == "status":
        group = model.status
    elif group_by == "uploader":
        group = User.email
        owner = model.user_id if model is Document else model.owner_id
        base = base.join(User, User.id == owner)
    else:
        group = model.file_type
    measures = (
        func.count(model.id),
        func.coalesce(func.sum(model.page_count), 0),
        func.count(model.id) - func.count(model.page_count),
        func.coalesce(func.sum(model.chunk_count), 0),
        func.coalesce(func.sum(model.size_bytes), 0),
    )
    stmt = apply_filter(base, model, flt, user_id)
    if group_by is None:
        rows = (await db.execute(stmt.with_only_columns(*measures))).all()
        return [Totals(*(int(v) for v in row)) for row in rows]
    stmt = stmt.with_only_columns(group, *measures).group_by(group)
    order = group.desc() if group_by == "month" else measures[0].desc()
    rows = (await db.execute(stmt.order_by(order).limit(60))).all()
    if group_by == "month":     # the newest 60, oldest first
        rows = rows[::-1]
    return [
        Totals(*(int(v) for v in row[1:]), group=str(getattr(row[0], "value", row[0]) or "other"))
        for row in rows
    ]


class Catalog:
    """What a caller may list and count. Three shapes: one agent version; a conversation
    (its own files and the library); or, with neither, the library alone. In the last two
    counts also cover what the user added to any of their chats."""

    def __init__(
        self,
        tenant_id: uuid.UUID,
        *,
        user_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None,
        version_id: uuid.UUID | None = None,
        document_ids: list[str] | None = None,
    ) -> None:
        if conversation_id is not None and version_id is not None:
            raise ValueError("a catalog belongs to a conversation or to an agent version")
        if version_id is None and user_id is None:
            raise ValueError("only an agent's catalog works without a user")
        self._tenant_id = tenant_id
        self._user_id = user_id
        self._conversation_id = conversation_id
        self._version_id = version_id
        self._document_ids = [uuid.UUID(d) for d in document_ids or []]
        self._model = Document if version_id is None else AgentDocument

    @property
    def coverage(self) -> str:
        """Said with every count, so the answer doesn't claim more than it covers."""
        if self._version_id is not None:
            return "Covers this agent's own knowledge."
        return (
            "Covers the company library and the files in the user's own chats, not the "
            "knowledge of custom agents. Dates are UTC."
        )

    def _readable(self) -> Select:
        """Documents the agent can open and search in this chat."""
        if self._version_id is not None:
            return select(AgentDocument).where(AgentDocument.version_id == self._version_id)
        stmt = select(Document).where(
            or_(
                Document.conversation_id.is_(None),
                and_(
                    Document.conversation_id == self._conversation_id,
                    Document.user_id == self._user_id,
                ),
            )
        )
        return stmt.where(Document.id.in_(self._document_ids)) if self._document_ids else stmt

    def _countable(self) -> Select:
        if self._version_id is not None:
            return self._readable()
        return select(Document).where(
            or_(Document.conversation_id.is_(None), Document.user_id == self._user_id)
        )

    async def list(self, flt: DocumentFilter, limit: int = 20) -> tuple[int, list[DocumentInfo]]:
        """(how many match, the newest of them)."""
        model = self._model
        stmt = apply_filter(self._readable(), model, flt, self._user_id)
        async with tenant_session(self._tenant_id) as db:
            total = await db.scalar(stmt.with_only_columns(func.count(model.id)))
            newest = stmt.order_by(model.created_at.desc(), model.id.desc()).limit(limit)
            docs = (await db.scalars(newest)).all()
        return int(total or 0), [
            DocumentInfo(
                str(d.id), d.filename, d.status.value, d.chunk_count, d.page_count,
                d.created_at.astimezone(dt.UTC).date(),
            )
            for d in docs
        ]

    async def count(self, flt: DocumentFilter, group_by: GroupBy | None = None) -> list[Totals]:
        async with tenant_session(self._tenant_id) as db:
            return await totals(
                db, self._countable(), self._model, flt, self._user_id, group_by
            )
