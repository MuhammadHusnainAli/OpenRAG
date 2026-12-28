"""Which checks a company has switched on."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.data.repositories import tenants as tenant_repo
from app.guardrails import events
from app.guardrails.injection import find_attack
from app.services.errors import ServiceError


@dataclass(frozen=True)
class Policy:
    block_prompt_attacks: bool = True
    mask_personal_data: bool = False
    check_answers: bool = True


async def load_policy(db: AsyncSession, tenant_id: uuid.UUID) -> Policy:
    tenant = await tenant_repo.get(db, tenant_id)
    return Policy(
        block_prompt_attacks=tenant.block_prompt_attacks,
        mask_personal_data=tenant.mask_personal_data,
        check_answers=tenant.check_answers,
    )


async def screen_question(
    policy: Policy, text: str, tenant_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> None:
    """Refuses a question that tries to override the assistant's rules."""
    if not policy.block_prompt_attacks or (phrase := find_attack(text)) is None:
        return
    await events.record(tenant_id, "prompt_attack", f"“{phrase}”", user_id)
    raise ServiceError(
        "This message looks like an attempt to change the assistant's rules, so it was not "
        "sent. Rephrase it and try again.",
        code="guardrail_blocked",
    )
