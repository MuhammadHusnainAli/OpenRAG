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
from app.data.catalog import Catalog
from app.data.models import Agent, AgentVersion, Conversation, User
from app.data.repositories import conversations as conv_repo
from app.data.repositories import messages as msg_repo
from app.guardrails.policy import Policy, load_policy, screen_question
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
    agent: Agent, version: AgentVersion, policy: Policy, message: str, history: list[dict]
) -> AsyncGenerator[dict, None]:
    return stream_agent(
        scope=agent_scope(
            tenant_id=str(agent.tenant_id), agent_id=str(agent.id), version_id=str(version.id)
        ),
        catalog=Catalog(agent.tenant_id, version_id=version.id),
        policy=policy,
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
    await budget.ensure_available(db, user.id, user.tenant_id)
    policy = await load_policy(db, agent.tenant_id, version.guardrails)
    conv = await _get_or_create_conversation(
        db, agent, version, user, message, conversation_id
    )
    history = await msg_repo.history_as_llm(db, conv.id)
    # refused: the new conversation is rolled back with the request
    await screen_question(
        policy, message, agent.tenant_id, user.id,
        payer_id=user.id, earlier=turns.questions(history),
    )
    await msg_repo.add(db, conv.id, "user", message)
    await conv_repo.touch(db, conv.id)
    await db.commit()

    return turns.run(
        _events(agent, version, policy, message, history),
        tenant_id=agent.tenant_id,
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
    await budget.ensure_available(db, agent.owner_id, agent.tenant_id)
    policy = await load_policy(db, agent.tenant_id, version.guardrails)
    # the visitor sends the earlier turns too, so those are screened as well
    await screen_question(
        policy, "\n".join([*turns.questions(history), message]), agent.tenant_id,
        payer_id=agent.owner_id,
    )
    return turns.run(
        _events(agent, version, policy, message, history),
        tenant_id=agent.tenant_id,
        payer_id=agent.owner_id,
        message=message,
        history=history,
    )
