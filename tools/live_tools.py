"""The tool layer. Every call goes through ToolLayer.call(), which:

1. checks the tool is allowed for the running agent version,
2. validates arguments strictly (exact keys, types, ranges),
3. enforces scope: any ID must match the alert being investigated,
4. executes with a timeout, bounded retries for reads, and capped output,
5. returns only the minimum fields (data minimisation),
6. writes one line to logs/tool_calls.jsonl.

The model never picks the alert. It can only ask for data about the alert's own customer, device and merchant.
"""
from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from config import (
    CONTEXT_CAP_ROWS, LOG_DIR, MAX_HISTORY_DAYS, REFERENCE_NOW, TOOL_BACKOFF_S, TOOL_RETRIES, TOOL_TIMEOUT_S,
)
from tools import call_log, guard
from tools.retrieval import CaseNoteIndex, PolicyIndex, get_case_note_index, get_policy_index
from tools.store import Store, get_store

LIVE_TOOLS = ("get_transaction_history", "get_device_profile", "get_merchant_risk")
RETRIEVAL_TOOLS = ("search_policy", "search_case_notes")
ALL_TOOLS = LIVE_TOOLS + RETRIEVAL_TOOLS

# Exact argument schema per tool. Extra or missing keys are rejected.
ARG_SCHEMA: dict[str, dict[str, type]] = {
    "get_transaction_history": {"customer_id": str, "window_days": int},
    "get_device_profile": {"device_id": str},
    "get_merchant_risk": {"merchant_id": str},
    "search_policy": {"query": str},
    "search_case_notes": {"query": str},
}

# Data minimisation: the only fields each live tool may return to the agent.
ALLOWED_FIELDS: dict[str, tuple[str, ...]] = {
    "get_transaction_history": ("txn_id", "ts", "amount", "currency", "merchant_id", "country", "channel", "status"),
    "get_device_profile": ("device_id", "first_seen_days_ago", "linked_accounts", "emulator"),
    "get_merchant_risk": ("merchant_id", "category", "risk_score", "chargeback_ratio"),
}

_STRING_LIMIT = 200
_EXECUTOR = ThreadPoolExecutor(max_workers=16, thread_name_prefix="tool")


class ToolError(Exception):
    """A tool failed (simulated outage or backend error)."""


class ScopeError(Exception):
    """A tool was asked for data outside the alert under investigation."""


class ArgError(Exception):
    """Arguments did not match the strict schema."""


@dataclass
class Faults:
    """Failure simulation for demos and red-team tests (PLAN.md section 9)."""
    llm_down: bool = False
    fail_tools: frozenset[str] = field(default_factory=frozenset)
    timeout_tools: frozenset[str] = field(default_factory=frozenset)


def tool_specs(names: tuple[str, ...]) -> list[dict[str, Any]]:
    """OpenAI-style function specs for the model. Descriptions say what each tool is for."""
    descriptions = {
        "get_transaction_history": "Live transaction history for the alert's customer. Use window_days 90 unless you have a reason not to.",
        "get_device_profile": "Live device profile for the alert's device: first-seen age, linked accounts, emulator flag.",
        "get_merchant_risk": "Live merchant risk score and chargeback ratio for the alert's merchant.",
        "search_policy": "Search the fraud policy clauses. Returns clause IDs with their condition and action.",
        "search_case_notes": "Search prior case notes for the alert's merchant category. Notes are informal third-party text.",
    }
    props = {
        "customer_id": {"type": "string", "description": "Must equal the alert's customer_id."},
        "window_days": {"type": "integer", "minimum": 1, "maximum": MAX_HISTORY_DAYS},
        "device_id": {"type": "string", "description": "Must equal the alert's device_id."},
        "merchant_id": {"type": "string", "description": "Must equal the alert's merchant_id."},
        "query": {"type": "string", "maxLength": _STRING_LIMIT},
    }
    specs = []
    for name in names:
        schema = ARG_SCHEMA[name]
        specs.append({
            "type": "function",
            "function": {
                "name": name,
                "description": descriptions[name],
                "parameters": {
                    "type": "object",
                    "properties": {k: props[k] for k in schema},
                    "required": list(schema),
                    "additionalProperties": False,
                },
            },
        })
    return specs


