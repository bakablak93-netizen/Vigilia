"""Money shown as "missed" is split by routing: held for manual review vs allowed through."""

from pathlib import Path
import sys

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.evaluation_engine import compute_binary_metrics  # noqa: E402


def _assert_routing_split(m: dict) -> None:
    assert m["review_fraud_count"] + m["allowed_fraud_count"] == m["false_negatives"]
    assert m["review_fraud_amount"] + m["allowed_fraud_amount"] == pytest.approx(m["missed_fraud_amount"], abs=0.05)
    assert m["review_fraud_count"] + m["review_legit_count"] == m["review_queue_count"]


def test_routing_split_unit():
    rec = lambda gt, pred, action, amt: {  # noqa: E731
        "ground_truth_label": gt, "predicted_label": pred, "routing_action": action,
        "amount_kzt": amt, "risk_score": 0.0, "risk_level": "low",
    }
    m = compute_binary_metrics(
        [
            rec(1, 1, "block", 100.0),
            rec(1, 0, "review", 40.0),
            rec(1, 0, "review", 60.0),
            rec(1, 0, "allow", 7.0),
            rec(0, 0, "review", 500.0),
            rec(0, 0, "allow", 900.0),
            rec(0, 1, "block", 30.0),
        ]
    )["metrics"]
    assert m["prevented_fraud_amount"] == 100.0
    assert m["review_fraud_count"] == 2 and m["review_fraud_amount"] == 100.0
    assert m["allowed_fraud_count"] == 1 and m["allowed_fraud_amount"] == 7.0
    assert m["missed_fraud_amount"] == 107.0
    assert m["review_legit_count"] == 1 and m["review_queue_count"] == 3
    # Recall keeps its definition: share of risk events auto-blocked.
    assert m["recall"] == 0.25
    _assert_routing_split(m)


def test_scenario_metrics_carry_routing_split_that_sums_to_overall():
    from app.services.evaluation_engine import evaluate_predictions

    preds, gt = [], {}
    rows = [
        ("duplicate_payment", 1, 0, "review", 40.0), ("duplicate_payment", 1, 0, "allow", 10.0),
        ("duplicate_payment", 1, 1, "block", 99.0), ("unusual_amount", 1, 0, "review", 5.0),
        ("unusual_amount", 0, 0, "allow", 1.0), ("normal_activity", 0, 0, "review", 2.0),
    ]
    for i, (scen, label, pred, action, amt) in enumerate(rows, 1):
        preds.append({"transaction_id": i, "predicted_label": pred, "routing_action": action, "amount_kzt": amt,
                      "risk_score": 0.0, "risk_level": "low", "triggered_rules": []})
        gt[i] = {"ground_truth_label": label, "scenario_type": scen}
    out = evaluate_predictions(preds, gt)
    by = {s["scenario_type"]: s for s in out["scenario_metrics"]}
    assert by["duplicate_payment"]["review_fraud_count"] == 1 and by["duplicate_payment"]["allowed_fraud_count"] == 1
    assert by["unusual_amount"]["review_fraud_count"] == 1 and by["unusual_amount"]["allowed_fraud_count"] == 0
    overall = out["metrics"]
    for key in ("review_fraud_count", "allowed_fraud_count", "review_fraud_amount", "allowed_fraud_amount"):
        assert sum(s[key] for s in out["scenario_metrics"]) == overall[key]
