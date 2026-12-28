"""Companies: who joins which one, members, invitations and settings."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.email import send_in_background, send_invite_email
from app.core.security import generate_opaque_token, sha256_hex
from app.data.models import Tenant, TenantInvite, User
from app.data.repositories import tenants as tenant_repo
from app.data.repositories import tokens as token_repo
from app.data.repositories import users as user_repo
from app.services.errors import Conflict, NotFound, TokenError

INVITE_TTL = dt.timedelta(days=7)


async def place_new_user(
    db: AsyncSession, *, email: str, name: str | None, invite_token: str | None, email_proven: bool
) -> tuple[uuid.UUID, str]:
    """(company id, role) for an account about to be created.

    Joining takes the invitation link, or an address the identity provider verified.
    Anyone else starts a company of their own and administers it."""
    invite = None
    if invite_token:
        invite = await tenant_repo.find_invite(db, email, sha256_hex(invite_token))
        if invite is None:
            raise TokenError("This invitation is not valid for this email address, or it expired.")
    elif email_proven:
        invite = await tenant_repo.find_invite(db, email)
    if invite is not None:
        await db.delete(invite)
        return invite.tenant_id, invite.role
    tenant = await tenant_repo.create(db, name or email)
    return tenant.id, "admin"


async def invite(
    db: AsyncSession, admin: User, *, email: str, role: str
) -> tuple[TenantInvite, str]:
    """Returns the invitation and its link, so the admin can pass it on by hand
    when the server has no mail set up."""
    if (existing := await user_repo.get_by_email(db, email)) is not None:
        raise Conflict(f"{existing.email} is already a member.")
    raw = generate_opaque_token(32)
    link = f"{get_settings().cors_origins[0].rstrip('/')}/register?invite={raw}"
    row = await tenant_repo.save_invite(
        db,
        email=email,
        role=role,
        token_hash=sha256_hex(raw),
        expires_at=dt.datetime.now(dt.UTC) + INVITE_TTL,
    )
    tenant = await tenant_repo.get(db, admin.tenant_id)
    await db.commit()  # the link must work by the time the mail arrives
    send_in_background(send_invite_email(email, link, tenant.name))
    return row, link


async def revoke_invite(db: AsyncSession, invite_id: uuid.UUID) -> None:
    if not await tenant_repo.delete_invite(db, invite_id):
        raise NotFound("Invitation not found.")


async def update_member(
    db: AsyncSession, user_id: uuid.UUID, *, role: str | None, is_active: bool | None
) -> User:
    user = await user_repo.get_by_id(db, user_id)   # the policies hide other companies
    if user is None:
        raise NotFound("Member not found.")
    loses_admin = user.role == "admin" and user.is_active and (
        role == "member" or is_active is False
    )
    if loses_admin and await tenant_repo.count_active_admins(db) <= 1:
        raise Conflict("A company needs at least one active admin.")
    if role is not None:
        user.role = role
    if is_active is not None:
        user.is_active = is_active
        if not is_active:
            await token_repo.revoke_all_refresh(db, user.id)
    await db.flush()
    return user


async def update_settings(db: AsyncSession, tenant_id: uuid.UUID, changes: dict) -> Tenant:
    tenant = await tenant_repo.get(db, tenant_id)
    for key, value in changes.items():
        setattr(tenant, key, value)
    await db.flush()
    return tenant
