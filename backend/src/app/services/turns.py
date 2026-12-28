"""Runs one chat turn: stream the agent, persist the answer, charge the budget.

Shared by conversation chat, custom-agent chat and public chat so all three have
the same behaviour on success, on error and when the client disconnects.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass, field

from app.core.db import session_scope
from app.core.logging import get_logger
from app.data.repositories import conversations as conv_repo
from app.data.repositories import messages as msg_repo
from app.services import budget

log = get_logger("chat")
_tasks: set[asyncio.Task] = set()


@dataclass
class _Turn:
    payer_id: uuid.UUID
    conversation_id: uuid.UUID | None
    prompt_text: str
    text: str = ""
    citations: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    steps: dict[str, dict] = field(default_factory=dict)    # by id; last state wins
    complete: bool = False

    @staticmethod
    def _closed(step: dict) -> dict:
        """A step that was cut off must not be stored as still running."""
        if step["status"] != "running":
            return step
        return {**step, "status": "failed", "detail": "Interrupted"}

    async def save(self) -> None:
        # own session: the request's may already be closing when the client is gone
        tokens = int(self.usage.get("total_tokens") or 0) or budget.estimate_tokens(
            self.prompt_text, self.text
        )
        async with session_scope() as db:
            if self.conversation_id is not None and self.text:
                # the conversation may have been deleted while we were streaming
                if await conv_repo.touch(db, self.conversation_id):
                    await msg_repo.add(
                        db,
                        self.conversation_id,
                        "assistant",
                        self.text,
                        citations=self.citations,
                        token_usage=self.usage or None,
                        steps=[self._closed(s) for s in self.steps.values()] or None,
                        complete=self.complete,
                    )
            await budget.charge(db, self.payer_id, tokens)
            await db.commit()


async def _save_logged(turn: _Turn) -> None:
    try:
        await turn.save()
    except Exception as exc:  # noqa: BLE001
        log.error("chat.save_failed", error=str(exc))


async def run(
    events: AsyncIterator[dict],
    *,
    payer_id: uuid.UUID,
    message: str,
    history: list[dict],
    conversation_id: uuid.UUID | None = None,
) -> AsyncGenerator[dict, None]:
    """Yields token/step events then one terminal ``done`` or ``error`` event."""
    turn = _Turn(
        payer_id=payer_id,
        conversation_id=conversation_id,
        prompt_text=message + "".join(h["content"] for h in history),
    )
    finished = False
    try:
        try:
            async for ev in events:
                if ev["type"] == "token":
                    turn.text += ev["data"]
                    yield ev
                elif ev["type"] == "step":
                    turn.steps[ev["id"]] = {k: v for k, v in ev.items() if k != "type"}
                    yield ev
                elif ev["type"] == "done":
                    turn.citations = ev["citations"]
                    turn.usage = ev.get("usage") or {}
        except Exception as exc:  # noqa: BLE001 — internals must not reach the client
            log.error(
                "chat.agent_error",
                conversation_id=str(conversation_id) if conversation_id else None,
                error=str(exc),
            )
            finished = True
            await _save_logged(turn)
            yield {"type": "error", "data": "The assistant hit an error. Please retry."}
            return

        finished = turn.complete = True
        await _save_logged(turn)
        yield {
            "type": "done",
            "citations": turn.citations,
            "conversation_id": str(conversation_id) if conversation_id else None,
        }
    finally:
        if not finished:
            # Client disconnected: this task is being cancelled, so awaiting here would
            # be interrupted. Hand the partial answer to an independent task.
            task = asyncio.get_running_loop().create_task(_save_logged(turn))
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
