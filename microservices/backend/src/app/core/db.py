"""Async SQLAlchemy engine + sessions, each acting for one tenant.

Row-level security in Postgres (``migrations/``) decides which rows a transaction sees,
from two settings this module applies at the start of every transaction. A session
nobody scoped sees no tenant data at all, so a forgotten filter returns nothing
instead of another company's rows.

- ``tenant_session(id)`` / ``bind_tenant``: one company.
- ``system_session()`` / ``bind_system``: account tables, for signing in. No content.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

from fastapi import Depends
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.config import get_settings

_settings = get_settings()

engine = create_async_engine(
    _settings.database_url,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    pool_recycle=1800,
    echo=False,
)


class _ScopedSession(Session):
    """Sync session under ``AsyncSession``; exists so the hook only affects ours."""


SessionLocal = async_sessionmaker(
    engine, expire_on_commit=False, class_=AsyncSession, sync_session_class=_ScopedSession
)

# `true` = until the end of the transaction, so nothing leaks through the pool
_APPLY = text(
    "SELECT set_config('app.tenant_id', :tenant, true), set_config('app.scope', :scope, true)"
)


def _params(info: dict) -> dict[str, str]:
    return {"tenant": info.get("tenant", ""), "scope": info.get("scope", "")}


@event.listens_for(_ScopedSession, "after_begin")
def _apply_scope(session: Session, _transaction, connection) -> None:
    if session.info:
        connection.execute(_APPLY, _params(session.info))


async def _bind(db: AsyncSession, **scope: str) -> None:
    db.info.clear()
    db.info.update(scope)
    if db.in_transaction():
        await db.execute(_APPLY, _params(db.info))


async def bind_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    await _bind(db, tenant=str(tenant_id))


async def bind_system(db: AsyncSession) -> None:
    await _bind(db, scope="system")


def tenant_session(tenant_id: uuid.UUID | str) -> AsyncSession:
    """A standalone session for one company (streams, worker). Use ``async with``;
    the caller commits."""
    return SessionLocal(info={"tenant": str(uuid.UUID(str(tenant_id)))})


def system_session() -> AsyncSession:
    """A standalone session for accounts and counters. Sees no documents or chats."""
    return SessionLocal(info={"scope": "system"})


async def _transactional(session: AsyncSession) -> AsyncGenerator[AsyncSession, None]:
    async with session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """One session per request, unscoped until ``current_user`` binds it."""
    async for session in _transactional(SessionLocal()):
        yield session


async def get_system_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in _transactional(system_session()):
        yield session


# Function scope => the commit happens BEFORE the response is sent. With the default
# (request) scope a client could see a 201 for a row that isn't committed yet, or
# whose commit then fails. Streams must therefore use their own session.
DB = Depends(get_db, scope="function")
SYSTEM_DB = Depends(get_system_db, scope="function")
