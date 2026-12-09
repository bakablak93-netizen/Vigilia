"""
Shadow mode: the adopted new rules run next to the current rules on a stream of operations. Nothing is
blocked or changed; every operation gets both decisions and the disagreements are recorded.

The stream is a NEW synthetic dataset generated with its own seed (by default the source dataset's seed
+ 1000): different customers and operations from the dataset the rules were tuned and checked on, so it
is neither the control slice nor the tuning data. It is generated in memory and is not stored as a
dataset, so it cannot leak into later tuning.

Disagreement types (by routing: block / review / allow):
- new_block_old_pass:  the new rules block, the current rules did not block (allowed or sent to review);
- new_pass_old_block:  the new rules do not block, the current rules blocked;
- review_diff:         neither blocks, but one sends the operation to manual review and the other allows it.
Ground truth (fraud or legitimate) is used only after both decisions are made, to count how many
disagreements turned out to be fraud and how many were false.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy.orm import Session

    from ..models import EvolutionRun, ShadowRun

from .defense_engine import DefenseEngine
from .simulator import generate_synthetic_dataset

KINDS = ("new_block_old_pass", "new_pass_old_block", "review_diff")
DEFAULT_STREAM_SEED_OFFSET = 1000


def build_stream(seed: int, transaction_count: int = 1000, customer_count: int = 100, risk_ratio: float = 0.05):
    """A new synthetic stream: sanitized transactions for the engines, customer profiles, ground truth."""
    customers, txs = generate_synthetic_dataset(
        transaction_count=transaction_count, customer_count=customer_count, risk_ratio=risk_ratio, seed=seed
    )
    customers_by_code = {
        c.customer_code: {
            "customer_type": c.customer_type,
            "activity_category": c.activity_category,
            "customer_segment": c.customer_segment,
            "account_age_days": c.account_age_days,
            "typical_amount_min_kzt": c.typical_amount_min_kzt,
            "typical_amount_max_kzt": c.typical_amount_max_kzt,
            "avg_amount_kzt": c.avg_amount_kzt,
            "std_amount_kzt": c.std_amount_kzt,
            "avg_tx_frequency_per_day": c.avg_tx_frequency_per_day,
        }
        for c in customers
    }
    sanitized: List[Dict[str, Any]] = []
    truth: Dict[int, int] = {}
    for i, t in enumerate(txs, start=1):
        meta = t.metadata_json or {}
        sanitized.append(
            {
                "id": i,
                "transaction_code": t.transaction_code,
                "customer_code": t.customer_code,
                "recipient_code": t.recipient_code,
                "amount_kzt": t.amount_kzt,
                "timestamp": t.timestamp,
                "transaction_type": t.transaction_type,
                "channel": t.channel,
                "is_new_recipient": t.is_new_recipient,
                "customer_segment": t.customer_segment,
                "transaction_frequency": t.transaction_frequency,
                "split_name": "stream",
                "device_changed": bool(meta.get("device_changed", False)),
                "geo_changed": bool(meta.get("geo_changed", False)),
                "minutes_since_device_change": meta.get("minutes_since_device_change"),
            }
        )
        truth[i] = int(t.ground_truth_label)
    return sanitized, customers_by_code, truth


def classify(old_route: str, new_route: str) -> str:
    if old_route == new_route:
        return "same"
    if new_route == "block":
        return "new_block_old_pass"
    if old_route == "block":
        return "new_pass_old_block"
    return "review_diff"


def run_shadow_decisions(
    stream: Sequence[Dict[str, Any]],
    customers_by_code: Dict[str, Dict[str, Any]],
    truth: Dict[int, int],
    current: Dict[str, Any],
    new: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Both rule sets on the same stream; one record per operation in stream order."""
    def run(cfg: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        eng = DefenseEngine(
            rules_config=cfg["rules_config"],
            decision_threshold=float(cfg["decision_threshold"]),
            risk_levels=cfg["risk_levels"],
        )
        return {p["transaction_id"]: p for p in eng.evaluate_transactions(stream, customers_by_code)}

    old_p, new_p = run(current), run(new)
    ordered = sorted(stream, key=lambda t: (t["timestamp"], t["id"]))
    out: List[Dict[str, Any]] = []
    for n, tx in enumerate(ordered, start=1):
        o, w = old_p[tx["id"]], new_p[tx["id"]]
        out.append(
            {
                "n": n,
                "code": tx["transaction_code"],
                "timestamp": tx["timestamp"].isoformat(),
                "amount": round(float(tx["amount_kzt"]), 2),
                "channel": tx["channel"],
                "type": tx["transaction_type"],
                "old": {"route": o["routing_action"], "score": o["risk_score"]},
                "new": {"route": w["routing_action"], "score": w["risk_score"]},
                "kind": classify(o["routing_action"], w["routing_action"]),
                "fraud": bool(truth.get(tx["id"], 0)),
            }
        )
    return out


def _empty_bucket() -> Dict[str, Any]:
    return {"count": 0, "amount": 0.0, "fraud_count": 0, "fraud_amount": 0.0, "legit_count": 0, "legit_amount": 0.0}


def summarize_decisions(ops: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Counters over a list of per-operation records (also used on the screen for the running totals)."""
    kinds = {k: _empty_bucket() for k in KINDS}
    total = len(ops)
    same = 0
    fraud_total = 0
    fraud_amount_total = 0.0
    per_rules = {
        side: {"blocked_fraud": 0, "blocked_fraud_amount": 0.0, "review_fraud": 0, "review_fraud_amount": 0.0,
               "allowed_fraud": 0, "allowed_fraud_amount": 0.0, "false_blocks": 0, "false_block_amount": 0.0,
               "review_legit": 0}
        for side in ("old", "new")
    }
    legit_total = 0
    for op in ops:
        amt = float(op["amount"])
        fraud = bool(op["fraud"])
        if fraud:
            fraud_total += 1
            fraud_amount_total += amt
        else:
            legit_total += 1
        for side in ("old", "new"):
            r = op[side]["route"]
            pr = per_rules[side]
            if fraud:
                key = {"block": "blocked_fraud", "review": "review_fraud", "allow": "allowed_fraud"}[r]
                pr[key] += 1
                pr[f"{key}_amount"] += amt
            elif r == "block":
                pr["false_blocks"] += 1
                pr["false_block_amount"] += amt
            elif r == "review":
                pr["review_legit"] += 1
        k = op["kind"]
        if k == "same":
            same += 1
            continue
        b = kinds[k]
        b["count"] += 1
        b["amount"] += amt
        side = "fraud" if fraud else "legit"
        b[f"{side}_count"] += 1
        b[f"{side}_amount"] += amt
    for b in kinds.values():
        for f in ("amount", "fraud_amount", "legit_amount"):
            b[f] = round(b[f], 2)
    for pr in per_rules.values():
        for f in list(pr):
            if f.endswith("_amount"):
                pr[f] = round(pr[f], 2)
        pr["recall"] = round(pr["blocked_fraud"] / fraud_total, 4) if fraud_total else None
        pr["false_positive_rate"] = round(pr["false_blocks"] / legit_total, 4) if legit_total else None
    return {
        "operations": total,
        "same": same,
        "disagreements": total - same,
        "fraud_operations": fraud_total,
        "fraud_amount": round(fraud_amount_total, 2),
        "legit_operations": legit_total,
        "kinds": kinds,
        "old": per_rules["old"],
        "new": per_rules["new"],
        # Money the switch would change, read off the disagreements:
        "intercepted_fraud_amount": kinds["new_block_old_pass"]["fraud_amount"],
        "added_false_block_amount": kinds["new_block_old_pass"]["legit_amount"],
        "released_fraud_amount": kinds["new_pass_old_block"]["fraud_amount"],
        "removed_false_block_amount": kinds["new_pass_old_block"]["legit_amount"],
    }


# --------------------------------------------------------------------------- verdict (no action is taken)

# The whole rule, shown verbatim on the screen and in the reports:
#   "do_not_enable"       if any of: detection on the stream went down; the new rules release more fraud
#                         money than they intercept; their false-block rate is above max_fpr;
#   "enable_with_review"  otherwise, if any of: false-block money added > fraud money intercepted;
#                         detection of the new rules < min_detection; fewer than min_fraud_operations
#                         fraud operations in the stream (too little evidence);
#   "enable"              otherwise.
SHADOW_THRESHOLDS: Dict[str, float] = {
    "min_detection": 0.5,
    "max_fpr": 0.025,  # same as the evolution guardrail max_fpr
    "min_fraud_operations": 10,
}
BLOCKING_CHECKS = ("no_detection_drop", "fraud_not_released", "fpr_within_limit")
REVIEW_CHECKS = ("false_blocks_not_above_intercepted", "detection_at_least_min", "enough_fraud")


def shadow_verdict(s: Dict[str, Any], thresholds: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    th = {**SHADOW_THRESHOLDS, **(thresholds or {})}
    old_r, new_r = s["old"]["recall"], s["new"]["recall"]
    new_fpr = s["new"]["false_positive_rate"]
    checks = [
        {
            "key": "no_detection_drop",
            "passed": old_r is not None and new_r is not None and new_r >= old_r - 1e-9,
            "value": new_r,
            "limit": old_r,
        },
        {
            "key": "fraud_not_released",
            "passed": s["released_fraud_amount"] <= s["intercepted_fraud_amount"],
            "value": s["released_fraud_amount"],
            "limit": s["intercepted_fraud_amount"],
        },
        {
            "key": "fpr_within_limit",
            "passed": new_fpr is not None and new_fpr <= th["max_fpr"],
            "value": new_fpr,
            "limit": th["max_fpr"],
        },
        {
            "key": "false_blocks_not_above_intercepted",
            "passed": s["added_false_block_amount"] <= s["intercepted_fraud_amount"],
            "value": s["added_false_block_amount"],
            "limit": s["intercepted_fraud_amount"],
        },
        {
            "key": "detection_at_least_min",
            "passed": new_r is not None and new_r >= th["min_detection"],
            "value": new_r,
            "limit": th["min_detection"],
        },
        {
            "key": "enough_fraud",
            "passed": s["fraud_operations"] >= th["min_fraud_operations"],
            "value": s["fraud_operations"],
            "limit": th["min_fraud_operations"],
        },
    ]
    failed = [c["key"] for c in checks if not c["passed"]]
    if any(k in BLOCKING_CHECKS for k in failed):
        verdict = "do_not_enable"
    elif failed:
        verdict = "enable_with_review"
    else:
        verdict = "enable"
    return {"verdict": verdict, "failed": failed, "checks": checks, "thresholds": th, "action_taken": None}


# --------------------------------------------------------------------------- persistence


def run_shadow(
    db: "Session",
    evo_run: "EvolutionRun",
    stream_seed: Optional[int] = None,
    transaction_count: int = 1000,
) -> "ShadowRun":
    """Read-only for the rules: loads both configurations, never writes to them, stores only the run."""
    import time

    from ..models import Dataset, DefenseConfiguration, Experiment, ShadowRun

    t0 = time.perf_counter()
    cur = db.query(DefenseConfiguration).filter(DefenseConfiguration.id == evo_run.baseline_config_id).first()
    new = db.query(DefenseConfiguration).filter(DefenseConfiguration.id == evo_run.candidate_config_id).first()
    if cur is None or new is None:
        raise ValueError("both the current and the new rules are needed")
    base_exp = db.query(Experiment).filter(Experiment.id == evo_run.baseline_experiment_id).first()
    ds = db.query(Dataset).filter(Dataset.id == base_exp.dataset_id).first() if base_exp else None
    source_seed = int(ds.seed) if ds else 42
    seed = int(stream_seed) if stream_seed is not None else source_seed + DEFAULT_STREAM_SEED_OFFSET
    customers = 100 if transaction_count >= 500 else max(20, transaction_count // 10)
    stream, cust, truth = build_stream(seed, transaction_count=transaction_count, customer_count=customers)

    def cfg(c: Any) -> Dict[str, Any]:
        return {"rules_config": c.rules_config_json, "decision_threshold": c.decision_threshold, "risk_levels": c.risk_levels_json}

    ops = run_shadow_decisions(stream, cust, truth, cfg(cur), cfg(new))
    summary = summarize_decisions(ops)
    verdict = shadow_verdict(summary)
    run = ShadowRun(
        evolution_run_id=evo_run.id,
        current_config_id=cur.id,
        new_config_id=new.id,
        current_label=cur.version,
        new_label=new.version,
        step3_verdict=evo_run.verdict,
        verdict=verdict["verdict"],
        stream_json={
            "kind": "synthetic_new_dataset",
            "seed": seed,
            "source_dataset_id": ds.id if ds else None,
            "source_seed": source_seed,
            "transaction_count": len(ops),
            "customer_count": len(cust),
            "fraud_operations": summary["fraud_operations"],
            "risk_ratio": 0.05,
        },
        summary_json=summary,
        verdict_json=verdict,
        decisions_json=ops,
        duration_ms=int((time.perf_counter() - t0) * 1000),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def shadow_to_dict(run: "ShadowRun", include_decisions: bool = True) -> Dict[str, Any]:
    out = {
        "id": run.id,
        "evolution_run_id": run.evolution_run_id,
        "current_config_id": run.current_config_id,
        "new_config_id": run.new_config_id,
        "current_label": run.current_label,
        "new_label": run.new_label,
        "step3_verdict": run.step3_verdict,
        "verdict": run.verdict,
        "stream": run.stream_json,
        "summary": run.summary_json,
        "verdict_detail": run.verdict_json,
        "duration_ms": run.duration_ms,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }
    if include_decisions:
        out["decisions"] = run.decisions_json
    return out
