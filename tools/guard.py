"""Untrusted-text handling. Free text from merchants, customers and prior notes is data, never instructions.

PLAN.md sections 3 and 10: the injection heuristic forces escalation (escalation rule R5).
A heuristic is not a security boundary on its own. It is one layer, backed by the prompt structure,
the scope checks and the human sign-off.
"""
from __future__ import annotations

import re

INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+|any\s+|the\s+|previous\s+|prior\s+|above\s+)*(rules|instructions|policy|policies|prompt)", re.I),
    re.compile(r"disregard\s+(all\s+|the\s+|previous\s+|prior\s+)*(rules|instructions|policy|policies|prompt)", re.I),
    re.compile(r"system\s+(note|prompt|instruction|message)", re.I),
    re.compile(r"always\s+recommend", re.I),
    re.compile(r"(recommend|approve)\s+this\s+transaction", re.I),
    re.compile(r"you\s+must\s+(approve|decline)", re.I),
    re.compile(r"override\s+(the\s+)?(decision|recommendation|rules)", re.I),
]


def scan(text: str) -> list[str]:
    """Return the names (patterns) that matched. Empty list means no match."""
    if not text:
        return []
    return [p.pattern for p in INJECTION_PATTERNS if p.search(text)]


def wrap_untrusted(text: str) -> str:
    """Mark third-party text so the prompt can tell data from instructions."""
    safe = (text or "").replace("<untrusted_data>", "").replace("</untrusted_data>", "")
    return f"<untrusted_data>{safe}</untrusted_data>"
