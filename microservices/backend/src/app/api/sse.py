"""Server-Sent Events framing shared by every chat endpoint."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from contextlib import aclosing

from fastapi.responses import StreamingResponse

_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


def _frame(ev: dict) -> str:
    if ev["type"] == "token":
        payload: dict = {"token": ev["data"]}
    elif ev["type"] == "step":
        payload = {"step": {k: v for k, v in ev.items() if k != "type"}}
    elif ev["type"] == "answer":        # text complete, now being checked
        payload = {"citations": ev["citations"]}
    elif ev["type"] == "done":
        payload = {"done": True, "citations": ev["citations"], "grounding": ev["grounding"]}
        payload |= {k: ev[k] for k in ("conversation_id", "message_id") if ev.get(k)}
    else:
        payload = {"error": ev["data"]}
    return f"data: {json.dumps(payload)}\n\n"


def sse_response(events: AsyncGenerator[dict, None]) -> StreamingResponse:
    async def body():
        async with aclosing(events):  # run cleanup now on disconnect, not at GC time
            async for ev in events:
                yield _frame(ev)

    return StreamingResponse(body(), media_type="text/event-stream", headers=_HEADERS)
