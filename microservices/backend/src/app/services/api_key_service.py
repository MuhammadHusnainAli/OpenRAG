"""Personal API keys: ``Authorization: Bearer orag_…`` for scripts and integrations."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import API_KEY_PREFIX, generate_opaque_token, sha256_hex
from app.data.models import ApiKey, User
from app.data.repositories import api_keys as key_repo
from app.services.errors import Conflict, NotFound

_settings = get_settings()


async def create(
    db: AsyncSession, user: User, *, name: str, expires_in_days: int | None
) -> tuple[ApiKey, str]:
    """Returns (row, raw key). The raw key is never recoverable afterwards."""
    if await key_repo.count_for_user(db, user.id) >= _settings.max_api_keys_per_user:
        raise Conflict(f"API key limit reached ({_settings.max_api_keys_per_user}).")
    raw = API_KEY_PREFIX + generate_opaque_token(32)
    expires_at = (
        dt.datetime.now(dt.UTC) + dt.timedelta(days=expires_in_days) if expires_in_days else None
    )
    key = await key_repo.create(
        db,
        user_id=user.id,
        name=name,
        key_prefix=raw[:12],
        key_hash=sha256_hex(raw),
        expires_at=expires_at,
    )
    return key, raw


async def list_for_user(db: AsyncSession, user: User) -> list[ApiKey]:
    return await key_repo.list_for_user(db, user.id)


async def revoke(db: AsyncSession, user: User, key_id: uuid.UUID) -> None:
    if not await key_repo.delete_owned(db, key_id, user.id):
        raise NotFound("API key not found.")
