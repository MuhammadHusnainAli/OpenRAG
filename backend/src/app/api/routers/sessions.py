"""Conversation (session) CRUD."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.common import (
    CreateSessionRequest,
    RenameSessionRequest,
    SessionDetailOut,
    SessionOut,
)
from app.core.db import DB
from app.core.deps import current_user
from app.data.models import Conversation, Message
from app.services import export_service, session_service

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.get("", response_model=list[SessionOut])
async def list_sessions(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    """Most recently active first."""
    return await session_service.list_for_user(db, user, limit=limit, offset=offset)


@router.post("", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(
    body: CreateSessionRequest, user=Depends(current_user), db: AsyncSession = DB
):
    return await session_service.create(db, user, body.title)


@router.get("/{session_id}", response_model=SessionDetailOut)
async def get_session(
    session_id: str, user=Depends(current_user), db: AsyncSession = DB
):
    conv, messages = await session_service.get_with_messages(db, session_id, user)
    return _detail(conv, messages)


@router.get("/{session_id}/export")
async def export_session(
    session_id: str,
    format: Literal["markdown", "json"] = "markdown",
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    """Download the conversation with its sources."""
    conv, messages = await session_service.get_with_messages(db, session_id, user)
    if format == "json":
        content = _detail(conv, messages).model_dump_json(indent=2)
        media_type, ext = "application/json", "json"
    else:
        content = export_service.to_markdown(conv, messages)
        media_type, ext = "text/markdown", "md"
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="conversation-{conv.id}.{ext}"'},
    )


def _detail(conv: Conversation, messages: list[Message]) -> SessionDetailOut:
    return SessionDetailOut(
        id=conv.id,
        title=conv.title,
        agent_id=conv.agent_id,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=messages,
    )


@router.patch("/{session_id}", response_model=SessionOut)
async def rename_session(
    session_id: str,
    body: RenameSessionRequest,
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    return await session_service.rename(db, session_id, user, body.title)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str, user=Depends(current_user), db: AsyncSession = DB
):
    await session_service.delete(db, session_id, user)
