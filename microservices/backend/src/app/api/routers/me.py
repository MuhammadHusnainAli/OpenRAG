"""Current-user profile, usage, password and API keys."""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.auth import (
    ApiKeyCreatedOut,
    ApiKeyOut,
    ChangePasswordRequest,
    CreateApiKeyRequest,
    MessageResponse,
)
from app.api.schemas.common import UsageOut, UserOut
from app.config import get_settings
from app.core import cache
from app.core.db import DB
from app.core.deps import (
    current_user,
    interactive_user,
    set_access_cookie,
    set_refresh_cookie,
)
from app.services import api_key_service, auth_service

router = APIRouter(prefix="/api/me", tags=["me"])


@router.get("", response_model=UserOut)
async def get_me(user=Depends(current_user)):
    return user


@router.get("/usage", response_model=UsageOut)
async def get_usage(user=Depends(current_user), db: AsyncSession = DB):
    """Today's LLM token usage against the daily budget (resets at midnight UTC)."""
    used = await cache.get_daily_tokens(db, user.id)
    limit = get_settings().max_tokens_per_user_day
    tomorrow = dt.datetime.now(dt.UTC).date() + dt.timedelta(days=1)
    return UsageOut(
        tokens_used=used,
        tokens_limit=limit,
        tokens_remaining=max(limit - used, 0),
        resets_at=dt.datetime.combine(tomorrow, dt.time(), tzinfo=dt.UTC),
    )


@router.post("/password", response_model=MessageResponse)
async def change_password(
    body: ChangePasswordRequest,
    response: Response,
    user=Depends(interactive_user),
    db: AsyncSession = DB,
):
    access, refresh = await auth_service.change_password(
        db, user, current_password=body.current_password, new_password=body.new_password
    )
    set_access_cookie(response, access)
    set_refresh_cookie(response, refresh)
    return {"detail": "Password updated. Other sessions have been signed out."}


#  API keys
@router.get("/api-keys", response_model=list[ApiKeyOut])
async def list_api_keys(user=Depends(interactive_user), db: AsyncSession = DB):
    return await api_key_service.list_for_user(db, user)


@router.post("/api-keys", response_model=ApiKeyCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    body: CreateApiKeyRequest,
    user=Depends(interactive_user),
    db: AsyncSession = DB,
):
    """The full key is only ever returned here."""
    key, raw = await api_key_service.create(
        db, user, name=body.name, expires_in_days=body.expires_in_days
    )
    return ApiKeyCreatedOut(**ApiKeyOut.model_validate(key).model_dump(), key=raw)


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(
    key_id: uuid.UUID, user=Depends(interactive_user), db: AsyncSession = DB
):
    await api_key_service.revoke(db, user, key_id)
