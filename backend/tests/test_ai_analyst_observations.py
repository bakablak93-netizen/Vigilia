"""AI analyst explanations must report observations measured on the experiment, never hardcoded ranges."""

from pathlib import Path
import re
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.ai_analyst import analyze_experiment_deterministic  # noqa: E402
from app.services.defense_engine import DEFAULT_RULES_CONFIG  # noqa: E402

HARDCODED = ["3.2x–4.7x", "1.6x–2.2x", "6–15 minutes", "3-5 staggered", "3-step rapid", "within 15 minutes"]


def _scenario(name: str, fn: int, total_risk: int) -> dict:
    tp = total_risk - fn
    return {
        "scenario_type": name,
        "actual_risk_events": total_risk,
        "false_negatives": fn,
        "false_positives": 0,
        "recall": tp / total_risk,
        "false_negative_rate": fn / total_risk,
        "false_positive_rate": 0.0,
        "precision": 1.0,
    }


def _fn(code: str, scenario: str, rule: str, value, unit: str, with_trace: bool = True) -> dict:
    row = {
        "transaction_code": code,
        "scenario_type": scenario,
        "risk_score": 20.0,
        "predicted_label": 0,
        "ground_truth_label": 1,
        "triggered_rules_json": [],
    }
    if with_trace:
        row["decision_trace_json"] = {
            "rules": [{"rule_name": rule, "triggered": False, "actual_value": value, "metric_unit": unit}]
        }
    return row


def _run(results, scenarios):
    return analyze_experiment_deterministic(
        metrics={"false_positive_rate": 0.0, "recall": 0.5},
        scenario_metrics=scenarios,
        rule_impact=[],
        results=results,
        rules_config={k: dict(v) for k, v in DEFAULT_RULES_CONFIG.items()},
        decision_threshold=55.0,
    )


def _explanation(out, rule):
    return next(r["explanation"] for r in out["recommendations"] if r["target_rule"] == rule)


def test_explanations_use_measured_ranges():
    results = [
        _fn("T1", "unusual_amount", "unusual_amount", 3.04, "x_max"),
        _fn("T2", "unusual_amount", "unusual_amount", 4.11, "x_max"),
        _fn("T3", "duplicate_payment", "duplicate_payment", 7.5, "min"),
        _fn("T4", "duplicate_payment", "duplicate_payment", 9.3, "min"),
        _fn("T5", "suspicious_sequence", "suspicious_sequence", 2, "tx/15m"),
        _fn("T6", "structuring_smurfing", "structuring_smurfing", 3, "slices"),
    ]
    out = _run(
        results,
        [
            _scenario("unusual_amount", 2, 4),
            _scenario("duplicate_payment", 2, 4),
            _scenario("suspicious_sequence", 1, 4),
            _scenario("structuring_smurfing", 1, 4),
        ],
    )
    assert "3.0–4.1x" in _explanation(out, "unusual_amount")
    assert "7.5–9.3 min" in _explanation(out, "duplicate_payment")
    assert "had 2 operations" in _explanation(out, "suspicious_sequence")
    assert "had 3 slices" in _explanation(out, "structuring_smurfing")
    text = " ".join(r["explanation"] + " " + r["expected_impact"] + " " + r["title"] for r in out["recommendations"])
    for phrase in HARDCODED:
        assert phrase not in text


def test_no_observation_without_traces():
    results = [_fn("T1", "unusual_amount", "unusual_amount", 3.0, "x_max", with_trace=False)]
    out = _run(results, [_scenario("unusual_amount", 1, 4)])
    expl = _explanation(out, "unusual_amount")
    assert "ratios of" not in expl
    assert not re.search(r"\d+(\.\d+)?x?–\d", expl)


