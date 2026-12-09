"""Shadow mode: both rule sets on a new stream, disagreements counted, verdict without any action."""

from app.services.defense_engine import (
    DEFAULT_DECISION_THRESHOLD,
    DEFAULT_RISK_LEVELS,
    DEFAULT_RULES_CONFIG,
)
from app.services.shadow_mode import build_stream, classify, run_shadow_decisions, summarize_decisions


def _op(n, old, new, amount, fraud):
    return {"n": n, "amount": amount, "fraud": fraud, "old": {"route": old}, "new": {"route": new}, "kind": classify(old, new)}


def test_disagreement_counters_on_a_hand_made_example():
    ops = [
        _op(1, "allow", "allow", 100.0, False),   # same
        _op(2, "block", "block", 900.0, True),    # same
        _op(3, "allow", "block", 500.0, True),    # new blocks, old passed: fraud intercepted
        _op(4, "review", "block", 300.0, False),  # new blocks, old passed (review): false block added
        _op(5, "block", "allow", 700.0, True),    # new passes, old blocked: fraud released
        _op(6, "block", "review", 200.0, False),  # new passes, old blocked: false block removed
        _op(7, "allow", "review", 50.0, False),   # review routing differs
        _op(8, "review", "allow", 80.0, True),    # review routing differs, fraud
    ]
    s = summarize_decisions(ops)
    assert (s["operations"], s["same"], s["disagreements"]) == (8, 2, 6)
    k = s["kinds"]
    assert k["new_block_old_pass"] == {"count": 2, "amount": 800.0, "fraud_count": 1, "fraud_amount": 500.0, "legit_count": 1, "legit_amount": 300.0}
    assert k["new_pass_old_block"] == {"count": 2, "amount": 900.0, "fraud_count": 1, "fraud_amount": 700.0, "legit_count": 1, "legit_amount": 200.0}
    assert k["review_diff"] == {"count": 2, "amount": 130.0, "fraud_count": 1, "fraud_amount": 80.0, "legit_count": 1, "legit_amount": 50.0}
    assert s["intercepted_fraud_amount"] == 500.0 and s["added_false_block_amount"] == 300.0
    assert s["released_fraud_amount"] == 700.0 and s["removed_false_block_amount"] == 200.0
    assert s["fraud_operations"] == 4 and s["legit_operations"] == 4
    # old blocks fraud #2, #5 of 4 -> 50%; new blocks #2, #3 -> 50%
    assert s["old"]["recall"] == 0.5 and s["new"]["recall"] == 0.5
    assert s["old"]["false_blocks"] == 1 and s["old"]["false_block_amount"] == 200.0
    assert s["new"]["false_blocks"] == 1 and s["new"]["false_block_amount"] == 300.0
    assert summarize_decisions([])["old"]["recall"] is None  # no fraud in the stream -> unavailable, not 0


def test_stream_is_a_new_dataset_and_both_decisions_are_recorded():
    stream, cust, truth = build_stream(1042, transaction_count=400, customer_count=40)
    src, _, _ = build_stream(42, transaction_count=400, customer_count=40)
    assert [t["amount_kzt"] for t in stream] != [t["amount_kzt"] for t in src]
    assert all("ground_truth_label" not in t and "scenario_type" not in t for t in stream)
    cfg = {"rules_config": DEFAULT_RULES_CONFIG, "decision_threshold": DEFAULT_DECISION_THRESHOLD, "risk_levels": DEFAULT_RISK_LEVELS}
    stricter = {**cfg, "decision_threshold": 30.0}
    ops = run_shadow_decisions(stream, cust, truth, cfg, stricter)
    assert len(ops) == 400 and [o["n"] for o in ops] == list(range(1, 401))
    assert all(o["old"]["route"] in ("allow", "review", "block") and o["new"]["route"] in ("allow", "review", "block") for o in ops)
    assert all(o["kind"] == classify(o["old"]["route"], o["new"]["route"]) for o in ops)
    # A lower block threshold can only add blocks, never release one.
    s = summarize_decisions(ops)
    assert s["kinds"]["new_pass_old_block"]["count"] == 0
    assert s["kinds"]["new_block_old_pass"]["count"] > 0
    assert run_shadow_decisions(stream, cust, truth, cfg, stricter) == ops  # deterministic


def _summary(old_recall, new_recall, intercepted, added_false, released=0.0, fpr=0.005, fraud_ops=50):
    return {
        "old": {"recall": old_recall}, "new": {"recall": new_recall, "false_positive_rate": fpr},
        "intercepted_fraud_amount": intercepted, "added_false_block_amount": added_false,
        "released_fraud_amount": released, "fraud_operations": fraud_ops,
    }


def test_verdict_rule():
    from app.services.shadow_mode import shadow_verdict

    ok = shadow_verdict(_summary(0.2, 0.8, 1_000_000, 100_000))
    assert ok["verdict"] == "enable" and ok["failed"] == [] and ok["action_taken"] is None
    # Regression in detection -> do not enable, whatever the money says.
    reg = shadow_verdict(_summary(0.8, 0.6, 5_000_000, 0))
    assert reg["verdict"] == "do_not_enable" and "no_detection_drop" in reg["failed"]
    # Releases more fraud money than it intercepts -> do not enable.
    assert shadow_verdict(_summary(0.5, 0.5, 100.0, 0.0, released=200.0))["verdict"] == "do_not_enable"
    # Too many false blocks overall -> do not enable.
    assert shadow_verdict(_summary(0.2, 0.8, 1e6, 0, fpr=0.03))["verdict"] == "do_not_enable"
    # Never "enable" when false-block money exceeds intercepted money or detection is below 50%.
    fb = shadow_verdict(_summary(0.2, 0.8, 100_000, 150_000))
    assert fb["verdict"] == "enable_with_review" and fb["failed"] == ["false_blocks_not_above_intercepted"]
    weak = shadow_verdict(_summary(0.1, 0.4, 1_000_000, 0))
    assert weak["verdict"] == "enable_with_review" and weak["failed"] == ["detection_at_least_min"]
    thin = shadow_verdict(_summary(0.2, 0.8, 1e6, 0, fraud_ops=4))
    assert thin["verdict"] == "enable_with_review" and thin["failed"] == ["enough_fraud"]
    # No fraud at all in the stream: detection is unknown, so it can never be "enable".
    none = shadow_verdict(_summary(None, None, 0, 0, fraud_ops=0))
    assert none["verdict"] == "do_not_enable"
