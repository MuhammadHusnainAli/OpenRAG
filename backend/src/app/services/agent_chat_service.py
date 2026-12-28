"""Chat orchestration for custom agents.

Authenticated chat persists to a conversation bound to the agent + version (so
owners and granted users keep history) and is charged to the caller. Public chat
(anonymous, optionally key-gated) stores no messages, accepts prior turns from the
client, and is charged to the agent's owner — somebody has to pay for it.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.agents import stream_agent
from app.agents.tools import DocumentInfo
from app.core.db import session_scope
from app.data.models import Agent, AgentVersion, Conversation, User
from app.data.repositories import agents as agent_repo
from app.data.repositories import conversations as conv_repo
from app.data.repositories import messages as msg_repo
from app.rag.search import agent_scope
from app.services import budget, turns
from app.services.chat_service import title_from
from app.services.errors import NotFound


async def _get_or_create_conversation(
    db: AsyncSession,
    agent: Agent,
    version: AgentVersion,
    user: User,
    message: str,
    conversation_id: str | None,
) -> Conversation:
    if conversation_id:
        conv = await conv_repo.get_owned(db, conversation_id, user.id)
        if conv is None or conv.agent_id != agent.id:
            raise NotFound("Conversation not found.")
        return conv
    conv = await conv_repo.create(db, user_id=user.id, title=title_from(message))
    conv.agent_id = agent.id
    conv.agent_version_id = version.id
    await db.flush()
    return conv


def _events(
    agent: Agent, version: AgentVersion, message: str, history: list[dict]
) -> AsyncGenerator[dict, None]:
    async def load_documents() -> list[DocumentInfo]:
        async with session_scope() as db:
            docs = await agent_repo.list_documents(db, version.id)
        return [DocumentInfo(str(d.id), d.filename, d.status.value, d.chunk_count) for d in docs]

    return stream_agent(
        scope=agent_scope(agent_id=str(agent.id), version_id=str(version.id)),
        load_documents=load_documents,
        instructions=version.system_prompt,
        model=version.model,
        history=history,
        user_message=message,
    )


async def start_chat(
    db: AsyncSession,
    agent: Agent,
    version: AgentVersion,
    user: User,
    message: str,
    conversation_id: str | None = None,
) -> AsyncGenerator[dict, None]:
    await budget.ensure_available(db, user.id)
    conv = await _get_or_create_conversation(
        db, agent, version, user, message, conversation_id
    )

    history = await msg_repo.history_as_llm(db, conv.id)
    await msg_repo.add(db, conv.id, "user", message)
    await conv_repo.touch(db, conv.id)
    await db.commit()

    return turns.run(
        _events(agent, version, message, history),
        payer_id=user.id,
        message=message,
        history=history,
        conversation_id=conv.id,
    )


async def start_public_chat(
    db: AsyncSession,
    agent: Agent,
    version: AgentVersion,
    message: str,
    history: list[dict],
) -> AsyncGenerator[dict, None]:
    await budget.ensure_available(db, agent.owner_id)
    return turns.run(
        _events(agent, version, message, history),
        payer_id=agent.owner_id,
        message=message,
        history=history,
    )
