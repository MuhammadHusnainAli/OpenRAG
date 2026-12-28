"""Runs one chat turn: stream the agent, persist the answer, charge the budget.

Shared by conversation chat, custom-agent chat and public chat so all three have
the same behaviour on success, on error and when the client disconnects.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass, field

from app.core.db import tenant_session
from app.core.logging import get_logger
from app.data.repositories import conversations as conv_repo
from app.data.repositories import messages as msg_repo
from app.guardrails import events
from app.services import budget

log = get_logger("chat")
_tasks: set[asyncio.Task] = set()
_RECORDED = {"unsupported": "unsupported_answer", "withheld": "withheld_answer"}


@dataclass
class _Turn:
    tenant_id: uuid.UUID
    payer_id: uuid.UUID
    conversation_id: uuid.UUID | None
    question: str
    prompt_text: str
    text: str = ""
    citations: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    steps: dict[str, dict] = field(default_factory=dict)    # by id; last state wins
    grounding: dict | None = None
    note: str = ""      # what the check found wrong, for the admins
    complete: bool = False
    message_id: uuid.UUID | None = None

    def set_grounding(self, verdict: dict | None) -> None:
        self.grounding, self.note = verdict, (verdict or {}).get("note", "")
        if verdict and verdict["status"] == "withheld":
            # the note may quote what was held back, and this goes to the reader
            self.grounding = {**verdict, "note": ""}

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
        async with tenant_session(self.tenant_id) as db:
            if self.conversation_id is not None and self.text:
                # the conversation may have been deleted while we were streaming
                if await conv_repo.touch(db, self.conversation_id):
                    saved = await msg_repo.add(
                        db,
                        self.conversation_id,
                        "assistant",
                        self.text,
                        citations=self.citations,
                        token_usage=self.usage or None,
                        steps=[self._closed(s) for s in self.steps.values()] or None,
                        complete=self.complete,
                        grounding=self.grounding,
                    )
                    self.message_id = saved.id
            await budget.charge(db, self.payer_id, tokens)
            await db.commit()
        kind = _RECORDED.get(self.grounding["status"]) if self.grounding else None
        if kind:
            note = self.note or f"To the question “{self.question[:200]}”"
            await events.record(self.tenant_id, kind, note, self.payer_id)


def questions(history: list[dict]) -> list[str]:
    return [t["content"] for t in history if t["role"] == "user"]


async def _save_logged(turn: _Turn) -> None:
    try:
        await turn.save()
    except Exception as exc:  # noqa: BLE001
        log.error("chat.save_failed", error=str(exc))


async def run(
    stream: AsyncIterator[dict],
    *,
    tenant_id: uuid.UUID,
    payer_id: uuid.UUID,
    message: str,
    history: list[dict],
    conversation_id: uuid.UUID | None = None,
) -> AsyncGenerator[dict, None]:
    """Yields token/step/answer events then one terminal ``done`` or ``error`` event."""
    turn = _Turn(
        tenant_id=tenant_id,
        payer_id=payer_id,
        conversation_id=conversation_id,
        question=message,
        prompt_text=message + "".join(h["content"] for h in history),
    )
    finished = False
    try:
        try:
            async for ev in stream:
                if ev["type"] == "token":
                    turn.text += ev["data"]
                    yield ev
                elif ev["type"] == "step":
                    turn.steps[ev["id"]] = {k: v for k, v in ev.items() if k != "type"}
                    yield ev
                elif ev["type"] == "usage":
                    turn.usage = ev["usage"]
                elif ev["type"] == "answer":
                    # from here on nothing is lost if the client leaves
                    turn.complete = True
                    turn.citations, turn.usage = ev["citations"], ev["usage"]
                    yield {"type": "answer", "citations": turn.citations}
                elif ev["type"] == "done":
                    turn.citations, turn.usage = ev["citations"], ev.get("usage") or {}
                    turn.set_grounding(ev.get("grounding"))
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
            "grounding": turn.grounding,
            "conversation_id": str(conversation_id) if conversation_id else None,
            "message_id": str(turn.message_id) if turn.message_id else None,
        }
    finally:
        if not finished:
            # Client disconnected: this task is being cancelled, so awaiting here would
            # be interrupted. Hand the partial answer to an independent task.
            task = asyncio.get_running_loop().create_task(_save_logged(turn))
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
