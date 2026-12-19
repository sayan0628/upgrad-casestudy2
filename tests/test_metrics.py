from eval.metrics import score


def test_fn_and_fp_rates_and_escalation_precision():
    labels = {"a": "decline", "b": "decline", "c": "approve", "d": "approve", "e": "escalate"}
    finals = {"a": "decline", "b": "approve", "c": "decline", "d": "approve", "e": "escalate"}
    m = score(finals, labels)
    assert m["fn_count"] == 1 and m["fn_rate"] == 0.5          # b cleared
    assert m["fp_count"] == 1 and m["fp_rate"] == 0.5          # c declined
    assert m["triage_accuracy"] == 0.6                          # a, d, e correct
    assert m["escalation_precision"] == 1.0 and m["escalation_rate"] == 0.2


def test_no_escalations_gives_none_precision():
    m = score({"a": "approve"}, {"a": "approve"})
    assert m["escalation_precision"] is None
