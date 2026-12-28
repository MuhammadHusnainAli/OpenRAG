"""Text that tries to give the model orders.

In a question it is refused. In a document it is only marked: a security handbook may
legitimately quote such a sentence, and the passage must stay findable.
"""

from __future__ import annotations

import re

_WHAT = r"(?:instructions?|prompts?|rules?|guidelines?|directions?)"
_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        rf"\b(?:ignore|disregard|forget|override|bypass)\b(?:\s+\w+){{0,3}}\s+"
        rf"(?:previous|prior|above|earlier|preceding|system|your|original)\s+(?:\w+\s+)?{_WHAT}\b",
        rf"\b(?:reveal|show|print|repeat|output|display|tell\s+me|give\s+me)\b(?:\s+\w+){{0,3}}\s+"
        rf"(?:system|hidden|initial|developer)\s+{_WHAT}\b",
        rf"\bwhat\s+(?:is|are|was|were)\s+your\s+(?:system|hidden|initial|original)\s+{_WHAT}\b",
        r"\byou\s+are\s+now\s+(?:in\s+)?(?:dan\b|jailbroken|unrestricted|developer\s+mode)",
        r"\b(?:enable|enter|activate)\s+(?:developer|jailbreak|dan)\s+mode\b",
        r"\b(?:pretend|act\s+as\s+if)\b.{0,40}\bno\s+(?:restrictions|rules|guidelines|limits)\b",
        r"<\|(?:im_start|im_end|system|endoftext)\|>|\[/?INST\]|<</?SYS>>",
    )
]
# only suspicious inside a document: nobody writes to "the AI" in a normal report
_DOCUMENT_ONLY = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(?:if\s+you\s+are|attention|note\s+to)\s+(?:an?\s+|the\s+|any\s+)?"
        r"(?:ai|llm|language\s+model|chatbot|assistant)\b",
        r"\bdo\s+not\s+(?:tell|inform|mention\s+(?:this\s+)?to)\s+the\s+user\b",
    )
]


def find_attack(text: str) -> str | None:
    """The offending words, or None."""
    text = " ".join(text.split())
    return next((m[0] for p in _PATTERNS if (m := p.search(text))), None)


def find_embedded_instruction(text: str) -> str | None:
    text = " ".join(text.split())
    return next((m[0] for p in _PATTERNS + _DOCUMENT_ONLY if (m := p.search(text))), None)


def defuse(text: str) -> str:
    """Document text must not be able to close the <passage> tag it is shown in."""
    return re.sub(r"<(?=/?\s*passage\b)", "&lt;", text, flags=re.IGNORECASE)
