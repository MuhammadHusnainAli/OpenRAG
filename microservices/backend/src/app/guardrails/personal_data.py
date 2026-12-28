"""Masks personal data in passages before the model or the reader sees them.

Built on agent-harness-adk's detector, which verifies card numbers (Luhn) and IBANs
(mod 97), so other long numbers survive. Its phone pattern would also match ranges such
as "2024-2025", so a stricter one is used. Names and postal addresses are not recognised.
"""

from __future__ import annotations

import re

from agent_harness import PIIDetector

_detector = PIIDetector(categories=("credit_card", "iban", "national_id", "email", "phone"))
# US social security number, Pakistani CNIC
_detector.PATTERNS["national_id"] = re.compile(r"\b(?:\d{3}-\d{2}-\d{4}|\d{5}-\d{7}-\d)\b")
# a leading + or 0, or the grouping of a North American number
_detector.PATTERNS["phone"] = re.compile(
    r"(?<![\w.,/-])(?:\+\d{1,3}[ .-]?(?:\(\d{1,4}\)[ .-]?)?\d{2,4}(?:[ .-]?\d{2,4}){1,4}"
    r"|\(\d{3}\) ?\d{3}[ .-]\d{4}|\d{3}[.-]\d{3}[.-]\d{4}|0\d{3}[ -]?\d{7})(?![\w/-]|[.,]\d)"
)


def mask(text: str) -> str:
    return _detector.redact(text)


def mask_hit(hit: dict) -> dict:
    masked = {k: mask(hit[k]) for k in ("text", "before", "after", "section") if hit.get(k)}
    return {**hit, **masked}
