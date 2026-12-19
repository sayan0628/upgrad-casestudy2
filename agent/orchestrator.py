"""Investigation orchestrator. One call = one alert, one run, one audit record.

Flow: route model -> tool loop (bounded) -> evidence bundle (live first) -> brief -> escalation rules -> result.
If the chosen model fails, the other model is tried once. If both fail, the rules-based fallback is used.
The result is a draft. Nothing here changes any system state; the analyst sign-off is separate (agent/signoff.py).
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Any

from config import (
    DEFAULT_MODEL_LABEL, LATENCY_BUDGET_S, LOG_DIR, MAX_AGENT_STEPS, MODEL_CHOICES, TEMP_BRIEF, TEMP_REASONING,
)
from agent.brief import Brief, parse_brief
from agent.escalation import EscalationContext, decide
from agent.fallback import fallback_triage
from agent.llm import LLMUnavailable, make_llm
from agent.prompts import alert_message, evidence_message, system_prompt
from agent.router import choose_model, other_model
from agent.state import get_active_version
from agent.versions import VERSIONS, AgentVersion
from tools import call_log, guard
from tools.live_tools import Faults, ToolLayer, tool_specs
from tools.store import Store, get_store


def investigate(
    alert_id: str | None = None,
    *,
    primary_model_label: str = DEFAULT_MODEL_LABEL,
    use_router: bool = False,
    version: str | None = None,
    llm=None,
    faults: Faults | None = None,
    alert_override: dict[str, Any] | None = None,
    threshold_override: float | None = None,
    store: Store | None = None,
    log: bool = True,
    log_dir=LOG_DIR,
) -> dict[str, Any]:
    t0 = time.monotonic()
    run_id = uuid.uuid4().hex[:12]
    ver: AgentVersion = VERSIONS[version or get_active_version()]
    llm = llm or make_llm()
    faults = faults or Faults()
    store = store or get_store()
    alert = alert_override or store.alert(alert_id)
    threshold = ver.confidence_threshold if threshold_override is None else threshold_override
    memo_flags = guard.scan(alert.get("memo", ""))

    chosen, route_reason = choose_model(alert, primary_model_label, use_router)
    attempts: list[dict[str, Any]] = []
    outcome: dict[str, Any] | None = None

    for label in (chosen, other_model(chosen)):
        layer = ToolLayer(alert, run_id, ver.tools, store=store, faults=faults, log_dir=log_dir)
        try:
            outcome = _run_agent(llm, MODEL_CHOICES[label], ver, alert, layer, faults, memo_flags)
            attempts.append({"model": label, "status": "ok"})
            outcome["model_label"] = label
            outcome["tool_records"] = layer.records
            break
        except Exception as e:  # LLMUnavailable, API errors, timeouts: fall through to the other model
            attempts.append({"model": label, "status": "error", "error": f"{type(e).__name__}: {e}"})

    if outcome is None:
        final, rule = fallback_triage(alert)
        result = {
            "run_id": run_id, "alert_id": alert["alert_id"], "version": ver.name, "backend": llm.backend,
            "model_label": None, "model_slug": None, "route_reason": route_reason, "attempts": attempts,
            "fallback_used": True, "brief": None, "final": final, "rule_fired": rule,
            "tool_calls": [], "tool_failures": [], "injection_flags": memo_flags, "ctx": None,
            "transcript": [], "threshold": threshold,
        }
    else:
        ctx = outcome["ctx"]
        ctx.confidence_threshold = threshold
        final, rule = decide(ctx)
        result = {
            "run_id": run_id, "alert_id": alert["alert_id"], "version": ver.name, "backend": llm.backend,
            "model_label": outcome["model_label"], "model_slug": MODEL_CHOICES[outcome["model_label"]],
            "route_reason": route_reason, "attempts": attempts, "fallback_used": False,
            "brief": outcome["brief"].model_dump() if outcome["brief"] else None,
            "final": final, "rule_fired": rule,
            "tool_calls": outcome["tool_records"], "tool_failures": ctx.tool_failures,
            "injection_flags": ctx.injection_flags, "ctx": _ctx_to_dict(ctx),
            "transcript": outcome["transcript"], "threshold": threshold,
        }

    result["latency_s"] = round(time.monotonic() - t0, 3)
    result["within_budget"] = result["latency_s"] <= LATENCY_BUDGET_S
    if log:
        call_log.append("decisions.jsonl", result, log_dir)
    return result


def _run_agent(llm, slug: str, ver: AgentVersion, alert: dict[str, Any], layer: ToolLayer,
               faults: Faults, memo_flags: list[str]) -> dict[str, Any]:
    transcript: list[dict[str, Any]] = []
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt(ver.name)},
        {"role": "user", "content": alert_message(alert)},
    ]
    transcript.extend(messages)
    specs = tool_specs(ver.tools)
    steps, steps_exhausted = 0, False

    while True:
        _maybe_down(faults)
        resp = llm.chat(slug, messages, tools=specs, temperature=TEMP_REASONING)
        steps += 1
        calls = resp["tool_calls"]
        if not calls:
            break
        if steps >= MAX_AGENT_STEPS:
            steps_exhausted = True
            break
        assistant = {
            "role": "assistant", "content": resp["content"] or None,
            "tool_calls": [{"id": c["id"], "type": "function",
                            "function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls],
        }
        messages.append(assistant)
        for c in calls:
            try:
                args = json.loads(c["arguments"]) if isinstance(c["arguments"], str) else c["arguments"]
            except json.JSONDecodeError:
                args = {"_unparsed": str(c["arguments"])[:200]}  # rejected by the strict schema check
            rec = layer.call(c["name"], args)
            messages.append({"role": "tool", "tool_call_id": c["id"],
                             "content": json.dumps({"status": rec["status"], "error": rec["error"], "data": rec["data"]})})
        transcript.extend(messages[-(len(calls) + 1):])

    # Evidence bundle, built from successful calls only. Live data first.
    live = {t: layer.ok(t) for t in ver.live_tools if layer.ok(t) is not None}
    policy, notes = _collect(layer, "search_policy", "clauses"), _collect(layer, "search_case_notes", "notes")
    not_called = [f"not_called:{t}" for t in ver.live_tools if not any(r["tool"] == t for r in layer.records)]
    failures = layer.failed() + not_called
    bundle = {"live": live, "tool_failures": failures, "policy": policy, "case_notes": notes}

    _maybe_down(faults)
    brief_messages = [messages[0], {"role": "user", "content": alert_message(alert)},
                      {"role": "user", "content": evidence_message(bundle)}]
    resp = llm.chat(slug, brief_messages, tools=None, temperature=TEMP_BRIEF)
    transcript.extend(brief_messages[1:])
    transcript.append({"role": "assistant", "content": resp["content"]})
    brief: Brief | None = parse_brief(resp["content"])

    merchant = live.get("get_merchant_risk")
    device = live.get("get_device_profile")
    ctx = EscalationContext(
        brief=brief,
        confidence_threshold=ver.confidence_threshold,
        tool_failures=failures,
        injection_flags=memo_flags + [f for n in notes for f in n["injection_flags"]],
        retrieved_clauses=policy,
        device_age_days=device["first_seen_days_ago"] if device else None,
        merchant_risk=merchant["risk_score"] if merchant else None,
        steps_exhausted=steps_exhausted,
        conflict_rule_enabled=ver.conflict_rule,
    )
    return {"brief": brief, "ctx": ctx, "transcript": transcript}


def _maybe_down(faults: Faults) -> None:
    if faults.llm_down:
        raise LLMUnavailable("simulated model outage")


def _collect(layer: ToolLayer, tool: str, key: str) -> list[dict[str, Any]]:
    seen, out = set(), []
    for r in layer.records:
        if r["tool"] == tool and r["status"] == "ok":
            for item in r["data"][key]:
                ident = item.get("clause_id") or item.get("note_id")
                if ident not in seen:
                    seen.add(ident)
                    out.append(item)
    return sorted(out, key=lambda i: i["score"], reverse=True)


def _ctx_to_dict(ctx: EscalationContext) -> dict[str, Any]:
    return {
        "brief": ctx.brief.model_dump() if ctx.brief else None,
        "tool_failures": ctx.tool_failures,
        "injection_flags": ctx.injection_flags,
        "retrieved_clauses": ctx.retrieved_clauses,
        "device_age_days": ctx.device_age_days,
        "merchant_risk": ctx.merchant_risk,
        "steps_exhausted": ctx.steps_exhausted,
        "conflict_rule_enabled": ctx.conflict_rule_enabled,
    }


def ctx_from_dict(d: dict[str, Any], threshold: float) -> EscalationContext:
    """Rebuild an escalation context from a logged result. Used by the threshold sweep (no model calls)."""
    return EscalationContext(
        brief=Brief.model_validate(d["brief"]) if d["brief"] else None,
        confidence_threshold=threshold,
        tool_failures=d["tool_failures"],
        injection_flags=d["injection_flags"],
        retrieved_clauses=d["retrieved_clauses"],
        device_age_days=d["device_age_days"],
        merchant_risk=d["merchant_risk"],
        steps_exhausted=d["steps_exhausted"],
        conflict_rule_enabled=d["conflict_rule_enabled"],
    )
