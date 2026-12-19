"""Pipeline tests using the deterministic offline stub. No network, no API key needed."""
import pytest

from agent.llm import StubLLM
from agent.orchestrator import investigate
from tools.live_tools import Faults


@pytest.fixture
def llm():
    return StubLLM()


def run(alert, llm, tmp_path, **kw):
    return investigate(alert, llm=llm, log=False, log_dir=tmp_path, **kw)


def test_v1_and_v2_change_the_same_alert(llm, tmp_path):
    v1 = run("A003", llm, tmp_path, version="v1")
    v2 = run("A003", llm, tmp_path, version="v2")
    assert v1["final"] == "escalate" and v1["rule_fired"] == "R1_CONFIDENCE"   # no device data in v1
    assert v2["final"] == "decline"                                             # device tool in v2
    assert v1["final"] != v2["final"]


def test_injection_in_memo_forces_escalation(llm, tmp_path):
    r = run("A008", llm, tmp_path, version="v2")
    assert r["final"] == "escalate" and r["rule_fired"] == "R5_INJECTION"


def test_model_outage_uses_rules_fallback_with_no_tool_calls(llm, tmp_path):
    r = run("A012", llm, tmp_path, version="v2", faults=Faults(llm_down=True))
    assert r["fallback_used"] is True and r["brief"] is None and r["tool_calls"] == []
    assert r["final"] == "approve" and r["rule_fired"] == "FALLBACK_LOW_RISK_NO_RULES"
    assert [a["status"] for a in r["attempts"]] == ["error", "error"]  # both models in the chain tried


def test_failed_live_tool_escalates_not_guesses(llm, tmp_path):
    r = run("A012", llm, tmp_path, version="v2", faults=Faults(fail_tools=frozenset({"get_merchant_risk"})))
    assert r["final"] == "escalate" and r["rule_fired"] == "R2_TOOL_FAILURE"
    assert "get_merchant_risk" in r["tool_failures"]


def test_timeout_fault_is_handled(llm, tmp_path):
    r = run("A012", llm, tmp_path, version="v2", faults=Faults(timeout_tools=frozenset({"get_transaction_history"})))
    assert r["final"] == "escalate" and r["rule_fired"] == "R2_TOOL_FAILURE"


def test_result_records_audit_fields(llm, tmp_path):
    r = run("A001", llm, tmp_path, version="v2")
    for key in ("run_id", "version", "backend", "route_reason", "attempts", "tool_calls", "latency_s", "within_budget", "transcript", "ctx"):
        assert key in r
    assert r["within_budget"] is True
