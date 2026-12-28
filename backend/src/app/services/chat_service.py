"""Conversation chat: load history, persist the user turn, stream the agent."""

from __future__ import annotations

import textwrap
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.agents import stream_agent
from app.agents.tools import DocumentInfo
from app.core.db import session_scope
from app.data.models import Conversation, User
from app.data.repositories import conversations as conv_repo
from app.data.repositories import documents as doc_repo
from app.data.repositories import messages as msg_repo
from app.rag.search import conversation_scope
from app.services import budget, turns
from app.services.errors import Conflict

DEFAULT_TITLE = "New chat"


def title_from(message: str) -> str:
    """First line of the first question, cut at a word boundary."""
    line = " ".join(message.strip().split("\n", 1)[0].split())
    return textwrap.shorten(line, 70, placeholder="…") or DEFAULT_TITLE


async def start_chat(
    db: AsyncSession,
    conv: Conversation,
    user: User,
    message: str,
    document_ids: list[str] | None = None,
) -> AsyncGenerator[dict, None]:
    """Everything that can fail with a proper status code happens here, before the
    response starts. Returns the event stream."""
    if conv.agent_id is not None:
        raise Conflict("This conversation belongs to an agent. Continue it via the agent.")
    await budget.ensure_available(db, user.id)

    if conv.title == DEFAULT_TITLE:
        conv.title = title_from(message)

    async def load_documents() -> list[DocumentInfo]:
        async with session_scope() as own:  # runs while streaming, after `db` is closed
            docs = await doc_repo.list_for_session(own, conv.id)
        return [
            DocumentInfo(str(d.id), d.filename, d.status.value, d.chunk_count)
            for d in docs
            if not document_ids or str(d.id) in document_ids
        ]

    history = await msg_repo.history_as_llm(db, conv.id)
    await msg_repo.add(db, conv.id, "user", message)
    await conv_repo.touch(db, conv.id)
    await db.commit()

    return turns.run(
        stream_agent(
            scope=conversation_scope(
                user_id=str(user.id), session_id=str(conv.id), document_ids=document_ids
            ),
            load_documents=load_documents,
            history=history,
            user_message=message,
        ),
        payer_id=user.id,
        message=message,
        history=history,
        conversation_id=conv.id,
    )
