"""Agentic chat — Server-Sent Events stream."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.common import ChatRequest
from app.api.sse import sse_response
from app.core.db import DB
from app.core.deps import current_user
from app.services import chat_service, session_service

router = APIRouter(prefix="/api/sessions", tags=["chat"])


@router.post("/{session_id}/chat")
async def chat(
    session_id: str,
    body: ChatRequest,
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    conv = await session_service.get_owned_or_404(db, session_id, user)
    document_ids = [str(d) for d in body.document_ids] if body.document_ids else None
    return sse_response(
        await chat_service.start_chat(db, conv, user, body.message, document_ids)
    )
