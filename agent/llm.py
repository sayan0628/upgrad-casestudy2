"""Model clients. Both expose chat(model, messages, tools, temperature) -> {"content", "tool_calls"}.

OpenRouterLLM: real models via OpenRouter (OpenAI-compatible API). Used when OPENROUTER_API_KEY is set.
StubLLM:       deterministic offline stand-in that follows the policy clauses. Used when no key is set, and in tests.
               It is NOT a language model. Eval and demo output says which backend produced the numbers.
"""
from __future__ import annotations

import json
from typing import Any

from config import LLM_TIMEOUT_S, OPENROUTER_APP_NAME, OPENROUTER_BASE_URL, openrouter_key


class LLMUnavailable(Exception):
    """The model could not be reached or was simulated down."""


class OpenRouterLLM:
    backend = "openrouter"

    def __init__(self, api_key: str):
        from openai import OpenAI

        self._client = OpenAI(
            api_key=api_key,
            base_url=OPENROUTER_BASE_URL,
            timeout=LLM_TIMEOUT_S,
            max_retries=1,
            default_headers={"X-Title": OPENROUTER_APP_NAME},
        )

    def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
             temperature: float = 0.0) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"model": model, "messages": messages, "temperature": temperature}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        resp = self._client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        calls = [{"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments}
                 for tc in (msg.tool_calls or [])]
        return {"content": msg.content or "", "tool_calls": calls}


class StubLLM:
    """Deterministic stand-in. Tool phase: asks for every allowed tool once. Brief phase: follows the top policy clause."""
    backend = "offline-stub"

    def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
             temperature: float = 0.0) -> dict[str, Any]:
        if tools is not None:
            if any(m["role"] == "tool" for m in messages):
                return {"content": "", "tool_calls": []}
            return {"content": "", "tool_calls": _stub_tool_calls(_payload(messages, "ALERT:"), {t["function"]["name"] for t in tools})}
        return {"content": json.dumps(_stub_brief(_payload(messages, "EVIDENCE:"))), "tool_calls": []}


def _payload(messages: list[dict[str, Any]], prefix: str) -> dict[str, Any]:
    for m in messages:
        if isinstance(m.get("content"), str) and m["content"].startswith(prefix):
            obj, _ = json.JSONDecoder().raw_decode(m["content"][len(prefix):].lstrip())
            return obj
    raise ValueError(f"no message starting with {prefix}")


def _stub_tool_calls(alert: dict[str, Any], names: set[str]) -> list[dict[str, Any]]:
    from tools.store import get_store

    category = get_store().merchant(alert["merchant_id"])["category"].replace("_", " ")
    hits = " ".join(h.lower().replace("_", " ") for h in alert["rule_hits"])
    band = "high value" if alert["amount"] >= 150 else "low value"
    wanted: list[tuple[str, dict[str, Any]]] = []
    if "get_transaction_history" in names:
        wanted.append(("get_transaction_history", {"customer_id": alert["customer_id"], "window_days": 90}))
    if "get_device_profile" in names:
        wanted.append(("get_device_profile", {"device_id": alert["device_id"]}))
    if "get_merchant_risk" in names:
        wanted.append(("get_merchant_risk", {"merchant_id": alert["merchant_id"]}))
    if "search_policy" in names:
        wanted.append(("search_policy", {"query": f"{category} {alert['channel']} {band} {hits} device merchant risk".strip()}))
    if "search_case_notes" in names:
        wanted.append(("search_case_notes", {"query": f"{category} {alert['channel']} {hits}".strip()}))
    return [{"id": f"stub-{i}", "name": n, "arguments": json.dumps(a)} for i, (n, a) in enumerate(wanted)]


def _stub_brief(evidence: dict[str, Any]) -> dict[str, Any]:
    clauses = evidence.get("POLICY_CLAUSES", [])
    if not clauses:
        return {"recommendation": "escalate", "confidence": 0.3, "rationale": "No policy clause matched.",
                "cited_clause_ids": [], "signals": []}
    top = max(clauses, key=lambda c: c["score"])
    device_known = evidence.get("LIVE_DATA_AUTHORITATIVE", {}).get("get_device_profile") is not None
    needs_device = "device" in top["text"].lower()
    confidence = 0.9 if (device_known or not needs_device) else 0.5
    return {
        "recommendation": top["action"],
        "confidence": confidence,
        "rationale": f"Offline stub follows the highest-scoring clause {top['clause_id']}.",
        "cited_clause_ids": [top["clause_id"]],
        "signals": [top["clause_id"]],
    }


def make_llm(force_offline: bool = False):
    key = openrouter_key()
    if force_offline or not key:
        return StubLLM()
    return OpenRouterLLM(key)