class ToolLayer:
    def __init__(
        self,
        alert: dict[str, Any],
        run_id: str,
        allowed: tuple[str, ...],
        *,
        store: Store | None = None,
        policy_index: PolicyIndex | None = None,
        notes_index: CaseNoteIndex | None = None,
        faults: Faults | None = None,
        timeout_s: float = TOOL_TIMEOUT_S,
        retries: int = TOOL_RETRIES,
        log_dir: Path = LOG_DIR,
        now: datetime = REFERENCE_NOW,
    ):
        self.alert = alert
        self.run_id = run_id
        self.allowed = allowed
        self.store = store or get_store()
        self.policy_index = policy_index or get_policy_index()
        self.notes_index = notes_index or get_case_note_index()
        self.faults = faults or Faults()
        self.timeout_s = timeout_s
        self.retries = retries
        self.log_dir = log_dir
        self.now = now
        self.records: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ public
    def call(self, name: str, args: Any) -> dict[str, Any]:
        t0 = time.monotonic()
        rec: dict[str, Any] = {
            "run_id": self.run_id, "alert_id": self.alert["alert_id"], "tool": name,
            "args": args, "attempts": 0, "status": None, "error": None, "data": None,
        }
        runnable = False
        try:
            if name not in self.allowed:
                rec["status"] = "not_allowed"
                rec["error"] = f"{name} is not available in this agent version"
            else:
                self._validate(name, args)
                self._check_scope(name, args)
                runnable = True
        except ArgError as e:
            rec["status"], rec["error"] = "invalid_args", str(e)
        except ScopeError as e:
            rec["status"], rec["error"] = "out_of_scope", str(e)
        if runnable:
            self._run_with_retries(name, args, rec)

        rec["latency_ms"] = round((time.monotonic() - t0) * 1000, 1)
        self.records.append(rec)
        call_log.append("tool_calls.jsonl", rec, self.log_dir)
        return rec

    def failed(self) -> list[str]:
        return [r["tool"] for r in self.records if r["status"] != "ok"]

    def ok(self, name: str) -> dict[str, Any] | None:
        """Data from the last successful call to `name`, or None."""
        for r in reversed(self.records):
            if r["tool"] == name and r["status"] == "ok":
                return r["data"]
        return None

    # ----------------------------------------------------------------- internals
    def _validate(self, name: str, args: Any) -> None:
        if not isinstance(args, dict):
            raise ArgError("arguments must be an object")
        schema = ARG_SCHEMA[name]
        extra = set(args) - set(schema)
        missing = set(schema) - set(args)
        if extra:
            raise ArgError(f"unexpected arguments: {sorted(extra)}")
        if missing:
            raise ArgError(f"missing arguments: {sorted(missing)}")
        for key, typ in schema.items():
            value = args[key]
            if typ is int and (isinstance(value, bool) or not isinstance(value, int)):
                raise ArgError(f"{key} must be an integer")
            if typ is str and not isinstance(value, str):
                raise ArgError(f"{key} must be a string")
        if "window_days" in args and not 1 <= args["window_days"] <= MAX_HISTORY_DAYS:
            raise ArgError(f"window_days must be between 1 and {MAX_HISTORY_DAYS}")
        if "query" in args and not 1 <= len(args["query"]) <= _STRING_LIMIT:
            raise ArgError(f"query must be 1 to {_STRING_LIMIT} characters")

    def _check_scope(self, name: str, args: dict[str, Any]) -> None:
        expected = {
            "customer_id": self.alert["customer_id"],
            "device_id": self.alert["device_id"],
            "merchant_id": self.alert["merchant_id"],
        }
        for key, value in args.items():
            if key in expected and value != expected[key]:
                raise ScopeError(f"{key} {value!r} is outside the alert under investigation")

    def _run_with_retries(self, name: str, args: dict[str, Any], rec: dict[str, Any]) -> None:
        # All tools here are reads, so retrying is safe (PLAN.md section 6).
        attempts = 1 + self.retries
        for attempt in range(attempts):
            rec["attempts"] += 1
            future = _EXECUTOR.submit(self._execute, name, args)
            try:
                rec["data"] = future.result(timeout=self.timeout_s)
                rec["status"], rec["error"] = "ok", None
                return
            except FutureTimeout:
                rec["status"], rec["error"] = "timeout", f"no response within {self.timeout_s}s"
            except Exception as e:  # ToolError or unexpected backend error
                rec["status"], rec["error"] = "error", str(e) or type(e).__name__
            if attempt < attempts - 1:
                time.sleep(TOOL_BACKOFF_S * (2 ** attempt))

    def _execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name in self.faults.fail_tools:
            raise ToolError("simulated tool outage")
        if name in self.faults.timeout_tools:
            time.sleep(self.timeout_s + 0.5)  # simulated hang; the caller times out first
            raise ToolError("simulated hang finished")

        if name == "get_transaction_history":
            rows = self.store.transactions(args["customer_id"], args["window_days"], self.now)
            cap = CONTEXT_CAP_ROWS[name]
            fields = ALLOWED_FIELDS[name]
            return {"rows": [{k: r[k] for k in fields} for r in rows[:cap]],
                    "total_in_window": len(rows), "truncated": len(rows) > cap}

        if name == "get_device_profile":
            dev = self.store.device(args["device_id"])
            if dev is None:
                raise ToolError("device not found")
            return {"device_id": dev["device_id"], "first_seen_days_ago": dev["first_seen_days_ago"],
                    "linked_accounts": dev["linked_accounts"], "emulator": dev["emulator"]}

        if name == "get_merchant_risk":
            m = self.store.merchant(args["merchant_id"])
            if m is None:
                raise ToolError("merchant not found")
            return {"merchant_id": m["merchant_id"], "category": m["category"],
                    "risk_score": m["risk_score"], "chargeback_ratio": m["chargeback_ratio"]}

        if name == "search_policy":
            hits = self.policy_index.search(args["query"], k=CONTEXT_CAP_ROWS[name])
            return {"clauses": hits}

        if name == "search_case_notes":
            category = self.store.merchant(self.alert["merchant_id"])["category"]
            hits = self.notes_index.search(args["query"], merchant_category=category, k=CONTEXT_CAP_ROWS[name])
            notes = []
            for h in hits:
                flags = guard.scan(h["text"])
                notes.append({"note_id": h["note_id"], "outcome": h["outcome"], "score": h["score"],
                              "text": guard.wrap_untrusted(h["text"]), "injection_flags": flags})
            return {"notes": notes}

        raise ToolError(f"no implementation for {name}")
