"""The company library: documents that belong to no conversation."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import Select, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.catalog import DocumentFilter, apply_filter
from app.data.models import DocStatus, Document

_IS_LIBRARY = Document.conversation_id.is_(None)


def query() -> Select:
    return select(Document).where(_IS_LIBRARY)


async def add(db: AsyncSession, user_id: uuid.UUID, meta: dict, origin: str) -> Document | None:
    """None if the library already holds a file with this content."""
    stmt = (
        insert(Document)
        .values(id=uuid.uuid4(), user_id=user_id, origin=origin, **meta)
        .on_conflict_do_nothing(index_elements=["tenant_id", "sha256"], index_where=_IS_LIBRARY)
        .returning(Document)
    )
    return (await db.scalars(stmt)).one_or_none()


async def get(db: AsyncSession, document_id: uuid.UUID) -> Document | None:
    return (await db.scalars(query().where(Document.id == document_id))).one_or_none()


async def get_by_sha(db: AsyncSession, sha256: str) -> Document | None:
    return (await db.scalars(query().where(Document.sha256 == sha256))).one_or_none()


async def page(
    db: AsyncSession,
    flt: DocumentFilter,
    user_id: uuid.UUID,
    after: tuple[dt.datetime, uuid.UUID] | None,
    limit: int,
) -> list[Document]:
    """Newest first. Continues after a row instead of skipping rows, so page 10,000
    is as fast as page 1."""
    stmt = apply_filter(query(), Document, flt, user_id)
    if after is not None:
        stmt = stmt.where(tuple_(Document.created_at, Document.id) < after)
    stmt = stmt.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit)
    return list((await db.scalars(stmt)).all())


async def requeue_failed(db: AsyncSession) -> int:
    res = await db.execute(
        update(Document)
        .where(_IS_LIBRARY, Document.status == DocStatus.failed)
        .values(status=DocStatus.pending, error=None, queued_at=None, stalls=0)
        .execution_options(synchronize_session=False)
    )
    return res.rowcount
