"""One short, separate model call that decides something and returns it as data.

Used to check answers, to screen questions and to score evaluations. It runs without
tools or memory, on ``GUARDRAIL_MODEL`` (or the chat model).
"""

from __future__ import annotations

import asyncio

from agent_harness import Agent, Harness, Tracer, Usage
from pydantic import BaseModel

from app.agents.providers import chat_model
from app.config import get_settings
from app.core.logging import get_logger

log = get_logger("judge")
_settings = get_settings()
_TIMEOUT_S = 25


async def ask[T: BaseModel](
    name: str, instructions: str, text: str, verdict: type[T]
) -> tuple[T | None, Usage]:
    """(verdict, tokens spent). None when the model failed or gave no valid verdict, never
    an exception: what that means is up to the caller."""
    try:
        provider, model = chat_model(_settings.guardrail_model or None)
        judge = Agent(
            name,
            instructions,
            description="Decides one thing about a text.",
            provider=provider,
            model=model,
            temperature=0,
            max_tokens=400,
            output_type=verdict,
            contract_retries=1,
            memory=False,
            persist_session=False,
            max_steps=2,
            harness=Harness(tracer=Tracer(enabled=False)),
        )
        async with asyncio.timeout(_TIMEOUT_S):
            run = await judge.run(text, messages=[])
    except Exception as exc:  # noqa: BLE001
        log.warning("judge.failed", judge=name, error=f"{type(exc).__name__}: {exc}"[:300])
        return None, Usage()
    if run.error or run.data is None:
        log.warning("judge.no_verdict", judge=name, error=str(run.error)[:300])
        return None, run.usage
    return run.data, run.usage