def test_demo_observations_match_stored_traces(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base, apply_safe_migrations
    from app.models import Dataset, DefenseConfiguration, ExperimentResult, SyntheticTransaction, VirtualCustomer
    from app.services.defense_engine import get_default_config_payload
    from app.services.experiment_runner import run_experiment_pipeline
    from app.services.simulator import generate_synthetic_dataset

    engine = create_engine(f"sqlite:///{tmp_path / 'obs.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    apply_safe_migrations(engine)
    db = sessionmaker(bind=engine, future=True)()
    try:
        cfg = DefenseConfiguration(**get_default_config_payload())
        db.add(cfg)
        customers, txs = generate_synthetic_dataset(
            transaction_count=1000, customer_count=100, risk_ratio=0.05, seed=42
        )
        ds = Dataset(
            name="obs", seed=42, transaction_count=len(txs), customer_count=len(customers), risk_ratio=0.05,
            actual_risk_count=sum(t.ground_truth_label for t in txs),
            scenarios_json=sorted({t.scenario_type for t in txs}), split_counts_json={},
        )
        db.add(ds)
        db.flush()
        db.add_all([VirtualCustomer(dataset_id=ds.id, **c.__dict__) for c in customers])
        db.add_all([SyntheticTransaction(dataset_id=ds.id, **t.__dict__) for t in txs])
        db.commit()

        exp = run_experiment_pipeline(db, ds, cfg, name="obs", split_name="validation")
        rows = db.query(ExperimentResult).filter_by(experiment_id=exp.id).all()
        out = analyze_experiment_deterministic(
            metrics=exp.metrics_json,
            scenario_metrics=exp.scenario_metrics_json,
            rule_impact=exp.rule_impact_json,
            results=[
                {
                    "transaction_code": r.transaction_code,
                    "scenario_type": r.scenario_type,
                    "risk_score": r.risk_score,
                    "predicted_label": r.predicted_label,
                    "ground_truth_label": r.ground_truth_label,
                    "triggered_rules_json": r.triggered_rules_json,
                    "decision_trace_json": r.decision_trace_json,
                }
                for r in rows
            ],
            rules_config=cfg.rules_config_json,
            decision_threshold=cfg.decision_threshold,
        )
        ua = next((r for r in out["recommendations"] if r["target_rule"] == "unusual_amount"), None)
        assert ua is not None, "seed-42 validation split is expected to have unusual-amount misses"
        if ua is not None:
            ratios = [
                rt["actual_value"]
                for r in rows
                if r.scenario_type == "unusual_amount" and r.ground_truth_label == 1 and r.predicted_label == 0
                for rt in r.decision_trace_json.get("rules", [])
                if rt["rule_name"] == "unusual_amount" and not rt["triggered"] and rt["metric_unit"] == "x_max"
            ]
            m = re.search(r"ratios of ([\d.]+)(?:–([\d.]+))?x", ua["explanation"])
            assert m, ua["explanation"]
            lo = float(m.group(1))
            hi = float(m.group(2) or m.group(1))
            assert abs(lo - min(ratios)) < 0.051 and abs(hi - max(ratios)) < 0.051
        text = " ".join(r["explanation"] + " " + r["expected_impact"] for r in out["recommendations"])
        for phrase in HARDCODED:
            assert phrase not in text
    finally:
        db.close()
        engine.dispose()


def _ato_fn(code: str, dev_age_min: float) -> dict:
    return {
        "transaction_code": code,
        "scenario_type": "account_takeover_ato",
        "risk_score": 20.0,
        "predicted_label": 0,
        "ground_truth_label": 1,
        "triggered_rules_json": [],
        "decision_trace_json": {
            "rules": [
                {
                    "rule_name": "account_takeover_ato",
                    "triggered": False,
                    "actual_value": 3,
                    "metric_unit": "signals",
                    "detail": f"dev_age={dev_age_min:.0f}m/win=10m",
                }
            ]
        },
    }


def _rec(out, rule):
    return next(r for r in out["recommendations"] if r["target_rule"] == rule)


def test_windows_are_fitted_to_measured_misses_with_shift_margin():
    results = [
        _fn("D1", "duplicate_payment", "duplicate_payment", 10.0, "min"),
        _fn("D2", "duplicate_payment", "duplicate_payment", 18.0, "min"),
        _ato_fn("A1", 12.0),
        _ato_fn("A2", 33.0),
    ]
    out = _run(results, [_scenario("duplicate_payment", 2, 4), _scenario("account_takeover_ato", 2, 4)])

    dp = _rec(out, "duplicate_payment")
    # ceil(18 * 1.15) + 1 = 22: covers the slowest missed retry plus the ±15% stress-test timing shift.
    assert dp["proposed_changes_json"]["window_minutes"]["new"] == 22
    assert dp["param_basis"]["window_minutes"] == "measured"

    ato = _rec(out, "account_takeover_ato")
    assert ato["proposed_changes_json"]["window_minutes"]["new"] == 39  # ceil(33 * 1.15) + 1, above the 30-min step
    assert ato["param_basis"]["window_minutes"] == "measured"
    assert ato["param_basis"]["context_amount_ratio"] == "fixed_step"


def test_windows_never_shrink_and_respect_caps():
    out = _run(
        [_fn("D1", "duplicate_payment", "duplicate_payment", 200.0, "min")],
        [_scenario("duplicate_payment", 1, 4)],
    )
    assert _rec(out, "duplicate_payment")["proposed_changes_json"]["window_minutes"]["new"] == 30  # cap

    out = _run(
        [_fn("D1", "duplicate_payment", "duplicate_payment", 1.0, "min")],
        [_scenario("duplicate_payment", 1, 4)],
    )
    dp = _rec(out, "duplicate_payment")
    # The measured window (3) is below the previous fixed step, so the step (15) is kept.
    assert dp["proposed_changes_json"]["window_minutes"]["new"] == 15
    assert dp["param_basis"]["window_minutes"] == "fixed_step"


def test_measured_window_never_narrower_than_previous_fixed_step():
    """Data may only widen a window: misses within the previous step keep the step (duplicates 15, ATO 30)."""
    results = [
        _fn("D1", "duplicate_payment", "duplicate_payment", 4.0, "min"),
        _fn("D2", "duplicate_payment", "duplicate_payment", 9.0, "min"),  # ceil(9 * 1.15) + 1 = 12 < 15
        _ato_fn("A1", 5.0),
        _ato_fn("A2", 12.0),  # ceil(12 * 1.15) + 1 = 15 < 30
    ]
    out = _run(results, [_scenario("duplicate_payment", 2, 4), _scenario("account_takeover_ato", 2, 4)])

    dp = _rec(out, "duplicate_payment")
    assert dp["proposed_changes_json"]["window_minutes"]["new"] == 15
    assert dp["param_basis"]["window_minutes"] == "fixed_step"

    ato = _rec(out, "account_takeover_ato")
    assert ato["proposed_changes_json"]["window_minutes"]["new"] == 30
    assert ato["param_basis"]["window_minutes"] == "fixed_step"

    # ATO cap stays at 60 when the data asks for more.
    out = _run([_ato_fn("A3", 90.0)], [_scenario("account_takeover_ato", 1, 4)])
    assert _rec(out, "account_takeover_ato")["proposed_changes_json"]["window_minutes"]["new"] == 60


def test_falls_back_to_fixed_step_without_traces():
    row = _fn("D1", "duplicate_payment", "duplicate_payment", 18.0, "min", with_trace=False)
    out = _run([row], [_scenario("duplicate_payment", 1, 4)])
    dp = _rec(out, "duplicate_payment")
    assert dp["proposed_changes_json"]["window_minutes"]["new"] == 15  # previous fixed step from 5 min
    assert dp["param_basis"]["window_minutes"] == "fixed_step"
