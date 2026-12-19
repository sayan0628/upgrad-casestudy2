"""Rules-based fallback triage (PLAN.md section 9). No LLM, no tools. Uses only the alert record.

Used when the model is unavailable on both models in the chain. It is always labelled FALLBACK.
It is deliberately conservative: it approves only the clearly low-risk case, and never approves when a rule fired.
"""
from __future__ import annotations

from tools.guard import scan


def fallback_triage(alert: dict) -> tuple[str, str]:
    if scan(alert.get("memo", "")):
        return "escalate", "FALLBACK_R5_INJECTION"
    if alert["risk_tier"] == "high" and len(alert["rule_hits"]) >= 2:
        return "decline", "FALLBACK_HIGH_RISK_MULTI_RULE"
    if alert["risk_tier"] == "low" and not alert["rule_hits"] and alert["amount"] < 150:
        return "approve", "FALLBACK_LOW_RISK_NO_RULES"
    return "escalate", "FALLBACK_DEFAULT_ESCALATE"
