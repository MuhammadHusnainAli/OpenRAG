"""Companies and invitations."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.models import Tenant, TenantInvite, User


async def create(db: AsyncSession, name: str) -> Tenant:
    tenant = Tenant(name=name[:150])
    db.add(tenant)
    await db.flush()
    return tenant


async def get(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant | None:
    return await db.get(Tenant, tenant_id)


async def list_members(db: AsyncSession) -> list[User]:
    return list((await db.scalars(select(User).order_by(User.created_at))).all())


async def count_active_admins(db: AsyncSession) -> int:
    # locked, so two admins can't demote each other at the same moment
    rows = await db.scalars(
        select(User.id).where(User.role == "admin", User.is_active).with_for_update()
    )
    return len(rows.all())


async def save_invite(
    db: AsyncSession, *, email: str, role: str, token_hash: str, expires_at: dt.datetime
) -> TenantInvite:
    """Inviting the same address again replaces the earlier link."""
    values = {"role": role, "token_hash": token_hash, "expires_at": expires_at}
    stmt = (
        insert(TenantInvite)
        .values(id=uuid.uuid4(), email=email, **values)
        .on_conflict_do_update(constraint="uq_invite_email", set_=values)
        .returning(TenantInvite)
        .execution_options(populate_existing=True)
    )
    return (await db.scalars(stmt)).one()


async def list_invites(db: AsyncSession) -> list[TenantInvite]:
    return list((await db.scalars(select(TenantInvite).order_by(TenantInvite.created_at))).all())


async def find_invite(
    db: AsyncSession, email: str, token_hash: str | None = None
) -> TenantInvite | None:
    stmt = select(TenantInvite).where(
        TenantInvite.email == email, TenantInvite.expires_at > func.now()
    )
    if token_hash is not None:
        stmt = stmt.where(TenantInvite.token_hash == token_hash)
    return (await db.scalars(stmt.order_by(TenantInvite.created_at.desc()).limit(1))).first()


async def delete_invite(db: AsyncSession, invite_id: uuid.UUID) -> bool:
    res = await db.execute(
        delete(TenantInvite).where(TenantInvite.id == invite_id).returning(TenantInvite.id)
    )
    return res.first() is not None
