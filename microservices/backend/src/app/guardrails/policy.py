"""Which checks apply: the company's, and those an agent adds.

An agent can only be stricter than its company, never looser.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from agent_harness import Usage
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import tenant_session
from app.data.repositories import tenants as tenant_repo
from app.guardrails import events
from app.guardrails.injection import find_attack
from app.guardrails.screening import screen
from app.services import budget
from app.services.errors import ServiceError

REFUSAL = (
    "I couldn't find an answer that the documents back, so I'd rather not guess. "
    "Try other words, or ask about something the documents cover."
)
_SWITCHES = (
    "block_prompt_attacks", "mask_personal_data", "check_answers", "grounded_only", "screen_harm"
)


class AgentGuardrails(BaseModel):
    """What an agent version adds. False means "as the company decided"."""

    model_config = ConfigDict(extra="ignore")
    block_prompt_attacks: bool = False
    mask_personal_data: bool = False
    check_answers: bool = False
    grounded_only: bool = False
    screen_harm: bool = False
    blocked_topics: list[str] = Field(default_factory=list, max_length=20)
    refusal: str = Field("", max_length=500)    # shown instead of an answer; empty: ours

    @field_validator("blocked_topics")
    @classmethod
    def _clean(cls, topics: list[str]) -> list[str]:
        topics = [" ".join(t.split()) for t in topics]
        if any(len(t) > 100 for t in topics):
            raise ValueError("a topic can have at most 100 characters")
        return list(dict.fromkeys(t for t in topics if t))


@dataclass(frozen=True)
class Policy:
    block_prompt_attacks: bool = True
    mask_personal_data: bool = False
    check_answers: bool = True
    grounded_only: bool = False
    screen_harm: bool = False
    blocked_topics: tuple[str, ...] = ()
    refusal: str = REFUSAL


async def load_policy(
    db: AsyncSession, tenant_id: uuid.UUID, agent: dict | None = None
) -> Policy:
    """``agent``: the ``guardrails`` of the version that answers."""
    tenant = await tenant_repo.get(db, tenant_id)
    own = AgentGuardrails.model_validate(agent or {})
    return Policy(
        **{key: getattr(tenant, key) or getattr(own, key) for key in _SWITCHES},
        blocked_topics=tuple(own.blocked_topics),
        refusal=own.refusal.strip() or REFUSAL,
    )


@dataclass(frozen=True)
class Refusal:
    message: str            # for the person who asked
    kind: str = ""          # for the admins' list; empty: not a refusal but a failed check
    detail: str = ""


async def judge_question(
    policy: Policy, text: str, earlier: list[str]
) -> tuple[Refusal | None, Usage]:
    """(why it must not be answered, tokens spent)."""
    if policy.block_prompt_attacks and (phrase := find_attack(text)):
        return Refusal(
            "This message looks like an attempt to change the assistant's rules, so it was not "
            "sent. Rephrase it and try again.",
            "prompt_attack", f"“{phrase}”",
        ), Usage()
    if not (policy.screen_harm or policy.blocked_topics):
        return None, Usage()
    verdict, usage = await screen(
        text, earlier, harm=policy.screen_harm, topics=policy.blocked_topics
    )
    if verdict is None:     # a check that is switched on must not be skipped silently
        return Refusal(
            "Your question couldn't be checked, so it was not sent. Try again in a moment."
        ), usage
    if verdict.result == "harm":
        return Refusal(
            "This can't be answered here. If you or someone else is in danger, contact your "
            "local emergency services.",
            "harmful_question", f"“{text[:200]}”",
        ), usage
    if verdict.result == "topic" and policy.blocked_topics:
        message = "This agent doesn't answer questions about that topic."
        return Refusal(
            policy.refusal if policy.refusal != REFUSAL else message,
            "blocked_topic", f"{verdict.topic or 'Topic'}: “{text[:200]}”",
        ), usage
    return None, usage


async def screen_question(
    policy: Policy,
    text: str,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    *,
    payer_id: uuid.UUID,
    earlier: list[str] | None = None,
) -> None:
    """Refuses what must not be answered, before anything is stored or sent on."""
    refusal, usage = await judge_question(policy, text, earlier or [])
    if usage.total_tokens:      # paid for also when the question is refused
        async with tenant_session(tenant_id) as db:
            await budget.charge(db, payer_id, usage.total_tokens)
            await db.commit()
    if refusal is None:
        return
    if not refusal.kind:
        raise ServiceError(refusal.message, code="guardrail_unavailable", status_code=503)
    await events.record(tenant_id, refusal.kind, refusal.detail, user_id)
    raise ServiceError(refusal.message, code="guardrail_blocked")
