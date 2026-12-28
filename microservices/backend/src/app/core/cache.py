"""Postgres-backed replacements for what Redis used to do.

Covers the access-token (JTI) denylist and the per-user daily token budget.
Rate limiting lives in ``rate_limit.py``. All functions operate on a provided
``AsyncSession``.
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import broker, token_cache


#  access-token denylist 
async def revoke_access_jti(
    db: AsyncSession, jti: str, user_id: str | uuid.UUID, expires_at: dt.datetime
) -> None:
    """Durably revoke (Postgres) + update the local cache + fan out to peers."""
    await db.execute(
        text(
            "INSERT INTO revoked_access_tokens (jti, user_id, expires_at) "
            "VALUES (:jti, :uid, :exp) ON CONFLICT (jti) DO NOTHING"
        ),
        {"jti": jti, "uid": str(user_id), "exp": expires_at},
    )
    exp_epoch = expires_at.timestamp()
    token_cache.add(jti, exp_epoch)             # immediate local consistency
    await broker.publish_revocation(jti, exp_epoch)  # coherence across instances


async def is_access_jti_revoked(db: AsyncSession, jti: str) -> bool:
    """Postgres fallback check (used only when the broker cache is degraded)."""
    row = await db.execute(
        text("SELECT 1 FROM revoked_access_tokens WHERE jti = :jti"), {"jti": jti}
    )
    return row.first() is not None

