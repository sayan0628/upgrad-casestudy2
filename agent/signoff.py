"""Human-in-the-loop sign-off (PLAN.md section 5). Records the analyst's decision. It does not act on it.

There is no code path in this project that approves, declines or blocks anything. The sign-off is a log entry.
"""
from __future__ import annotations

from typing import Any

from config import LOG_DIR
from tools import call_log

DECISIONS = ("approve", "decline", "escalate")


def record_signoff(result: dict[str, Any], analyst_decision: str, note: str = "", log_dir=LOG_DIR) -> dict[str, Any]:
    if analyst_decision not in DECISIONS:
        raise ValueError(f"analyst decision must be one of {DECISIONS}")
    entry = {
        "run_id": result["run_id"],
        "alert_id": result["alert_id"],
        "copilot_recommendation": result["final"],
        "analyst_decision": analyst_decision,
        "agreed_with_copilot": analyst_decision == result["final"],
        "note": note[:500],
        "action_taken": "none: logged only",
    }
    call_log.append("signoffs.jsonl", entry, log_dir)
    return entry
