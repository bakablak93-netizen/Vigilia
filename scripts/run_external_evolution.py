"""
Run the baseline Defense configuration and the full Defense Evolution workflow on an existing dataset
(intended for imported external datasets such as PaySim) and print before/after metrics.

Uses the same service functions the API uses (run_experiment_pipeline, analyze_for_evolution,
validate_and_evaluate_evolution); nothing is re-implemented.

Usage:
  python scripts/run_external_evolution.py --dataset-id N [--db-url sqlite:///path.db] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"

KEYS = ["precision", "recall", "f1_score", "false_positive_rate",
        "true_positives", "false_positives", "false_negatives", "true_negatives"]


def _fmt(m):
    return (f"P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1_score']:.3f} "
            f"FPR={m['false_positive_rate']:.4f} TP={m['true_positives']} FP={m['false_positives']} "
            f"FN={m['false_negatives']} TN={m['true_negatives']}")


def _naive_baselines(db, dataset_id):
    """Label-free reference rules on the evaluation split, to give the metrics context."""
    from app.models import SyntheticTransaction

    rows = (db.query(SyntheticTransaction)
            .filter(SyntheticTransaction.dataset_id == dataset_id,
                    SyntheticTransaction.split_name == "evaluation").all())

    def score(pred):
        tp = sum(1 for r in rows if pred(r) and r.ground_truth_label == 1)
        fp = sum(1 for r in rows if pred(r) and r.ground_truth_label == 0)
        fn = sum(1 for r in rows if not pred(r) and r.ground_truth_label == 1)
        tn = len(rows) - tp - fp - fn
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        return {"precision": p, "recall": r, "f1_score": 2 * p * r / (p + r) if p + r else 0.0,
                "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
                "true_positives": tp, "false_positives": fp, "false_negatives": fn, "true_negatives": tn}

    out = {"flag_all": score(lambda r: True)}
    if rows and (rows[0].metadata_json or {}).get("source") == "paysim":
        out["paysim_isFlaggedFraud"] = score(
            lambda r: (r.metadata_json or {}).get("paysim_is_flagged_fraud") == 1)
        out["all_transfer_and_cash_out"] = score(
            lambda r: r.transaction_type in ("p2p_transfer", "cash_out"))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-id", type=int, required=True)
    parser.add_argument("--db-url", default=None)
    parser.add_argument("--json", type=Path, default=None, help="write full results here")
    args = parser.parse_args(argv)

    if args.db_url:
        os.environ["VIGILIA_DATABASE_URL"] = args.db_url
    sys.path.insert(0, str(BACKEND_ROOT))
    from app.database import SessionLocal, init_db
    from app.main import seed_default_defense_config
    from app.models import Dataset, DefenseConfiguration
    from app.services.defense_evolution import analyze_for_evolution, validate_and_evaluate_evolution
    from app.services.experiment_runner import run_experiment_pipeline

    init_db()
    seed_default_defense_config()
    db = SessionLocal()
    try:
        ds = db.query(Dataset).filter(Dataset.id == args.dataset_id).first()
        if not ds:
            raise SystemExit(f"dataset {args.dataset_id} not found")
        base_cfg = db.query(DefenseConfiguration).filter(DefenseConfiguration.is_baseline.is_(True)).first()

        print(f"Dataset #{ds.id}: {ds.name}  ({ds.transaction_count} tx, {ds.actual_risk_count} fraud)")
        print(f"Baseline config: {base_cfg.version} (threshold {base_cfg.decision_threshold})")

        base_exp = run_experiment_pipeline(db, ds, base_cfg, name=f"[External] Baseline {base_cfg.version}",
                                           split_name="all")
        print(f"\nBaseline, all splits:   {_fmt(base_exp.metrics_json)}")

        evo = analyze_for_evolution(db, base_exp)
        print(f"\nEvolution #{evo.id}: weaknesses={len(evo.weaknesses_json)} "
              f"recommendations={len(evo.recommendations_json)} selected candidate={evo.selected_candidate_key}")
        for rec in evo.recommendations_json:
            print(f"  - [{rec['target_rule']}] {rec['title']}: {rec['proposed_changes_json']}")
        for c in evo.candidates_json:
            print(f"  cand {c['key']} ({c['changed_params_count']} params) validation: {_fmt(c['validation_metrics'])}"
                  f"  verdict={c['validation_verdict']}")

        evo = validate_and_evaluate_evolution(db, evo)
        cmp_ = evo.comparison_json
        print("\n=== Held-out EVALUATION split (never used for tuning) ===")
        print(f"before ({cmp_['baseline_version']}): {_fmt(cmp_['evaluation_split']['baseline'])}")
        print(f"after  ({cmp_['candidate_version']}): {_fmt(cmp_['evaluation_split']['candidate'])}")
        print("=== Validation split ===")
        print(f"before: {_fmt(cmp_['validation_split']['baseline'])}")
        print(f"after:  {_fmt(cmp_['validation_split']['candidate'])}")
        print(f"\nVerdict: {evo.verdict}\n{evo.tradeoff_assessment}")
        print("Changed params:", [(d['rule'], d['param'], d['old_value'], d['new_value'])
                                  for d in evo.changed_params_json])

        naive = _naive_baselines(db, ds.id)
        print("\n=== Label-free reference rules, evaluation split ===")
        for k, m in naive.items():
            print(f"{k:28s} {_fmt(m)}")

        print("\n=== Per-scenario recall/FPR, evaluation split (before -> after) ===")
        for s in cmp_.get("scenario_comparison", []):
            print(f"  {s.get('scenario_type')}: {json.dumps({k: v for k, v in s.items() if k != 'scenario_type'}, default=str)[:300]}")

        if args.json:
            args.json.write_text(json.dumps({
                "dataset": {"id": ds.id, "name": ds.name, "transactions": ds.transaction_count,
                            "fraud": ds.actual_risk_count},
                "baseline_all": base_exp.metrics_json,
                "evolution_id": evo.id,
                "verdict": evo.verdict,
                "recommendations": evo.recommendations_json,
                "candidates": [{k: c[k] for k in ("key", "changed_params_count", "validation_metrics",
                                                  "validation_verdict")} for c in evo.candidates_json],
                "validation_split": cmp_["validation_split"],
                "evaluation_split": cmp_["evaluation_split"],
                "changed_params": evo.changed_params_json,
                "reference_rules_evaluation": naive,
            }, indent=2, default=str))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
