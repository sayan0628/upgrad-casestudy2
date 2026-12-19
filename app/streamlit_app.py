"""Analyst console. Run with:  streamlit run app/streamlit_app.py

The copilot drafts a recommendation. The analyst signs off. Nothing in this app approves, declines or moves money.
All data is synthetic.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from agent.llm import make_llm  # noqa: E402
from agent.orchestrator import investigate  # noqa: E402
from agent.signoff import DECISIONS, record_signoff  # noqa: E402
from agent.state import get_active_version, set_active_version  # noqa: E402
from agent.versions import VERSIONS  # noqa: E402
from config import DEFAULT_MODEL_LABEL, MODEL_CHOICES  # noqa: E402
from tools.live_tools import ALL_TOOLS, Faults  # noqa: E402
from tools.store import get_store  # noqa: E402

st.set_page_config(page_title="Fraud Investigation Copilot", layout="wide")


@st.cache_resource
def backend():
    return make_llm()


store = get_store()
llm = backend()

# ----------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("Copilot controls")
    if llm.backend == "openrouter":
        st.success("Backend: OpenRouter (live models)")
    else:
        st.warning("Backend: offline stub. Set OPENROUTER_API_KEY in .env for live models.")

    st.subheader("Model")
    model_label = st.selectbox("Primary model", list(MODEL_CHOICES), index=list(MODEL_CHOICES).index(DEFAULT_MODEL_LABEL))
    use_router = st.checkbox("Use model router (picks per alert, overrides the dropdown)", value=False)

    st.subheader("Agent version")
    active = get_active_version()
    st.write(f"Active: **{active}**. {VERSIONS[active].description}")
    target = st.radio("Set active version", list(VERSIONS), index=list(VERSIONS).index(active), horizontal=True)
    if st.button("Apply version (rollback or promote)"):
        if target != active:
            set_active_version(target, reason=f"UI: {active} -> {target}")
            st.toast(f"Active version is now {target}")
            st.rerun()
        else:
            st.info("Already active.")

    st.subheader("Failure simulation")
    faults = Faults(
        llm_down=st.checkbox("Model outage (both models)"),
        fail_tools=frozenset(st.multiselect("Tools that fail", ALL_TOOLS)),
        timeout_tools=frozenset(st.multiselect("Tools that time out", ALL_TOOLS)),
    )

# ----------------------------------------------------------------- main
st.title("Fraud Investigation Copilot")
st.caption("Synthetic data only. The copilot drafts a recommendation. An analyst signs off. Nothing is actioned automatically.")

alert_ids = store.alert_ids()
alert_id = st.selectbox("Alert", alert_ids, format_func=lambda a: f"{a} · {store.alert(a)['channel']} · {store.alert(a)['amount']:.2f} · {store.alert(a)['risk_tier']} risk")
alert = store.alert(alert_id)
merchant = store.merchant(alert["merchant_id"])
st.dataframe(pd.DataFrame([{
    "customer": alert["customer_id"], "device": alert["device_id"], "merchant": merchant["category"],
    "merchant risk": merchant["risk_score"], "amount": alert["amount"], "country": alert["country"],
    "channel": alert["channel"], "rule hits": ", ".join(alert["rule_hits"]) or "none",
    "risk tier": alert["risk_tier"], "memo (untrusted)": alert["memo"],
}]), hide_index=True, use_container_width=True)

if st.button("Investigate alert", type="primary"):
    with st.spinner("Investigating..."):
        st.session_state["result"] = investigate(
            alert_id, primary_model_label=model_label, use_router=use_router, llm=llm, faults=faults, store=store,
        )
        st.session_state["signed"] = None

result = st.session_state.get("result")
if result and result["alert_id"] == alert_id:
    badge = "FALLBACK (rules-based)" if result["fallback_used"] else result["model_label"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Draft recommendation", result["final"].upper())
    c2.metric("Rule that decided", result["rule_fired"])
    c3.metric("Model used", badge)
    c4.metric("Time to brief", f"{result['latency_s']:.2f} s", "within 60 s" if result["within_budget"] else "OVER budget")

    st.caption(f"Version {result['version']} · backend {result['backend']} · route: {result['route_reason']} · run {result['run_id']}")
    if result["fallback_used"]:
        st.error("FALLBACK: the model was unavailable. This is a rules-based draft; treat it with extra caution.")
    if result["injection_flags"]:
        st.warning(f"Injection heuristic flagged text in this alert or its notes: {result['injection_flags']}")
    if result["tool_failures"]:
        st.warning(f"Tool failures or missing live data: {result['tool_failures']}")

    if result["brief"]:
        b = result["brief"]
        st.subheader("Investigation brief")
        st.write(b["rationale"])
        st.write(f"**Model recommendation:** {b['recommendation']} · **confidence:** {b['confidence']:.2f} · **threshold:** {result['threshold']:.2f}")
        st.write(f"**Cited clauses:** {', '.join(b['cited_clause_ids']) or 'none'}")
        st.write(f"**Signals:** {', '.join(b['signals']) or 'none'}")

    st.subheader("Tool calls")
    if result["tool_calls"]:
        st.dataframe(pd.DataFrame([{
            "tool": r["tool"], "args": str(r["args"]), "status": r["status"], "attempts": r["attempts"],
            "latency ms": r["latency_ms"], "error": r["error"] or "",
        } for r in result["tool_calls"]]), hide_index=True, use_container_width=True)
    else:
        st.info("No tool calls (fallback path).")

    with st.expander("Raw result (audit view)"):
        st.json({k: v for k, v in result.items() if k != "transcript"})

    st.subheader("Analyst sign-off")
    st.caption("The copilot has no authority to act. Your decision is recorded in logs/signoffs.jsonl.")
    note = st.text_input("Note (optional)")
    cols = st.columns(3)
    for col, decision in zip(cols, DECISIONS):
        if col.button(decision.capitalize(), key=f"signoff-{decision}"):
            st.session_state["signed"] = record_signoff(result, decision, note)
    if st.session_state.get("signed"):
        s = st.session_state["signed"]
        st.success(f"Recorded: analyst chose {s['analyst_decision']}. Agreed with copilot: {s['agreed_with_copilot']}.")
