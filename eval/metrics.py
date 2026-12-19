"""KPI computation against ground-truth labels (PLAN.md section 11). Pure functions, unit-tested."""
from __future__ import annotations

from typing import Any

# Relative cost weights for threshold calibration. ASSUMPTION, not a fact about any real processor:
# a missed fraud (FN) is weighted 5x a false alarm (FP); an escalation costs one analyst look.
COST_FN = 5.0
COST_FP = 1.0
COST_ESCALATION = 0.5


def score(finals: dict[str, str], labels: dict[str, str]) -> dict[str, Any]:
    ids = [a for a in labels if a in finals]
    n = len(ids)
    if n == 0:
        raise ValueError("no overlapping alerts to score")

    correct = sum(finals[a] == labels[a] for a in ids)
    fraud = [a for a in ids if labels[a] == "decline"]
    clear = [a for a in ids if labels[a] == "approve"]
    fn = [a for a in fraud if finals[a] == "approve"]          # fraud cleared
    fp = [a for a in clear if finals[a] == "decline"]          # genuine customer declined
    escalated = [a for a in ids if finals[a] == "escalate"]
    esc_correct = [a for a in escalated if labels[a] == "escalate"]

    fn_rate = len(fn) / len(fraud) if fraud else None
    fp_rate = len(fp) / len(clear) if clear else None
    esc_precision = len(esc_correct) / len(escalated) if escalated else None
    cost = COST_FN * len(fn) + COST_FP * len(fp) + COST_ESCALATION * len(escalated)

    return {
        "n": n,
        "triage_accuracy": round(correct / n, 3),
        "fn_count": len(fn), "fn_rate": _r(fn_rate), "fn_alerts": fn,
        "fp_count": len(fp), "fp_rate": _r(fp_rate), "fp_alerts": fp,
        "escalation_rate": round(len(escalated) / n, 3),
        "escalation_precision": _r(esc_precision),
        "weighted_cost": round(cost, 2),
    }


def summarise_latency(latencies: list[float]) -> dict[str, float]:
    if not latencies:
        return {"mean_s": 0.0, "max_s": 0.0}
    return {"mean_s": round(sum(latencies) / len(latencies), 3), "max_s": round(max(latencies), 3)}


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 3)
