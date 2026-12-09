"""Competition Demo Mode service: one-click reproducible seed=42 walkthrough and non-destructive reset."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict

from sqlalchemy.orm import Session

from ..models import (
    AntifraudEngine,
    ArmsRace,
    ShadowRun,
    BenchmarkRun,
    Dataset,
    DefenseConfiguration,
    EngineComparison,
    EvolutionRun,
    Experiment,
    ExperimentResult,
    ExternalEvolutionRun,
    Recommendation,
    SyntheticTransaction,
    VirtualCustomer,
)
from .defense_engine import get_default_config_payload
from .defense_evolution import analyze_for_evolution, validate_and_evaluate_evolution
from .experiment_runner import run_experiment_pipeline
from .external_testing import BUILTIN_ENGINES
from .simulator import SCENARIO_CATALOG, generate_synthetic_dataset

DEMO_PREFIX = "[Demo]"


def launch_competition_demo(db: Session, seed: int = 42) -> Dict[str, Any]:
    """
    Execute the full reproducible 3-minute jury demonstration pipeline on real synthetic data:
    1. Generate 1,000 synthetic transactions (seed=42, 100 customers, 5% risk).
    2. Evaluate Baseline Defense v1.0.
    3. Run Defense Evolution 2.0 (weakness diagnosis, Candidates A/B/C/D generation, single-rule ablation).
    4. Validate and evaluate chosen candidate on held-out evaluation split.
    """
    # Ensure baseline config exists
    baseline_cfg = (
        db.query(DefenseConfiguration)
        .filter(DefenseConfiguration.is_baseline.is_(True))
        .order_by(DefenseConfiguration.id.asc())
        .first()
    )
    if not baseline_cfg:
        baseline_cfg = DefenseConfiguration(**get_default_config_payload())
        db.add(baseline_cfg)
        db.commit()
        db.refresh(baseline_cfg)

    scenarios = [s["key"] for s in SCENARIO_CATALOG]
    customers, transactions = generate_synthetic_dataset(
        transaction_count=1000,
        customer_count=100,
        risk_ratio=0.05,
        scenarios=scenarios,
        seed=seed,
    )

    split_counts = dict(Counter(t.split_name for t in transactions))
    actual_risk_count = sum(t.ground_truth_label for t in transactions)

    dataset = Dataset(
        name=f"{DEMO_PREFIX} BCC Jury Synthetic Bank (1,000 tx · seed={seed})",
        description="Synthetic competition demonstration dataset generated with fixed seed for reproducible verification.",
        seed=seed,
        transaction_count=len(transactions),
        customer_count=len(customers),
        risk_ratio=0.05,
        actual_risk_count=actual_risk_count,
        scenarios_json=scenarios,
        split_counts_json=split_counts,
    )
    db.add(dataset)
    db.flush()

    db.bulk_save_objects(
        [
            VirtualCustomer(
                dataset_id=dataset.id,
                customer_code=c.customer_code,
                customer_type=c.customer_type,
                activity_category=c.activity_category,
                customer_segment=c.customer_segment,
                account_age_days=c.account_age_days,
                typical_amount_min_kzt=c.typical_amount_min_kzt,
                typical_amount_max_kzt=c.typical_amount_max_kzt,
                avg_amount_kzt=c.avg_amount_kzt,
                std_amount_kzt=c.std_amount_kzt,
                avg_tx_frequency_per_day=c.avg_tx_frequency_per_day,
                known_recipients_json=c.known_recipients_json,
            )
            for c in customers
        ]
    )
    db.bulk_save_objects(
        [
            SyntheticTransaction(
                dataset_id=dataset.id,
                transaction_code=t.transaction_code,
                customer_code=t.customer_code,
                recipient_code=t.recipient_code,
                amount_kzt=t.amount_kzt,
                timestamp=t.timestamp,
                transaction_type=t.transaction_type,
                channel=t.channel,
                is_new_recipient=t.is_new_recipient,
                customer_segment=t.customer_segment,
                transaction_frequency=t.transaction_frequency,
                scenario_type=t.scenario_type,
                split_name=t.split_name,
                ground_truth_label=t.ground_truth_label,
                metadata_json=t.metadata_json,
            )
            for t in transactions
        ]
    )
    db.commit()
    db.refresh(dataset)

    baseline_exp = run_experiment_pipeline(
        db=db,
        dataset=dataset,
        defense_config=baseline_cfg,
        name=f"{DEMO_PREFIX} Baseline Stress Test ({baseline_cfg.version})",
        split_name="all",
        scenarios=scenarios,
    )

    evo_analyzed = analyze_for_evolution(db=db, baseline_experiment=baseline_exp)
    evo_completed = validate_and_evaluate_evolution(
        db=db,
        evo_run=evo_analyzed,
        candidate_name=f"{DEMO_PREFIX} Evolved Defense",
    )

    full_cand_exp_id = (evo_completed.comparison_json or {}).get("full_candidate_experiment_id")

    return {
        "status": "completed",
        "synthetic_disclaimer": "All demo profiles and transactions are 100% synthetic and computed live.",
        "dataset_id": dataset.id,
        "baseline_experiment_id": baseline_exp.id,
        "candidate_experiment_id": full_cand_exp_id or evo_completed.final_candidate_experiment_id,
        "evolution_run_id": evo_completed.id,
        "candidate_config_id": evo_completed.candidate_config_id,
        "verdict": evo_completed.verdict,
        "tradeoff_assessment": evo_completed.tradeoff_assessment,
        "baseline_metrics": baseline_exp.metrics_json,
        "evaluation_comparison": (evo_completed.comparison_json or {}).get("evaluation_split"),
    }


def reset_competition_demo(db: Session) -> Dict[str, Any]:
    """
    Reset the laboratory to a clean state, as on first launch: delete every check (experiments,
    transaction-level results, recommendations), internal and external evolution runs, arms races, shadow runs, benchmarks,
    engine comparisons, datasets with their customers and transactions, and every defense version
    except the baseline Defense v1.0. Antifraud engines stay registered; built-in ones get their
    default profile back.

    Deletes run child-first so they succeed with SQLite foreign keys enforced.
    """
    baseline = (
        db.query(DefenseConfiguration)
        .filter(DefenseConfiguration.is_baseline.is_(True))
        .order_by(DefenseConfiguration.id.asc())
        .first()
    )

    removed: Dict[str, int] = {}
    for key, model in (
        ("arms_races", ArmsRace),
        ("shadow_runs", ShadowRun),
        ("engine_comparisons", EngineComparison),
        ("external_evolutions", ExternalEvolutionRun),
        ("evolutions", EvolutionRun),
        ("benchmarks", BenchmarkRun),
        ("recommendations", Recommendation),
        ("experiment_results", ExperimentResult),
        ("experiments", Experiment),
        ("transactions", SyntheticTransaction),
        ("customers", VirtualCustomer),
        ("datasets", Dataset),
    ):
        removed[key] = db.query(model).delete(synchronize_session=False)

    other_configs = db.query(DefenseConfiguration)
    if baseline is not None:
        other_configs = other_configs.filter(DefenseConfiguration.id != baseline.id)
    removed["defense_versions"] = other_configs.delete(synchronize_session=False)
    if baseline is None:
        db.add(DefenseConfiguration(**get_default_config_payload()))

    default_profiles = {spec["code"]: spec.get("active_profile", "baseline") for spec in BUILTIN_ENGINES}
    for engine in db.query(AntifraudEngine).all():
        if engine.code in default_profiles:
            engine.active_profile = default_profiles[engine.code]

    db.commit()
    return {
        "status": "reset_completed",
        "removed": removed,
        "remaining_defense_versions": [c.version for c in db.query(DefenseConfiguration).all()],
    }
