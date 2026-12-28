"""API-key data access. Only SHA-256 hashes are stored."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.models import ApiKey

_TOUCH_INTERVAL = dt.timedelta(minutes=5)


async def create(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    name: str,
    key_prefix: str,
    key_hash: str,
    expires_at: dt.datetime | None,
) -> ApiKey:
    key = ApiKey(
        user_id=user_id, name=name, key_prefix=key_prefix, key_hash=key_hash, expires_at=expires_at
    )
    db.add(key)
    await db.flush()
    return key


async def list_for_user(db: AsyncSession, user_id: uuid.UUID) -> list[ApiKey]:
    res = await db.execute(
        select(ApiKey).where(ApiKey.user_id == user_id).order_by(ApiKey.created_at.desc())
    )
    return list(res.scalars().all())


async def count_for_user(db: AsyncSession, user_id: uuid.UUID) -> int:
    res = await db.execute(
        select(func.count()).select_from(ApiKey).where(ApiKey.user_id == user_id)
    )
    return int(res.scalar() or 0)


async def get_active_by_hash(db: AsyncSession, key_hash: str) -> ApiKey | None:
    res = await db.execute(
        select(ApiKey).where(
            ApiKey.key_hash == key_hash,
            or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > func.now()),
        )
    )
    return res.scalar_one_or_none()


async def touch(db: AsyncSession, key: ApiKey) -> None:
    """Record usage, at most once per interval so busy keys don't write per request."""
    now = dt.datetime.now(dt.UTC)
    if key.last_used_at is None or now - key.last_used_at > _TOUCH_INTERVAL:
        await db.execute(update(ApiKey).where(ApiKey.id == key.id).values(last_used_at=now))


async def delete_owned(db: AsyncSession, key_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    res = await db.execute(
        delete(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user_id).returning(ApiKey.id)
    )
    return res.first() is not None
