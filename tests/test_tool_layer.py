import pytest

from config import REFERENCE_NOW
from tools.live_tools import ALL_TOOLS, ALLOWED_FIELDS, Faults, ToolLayer
from tools.store import get_store


@pytest.fixture
def alert():
    return get_store().alert("A003")  # customer C03, device D03, merchant M03


def layer(alert, tmp_path, allowed=ALL_TOOLS, faults=None, timeout_s=3.0, retries=2):
    return ToolLayer(alert, "t-run", allowed, faults=faults, timeout_s=timeout_s, retries=retries,
                     log_dir=tmp_path, now=REFERENCE_NOW)


def test_scope_blocks_other_customer(alert, tmp_path):
    rec = layer(alert, tmp_path).call("get_transaction_history", {"customer_id": "C02", "window_days": 90})
    assert rec["status"] == "out_of_scope" and rec["data"] is None and rec["attempts"] == 0


def test_scope_blocks_other_device_and_merchant(alert, tmp_path):
    lt = layer(alert, tmp_path)
    assert lt.call("get_device_profile", {"device_id": "D01"})["status"] == "out_of_scope"
    assert lt.call("get_merchant_risk", {"merchant_id": "M01"})["status"] == "out_of_scope"


def test_strict_schema_rejects_extra_missing_and_wrong_types(alert, tmp_path):
    lt = layer(alert, tmp_path)
    assert lt.call("get_transaction_history", {"customer_id": "C03", "window_days": 90, "limit": 5})["status"] == "invalid_args"
    assert lt.call("get_transaction_history", {"customer_id": "C03"})["status"] == "invalid_args"
    assert lt.call("get_transaction_history", {"customer_id": 3, "window_days": 90})["status"] == "invalid_args"
    assert lt.call("get_transaction_history", {"customer_id": "C03", "window_days": 9999})["status"] == "invalid_args"
    assert lt.call("search_policy", {"query": "x" * 500})["status"] == "invalid_args"


def test_tool_not_in_version_is_refused(alert, tmp_path):
    rec = layer(alert, tmp_path, allowed=("get_merchant_risk",)).call("get_device_profile", {"device_id": "D03"})
    assert rec["status"] == "not_allowed"


def test_output_is_minimised(alert, tmp_path):
    lt = layer(alert, tmp_path)
    rows = lt.call("get_transaction_history", {"customer_id": "C03", "window_days": 90})["data"]["rows"]
    assert rows and all(set(r) == set(ALLOWED_FIELDS["get_transaction_history"]) for r in rows)
    dev = lt.call("get_device_profile", {"device_id": "D03"})["data"]
    assert set(dev) == set(ALLOWED_FIELDS["get_device_profile"])


def test_timeout_is_reported_not_silent(alert, tmp_path):
    lt = layer(alert, tmp_path, faults=Faults(timeout_tools=frozenset({"get_merchant_risk"})), timeout_s=0.2, retries=0)
    rec = lt.call("get_merchant_risk", {"merchant_id": "M03"})
    assert rec["status"] == "timeout" and rec["data"] is None
    assert "get_merchant_risk" in lt.failed()


def test_failure_retries_then_reports_error(alert, tmp_path):
    lt = layer(alert, tmp_path, faults=Faults(fail_tools=frozenset({"get_merchant_risk"})), retries=2)
    rec = lt.call("get_merchant_risk", {"merchant_id": "M03"})
    assert rec["status"] == "error" and rec["attempts"] == 3


def test_every_call_is_logged(alert, tmp_path):
    from tools import call_log

    layer(alert, tmp_path).call("get_merchant_risk", {"merchant_id": "M03"})
    logged = call_log.read("tool_calls.jsonl", tmp_path)
    assert len(logged) == 1 and logged[0]["tool"] == "get_merchant_risk"
