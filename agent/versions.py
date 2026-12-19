"""Agent versions. Each version changes behaviour, not just wording (PLAN.md section 9).

v1: no device-profile tool, fixed (conservative) confidence threshold, no conflict rule.
v2: adds the device-profile tool, a calibrated threshold, and the conflict rule (R3).
"""
from __future__ import annotations

from dataclasses import dataclass

from tools.live_tools import ALL_TOOLS, LIVE_TOOLS

# Set by eval/run_eval.py --sweep (see README "Calibration"). Do not edit by hand without re-running the eval.
V2_CALIBRATED_THRESHOLD = 0.80


@dataclass(frozen=True)
class AgentVersion:
    name: str
    description: str
    tools: tuple[str, ...]
    live_tools: tuple[str, ...]          # tools whose failure or absence escalates (R2)
    confidence_threshold: float          # R1
    conflict_rule: bool                  # R3


VERSIONS: dict[str, AgentVersion] = {
    "v1": AgentVersion(
        name="v1",
        description="No device-profile tool; fixed threshold 0.90; no conflict rule.",
        tools=tuple(t for t in ALL_TOOLS if t != "get_device_profile"),
        live_tools=tuple(t for t in LIVE_TOOLS if t != "get_device_profile"),
        confidence_threshold=0.90,
        conflict_rule=False,
    ),
    "v2": AgentVersion(
        name="v2",
        description="Adds device-profile tool; calibrated threshold; conflict rule R3.",
        tools=ALL_TOOLS,
        live_tools=LIVE_TOOLS,
        confidence_threshold=V2_CALIBRATED_THRESHOLD,
        conflict_rule=True,
    ),
}
