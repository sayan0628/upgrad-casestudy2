"""Evaluation runner. Scores the agent against data/eval/labels.json. Labels are never shown to the agent.

Examples:
  python -m eval.run_eval --backend openrouter --version v1 --model "Claude Sonnet 5.5" --name v1_sonnet
  python -m eval.run_eval --backend openrouter --version v2 --model "Claude Sonnet 5.5" --name v2_sonnet
  python -m eval.run_eval --backend stub --version v2 --sweep --name v2_stub_sweep

--sweep re-applies the escalation rules to the logged evidence at each threshold (no model calls),
so the threshold is chosen on evidence rather than set by hand. It reports the cost-minimising value.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from agent.llm import StubLLM, make_llm
from agent.escalation import decide
from agent.orchestrator import ctx_from_dict, investigate
from config import (
    ANALYST_MINUTES_PER_ALERT, COPILOT_MINUTES_PER_ALERT, DEFAULT_MODEL_LABEL, EVAL_LABELS_PATH, EVAL_RESULTS_DIR,
    MODEL_CHOICES,
)
from eval.metrics import score, summarise_latency

THRESHOLD_GRID = [round(0.50 + 0.05 * i, 2) for i in range(10)]  # 0.50 .. 0.95


def run(args) -> dict:
    labels = json.loads(EVAL_LABELS_PATH.read_text())
    if args.backend == "stub":
        llm = StubLLM()
    elif args.backend == "openrouter":
        llm = make_llm()
        if llm.backend != "openrouter":
            raise SystemExit("OPENROUTER_API_KEY is not set. Add it to .env, or use --backend stub.")
    else:
        llm = make_llm()

    rows = []
    for alert_id in labels:
        r = investigate(alert_id, primary_model_label=args.model, use_router=args.router,
                        version=args.version, llm=llm, log=True)
        rows.append({
            "alert_id": alert_id, "label": labels[alert_id], "final": r["final"], "rule_fired": r["rule_fired"],
            "model_label": r["model_label"], "fallback_used": r["fallback_used"], "backend": r["backend"],
            "version": r["version"], "latency_s": r["latency_s"], "tool_calls": len(r["tool_calls"]),
            "tool_failures": r["tool_failures"], "injection_flags": r["injection_flags"],
            "run_id": r["run_id"], "ctx": r["ctx"], "threshold": r["threshold"],
        })
        print(f"{alert_id} label={labels[alert_id]:<8} final={r['final']:<8} rule={r['rule_fired']:<22} "
              f"model={str(r['model_label']):<17} {r['latency_s']:.2f}s", flush=True)

    finals = {r["alert_id"]: r["final"] for r in rows}
    metrics = score(finals, labels)
    metrics["latency"] = summarise_latency([r["latency_s"] for r in rows])
    metrics["within_60s"] = sum(r["latency_s"] <= 60 for r in rows)
    metrics["hours_saved_per_100_alerts_estimate"] = round(
        100 * (ANALYST_MINUTES_PER_ALERT - COPILOT_MINUTES_PER_ALERT) / 60, 1)
    metrics["fallback_count"] = sum(r["fallback_used"] for r in rows)

    out = {"name": args.name, "backend": rows[0]["backend"], "version": args.version,
           "model": args.model, "router": args.router, "metrics": metrics, "rows": rows}

    if args.sweep:
        out["sweep"] = sweep(rows, labels)
        print("\nThreshold sweep (cost-minimising value, ties go to the higher threshold):")
        for t, m in out["sweep"]["table"].items():
            print(f"  threshold {t}: acc={m['triage_accuracy']} fn={m['fn_count']} fp={m['fp_count']} "
                  f"esc={m['escalation_rate']} cost={m['weighted_cost']}")
        print(f"  recommended threshold: {out['sweep']['recommended']}")
    return out


def sweep(rows: list[dict], labels: dict[str, str]) -> dict:
    table = {}
    for t in THRESHOLD_GRID:
        finals = {}
        for r in rows:
            if r["ctx"] is None:
                finals[r["alert_id"]] = r["final"]  # fallback path: threshold does not apply
            else:
                finals[r["alert_id"]] = decide(ctx_from_dict(r["ctx"], t))[0]
        table[t] = score(finals, labels)
    best = min(THRESHOLD_GRID, key=lambda t: (table[t]["weighted_cost"], -t))
    return {"table": table, "recommended": best}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backend", choices=["auto", "stub", "openrouter"], default="auto")
    p.add_argument("--version", default="v2")
    p.add_argument("--model", default=DEFAULT_MODEL_LABEL, choices=list(MODEL_CHOICES))
    p.add_argument("--router", action="store_true")
    p.add_argument("--sweep", action="store_true")
    p.add_argument("--name", default=f"run-{int(time.time())}")
    args = p.parse_args()

    out = run(args)
    EVAL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = EVAL_RESULTS_DIR / f"{args.name}.json"
    path.write_text(json.dumps(out, indent=2, default=str))
    m = out["metrics"]
    print(f"\n[{args.name}] backend={out['backend']} version={args.version} model={args.model} router={args.router}")
    print(f"accuracy={m['triage_accuracy']} FN={m['fn_count']} (rate {m['fn_rate']}) "
          f"FP={m['fp_count']} (rate {m['fp_rate']}) escalation_rate={m['escalation_rate']} "
          f"escalation_precision={m['escalation_precision']} cost={m['weighted_cost']}")
    print(f"latency mean={m['latency']['mean_s']}s max={m['latency']['max_s']}s within60s={m['within_60s']}/{m['n']} "
          f"fallbacks={m['fallback_count']}")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
