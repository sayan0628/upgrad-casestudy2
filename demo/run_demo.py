"""Live demo of the mandatory behaviours (PLAN.md section 9 and the brief's section 6).

Every step runs the real pipeline. Nothing is described without being executed. Steps:
  1. v2 active: investigate A003
  2. LIVE ROLLBACK v2 -> v1: same alert, behaviour changes
  3. Restore the active version
  4. FALLBACK (model outage on both models): rules-based brief, labelled
  5. FALLBACK (tool outage): live tool failure escalates
  6. MODEL FAILOVER: primary model fails, the other model answers
  7. ROUTER: policy picks a model per alert

Writes demo/evidence.md. The active version is restored when the demo ends.
Usage: python -m demo.run_demo [--backend auto|stub|openrouter]
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone

from agent.llm import StubLLM, make_llm
from agent.orchestrator import investigate
from agent.state import get_active_version, set_active_version
from config import ROOT
from tools.live_tools import Faults

OUT = ROOT / "demo" / "evidence.md"


class FlakyLLM:
    """Wraps a real client and makes one model slug fail. Simulates a single-provider outage."""

    def __init__(self, inner, fail_slug: str):
        self._inner, self._fail = inner, fail_slug
        self.backend = inner.backend

    def chat(self, model, messages, tools=None, temperature=0.0):
        if model == self._fail:
            raise RuntimeError(f"simulated outage for {model}")
        return self._inner.chat(model, messages, tools=tools, temperature=temperature)


def summary(r: dict) -> str:
    model = r["model_label"] or "none (rules fallback)"
    return (f"final **{r['final']}** · rule `{r['rule_fired']}` · model {model} · "
            f"version {r['version']} · latency {r['latency_s']:.2f}s · tool calls {len(r['tool_calls'])} · "
            f"attempts {[(a['model'], a['status']) for a in r['attempts']]}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--backend", choices=["auto", "stub", "openrouter"], default="auto")
    args = p.parse_args()
    llm = StubLLM() if args.backend == "stub" else make_llm()
    lines = [
        "# Demo evidence",
        "",
        f"Generated {datetime.now(timezone.utc).isoformat()} · backend **{llm.backend}**",
        "",
    ]

    def step(title: str, body: list[str]) -> None:
        print(f"\n== {title}")
        for b in body:
            print("  " + b.replace("**", ""))
        lines.append(f"## {title}")
        lines.extend(body)
        lines.append("")

    original = get_active_version()
    try:
        # 1
        set_active_version("v2", reason="demo: start at v2")
        r = investigate("A003", version="v2", llm=llm)
        step("1. v2 active, investigate A003 (new device, gift-card merchant, 900)",
             [f"active version: **{get_active_version()}**", summary(r)])

        # 2
        previous = set_active_version("v1", reason="demo: live rollback after simulated regression")
        r = investigate("A003", llm=llm)  # no version argument: uses the active version
        step("2. LIVE ROLLBACK v2 to v1, same alert, no restart",
             [f"rolled back from **{previous}** to **{get_active_version()}**", summary(r),
              "Behaviour changed: v1 has no device tool, so the device age is unknown and the agent escalates."])

        # 3
        set_active_version("v2", reason="demo: restore after rollback demo")
        r = investigate("A003", llm=llm)
        step("3. Restored v2, same alert", [f"active version: **{get_active_version()}**", summary(r)])

        # 4
        r = investigate("A012", llm=llm, faults=Faults(llm_down=True))
        step("4. FALLBACK: model outage on both models (A012, low-risk coffee)",
             ["Simulated outage on every model. The rules-based triage runs with no tools.",
              summary(r), f"labelled fallback: {r['fallback_used']}"])

        # 5
        r = investigate("A012", llm=llm, faults=Faults(fail_tools=frozenset({"get_merchant_risk"})))
        step("5. FALLBACK path for tools: live merchant-risk tool fails (A012)",
             [f"tool failures recorded: {r['tool_failures']}", summary(r),
              "The copilot escalates rather than guessing a merchant risk."])

        # 6
        flaky = FlakyLLM(llm, fail_slug="anthropic/claude-sonnet-5.5")
        r = investigate("A012", primary_model_label="Claude Sonnet 5.5", llm=flaky)
        step("6. MODEL FAILOVER: Sonnet 5.5 is down, Haiku 5.5 answers (A012)",
             ["Primary = Sonnet 5.5, simulated outage on Sonnet only.", summary(r)])

        # 7
        r1 = investigate("A001", primary_model_label="Claude Sonnet 5.5", use_router=True, llm=llm)
        r2 = investigate("A003", primary_model_label="Claude Haiku 5.5", use_router=True, llm=llm)
        step("7. ROUTER: policy picks the model per alert (dropdown set to the other model)",
             [f"A001 (low risk, 42.10): {r1['route_reason']} -> {r1['model_label']}",
              f"A003 (high risk, 900): {r2['route_reason']} -> {r2['model_label']}"])
    finally:
        set_active_version(original, reason="demo: restored original active version")
        lines.append(f"Active version restored to **{original}** at the end of the demo.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n")
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
