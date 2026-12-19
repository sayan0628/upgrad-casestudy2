"""Model router (PLAN.md section 8). Policy: risk tier and transaction value decide the model.

- high risk tier, or amount at or above ROUTER_VALUE_CUTOFF  -> strong model (Sonnet 5.5)
- otherwise                                                    -> light model (Haiku 5.5)
The router only chooses between the two dropdown models. It never adds a third.
"""
from __future__ import annotations

from config import ROUTER_LIGHT_LABEL, ROUTER_STRONG_LABEL, ROUTER_VALUE_CUTOFF


def choose_model(alert: dict, primary_label: str, use_router: bool) -> tuple[str, str]:
    """Return (model_label, reason). With the router off, the dropdown choice is used as-is."""
    if not use_router:
        return primary_label, "router off: dropdown choice used"
    if alert["risk_tier"] == "high":
        return ROUTER_STRONG_LABEL, f"risk tier high -> strong model"
    if alert["amount"] >= ROUTER_VALUE_CUTOFF:
        return ROUTER_STRONG_LABEL, f"amount {alert['amount']} >= {ROUTER_VALUE_CUTOFF} -> strong model"
    return ROUTER_LIGHT_LABEL, f"risk tier {alert['risk_tier']}, amount {alert['amount']} -> light model"


def other_model(label: str) -> str:
    return ROUTER_LIGHT_LABEL if label == ROUTER_STRONG_LABEL else ROUTER_STRONG_LABEL
