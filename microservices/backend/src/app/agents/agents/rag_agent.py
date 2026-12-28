"""The agentic RAG loop, run by agent-harness-adk.

One loop serves conversations and custom agents; they differ only in the scope the
tools are bound to, the role prompt and the model. An agent is built per request so
that binding can't leak between callers, and its harness (audit trail, sessions,
journal) is dropped with it: OpenRAG keeps its own history in Postgres.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

from agent_harness import Agent, Harness, Message, Tracer, Usage

from app.agents.prompts import build_system_prompt
from app.agents.providers import chat_model
from app.agents.sources import SourceRegistry, strip_markers
from app.agents.tools import make_document_tools
from app.config import get_llm_config, get_settings
from app.data.catalog import Catalog
from app.guardrails.grounding import check_answer, check_before_showing
from app.guardrails.policy import Policy
from app.rag.search import Scope

_settings = get_settings()
# after the last tool call the model still needs turns to write the answer
_ANSWER_STEPS = 3


class AgentError(Exception):
    """The run ended without an answer. The message is for the log, not the user."""


def _history(turns: list[dict]) -> list[Message]:
    return [
        Message.assistant(strip_markers(t["content"]))
        if t["role"] == "assistant"
        else Message.user(t["content"])
        for t in turns
    ]


def _usage(usage: Usage) -> dict[str, int]:
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
    }


async def stream_agent(
    *,
    scope: Scope,
    catalog: Catalog,
    policy: Policy,
    history: list[dict],
    user_message: str,
    instructions: str | None = None,
    model: str | None = None,
) -> AsyncGenerator[dict, None]:
    """Yields ``token`` and ``step`` events, ``answer`` once the text is complete, then a
    terminal ``done`` with the verdict on it. With ``policy.grounded_only`` the text is
    held back until it has been checked, and replaced if its sources don't back it."""
    provider, model_id = chat_model(model)
    cfg = get_llm_config().llm
    sources = SourceRegistry()
    events: asyncio.Queue = asyncio.Queue()     # tools report progress while they run
    limit = _settings.max_tool_iterations
    agent = Agent(
        "openrag",
        build_system_prompt(instructions),
        description="A research assistant for a private document collection.",
        provider=provider,
        model=model_id,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens or 2048,
        tools=make_document_tools(
            scope=scope,
            catalog=catalog,
            sources=sources,
            policy=policy,
            emit=events.put_nowait,
            max_calls=limit,
        ),
        memory=False,
        persist_session=False,
        max_steps=limit + _ANSWER_STEPS,
        harness=Harness(tracer=Tracer(enabled=False)),
    )

    async def run() -> None:
        try:
            async for event in agent.stream(user_message, messages=_history(history)):
                events.put_nowait(event)
        finally:
            events.put_nowait(None)

    answer, spoke_at, result = "", 0, None
    task = asyncio.create_task(run())
    try:
        while (event := await events.get()) is not None:
            if isinstance(event, dict):         # from a tool
                yield event
            elif event.type == "text" and event.text:
                text = event.text
                if answer and event.step != spoke_at:
                    text = "\n\n" + text  # the model spoke before a tool call: keep them apart
                spoke_at = event.step
                answer += text
                if not policy.grounded_only:
                    yield {"type": "token", "data": text}
            elif event.type == "run_end":
                result = event.data["result"]
        await task
    finally:
        task.cancel()   # the client left: stop paying for an answer nobody reads

    if result is None or result.error:
        raise AgentError(result.error if result else "the run produced no result")

    usage = result.usage
    citations = sources.cited_in(answer)
    grounding = None
    if policy.grounded_only:
        yield {"type": "usage", "usage": _usage(usage)}     # owed even if the client leaves now
        step = {"type": "step", "id": "check", "tool": "check_answer", "label": "The answer"}
        yield {**step, "status": "running"}
        grounding, extra = await check_before_showing(answer, citations, sources.all)
        usage = usage + extra
        withheld = grounding["status"] == "withheld"
        yield {**step, "status": "done", "detail": "Not backed" if withheld else "Backed"}
        if withheld:
            answer, citations = policy.refusal, []
        yield {"type": "token", "data": answer}
    yield {"type": "answer", "citations": citations, "usage": _usage(usage)}
    if policy.check_answers and not policy.grounded_only:
        grounding, extra = await check_answer(answer, citations, sources.count)
        usage = usage + extra
    yield {
        "type": "done",
        "citations": citations,
        "grounding": grounding,
        "usage": _usage(usage),
    }
