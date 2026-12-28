"""Render a conversation as a downloadable Markdown document."""

from __future__ import annotations

from app.data.models import Conversation, Message

_ROLE_LABELS = {"user": "You", "assistant": "Assistant"}


def _source_line(c: dict) -> str:
    details = [c["source"], f"p. {c['page']}" if c.get("page") else "", c.get("section") or ""]
    return f"- [{c.get('n', '?')}] " + ", ".join(d for d in details if d)


def to_markdown(conv: Conversation, messages: list[Message]) -> str:
    title = " ".join(conv.title.split())
    parts = [f"# {title}", f"_Started {conv.created_at:%Y-%m-%d %H:%M} UTC_"]
    for msg in messages:
        parts.append(f"## {_ROLE_LABELS.get(msg.role, msg.role.title())}")
        parts.append(msg.content)
        if not msg.complete:
            parts.append("*This answer was interrupted.*")
        if msg.citations:
            parts.append("**Sources**\n\n" + "\n".join(_source_line(c) for c in msg.citations))
    return "\n\n".join(parts) + "\n"
