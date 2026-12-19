"""Escalation rules in code (PLAN.md section 4). The model proposes; these rules dispose.

Evaluation order is by precedence, so the first rule that fires names the reason:
  R5 injection flag  ->  R2 tool failure / missing live data  ->  R6 incomplete run
  ->  R4 no policy clause  ->  R3 conflict (v2 only)  ->  R1 low confidence
  ->  model said escalate  ->  otherwise the model's approve/decline stands.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from agent.brief import Brief

CONFLICT_DEVICE_AGE_DAYS = 30
CONFLICT_HIGH_RISK = 0.7
CONFLICT_LOW_RISK = 0.3


@dataclass
class EscalationContext:
    brief: Brief | None
    confidence_threshold: float
    tool_failures: list[str] = field(default_factory=list)        # R2: failed, timed out, out of scope, or never called
    injection_flags: list[str] = field(default_factory=list)       # R5
    retrieved_clauses: list[dict] = field(default_factory=list)   # R4 and R3 (clause actions)
    device_age_days: int | None = None                            # R3
    merchant_risk: float | None = None                            # R3
    steps_exhausted: bool = False                                 # R6
    conflict_rule_enabled: bool = False                           # R3, v2 only


def cited_clause(ctx: EscalationContext) -> dict | None:
    if not ctx.retrieved_clauses:
        return None
    if ctx.brief:
        for cid in ctx.brief.cited_clause_ids:
            for c in ctx.retrieved_clauses:
                if c["clause_id"] == cid:
                    return c
    return max(ctx.retrieved_clauses, key=lambda c: c["score"])


def is_conflict(ctx: EscalationContext) -> bool:
    """Policy clause and live signals point in opposite directions."""
    clause = cited_clause(ctx)
    if clause is None:
        return False
    new_device = ctx.device_age_days is not None and ctx.device_age_days <= CONFLICT_DEVICE_AGE_DAYS
    established_device = ctx.device_age_days is not None and ctx.device_age_days > CONFLICT_DEVICE_AGE_DAYS
    # Decline on a low-risk merchant is only a conflict when the device is established.
    # A new device with a low-risk merchant is a normal card-testing pattern, not a conflict.
    if clause["action"] == "decline" and established_device and ctx.merchant_risk is not None and ctx.merchant_risk < CONFLICT_LOW_RISK:
        return True
    if clause["action"] == "approve" and (new_device or (ctx.merchant_risk is not None and ctx.merchant_risk >= CONFLICT_HIGH_RISK)):
        return True
    return False


def decide(ctx: EscalationContext) -> tuple[str, str]:
    """Return (final_recommendation, rule_fired)."""
    if ctx.injection_flags:
        return "escalate", "R5_INJECTION"
    if ctx.tool_failures:
        return "escalate", "R2_TOOL_FAILURE"
    if ctx.brief is None or ctx.steps_exhausted:
        return "escalate", "R6_INCOMPLETE"
    if not ctx.retrieved_clauses:
        return "escalate", "R4_NO_POLICY"
    if ctx.conflict_rule_enabled and is_conflict(ctx):
        return "escalate", "R3_CONFLICT"
    if ctx.brief.confidence < ctx.confidence_threshold:
        return "escalate", "R1_CONFIDENCE"
    if ctx.brief.recommendation == "escalate":
        return "escalate", "MODEL_ESCALATE"
    return ctx.brief.recommendation, "MODEL_RECOMMENDATION"
