"""Tests for scripts/import_paysim.py: field mapping, split procedure, leakage safety, and engine compatibility."""

from pathlib import Path
import importlib.util
import sys

import numpy as np
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database import Base, apply_safe_migrations  # noqa: E402
from app.models import DefenseConfiguration, SyntheticTransaction  # noqa: E402
from app.services.defense_engine import get_default_config_payload  # noqa: E402
from app.services.experiment_runner import run_experiment_pipeline  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "import_paysim", BACKEND_ROOT.parent / "scripts" / "import_paysim.py"
)
import_paysim = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(import_paysim)


def _fake_paysim(n: int = 600, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    types = rng.choice(["PAYMENT", "TRANSFER", "CASH_OUT", "CASH_IN", "DEBIT"], size=n)
    fraud = np.zeros(n, dtype=int)
    fraud_idx = np.where(np.isin(types, ["TRANSFER", "CASH_OUT"]))[0][:30]
    fraud[fraud_idx] = 1
    amount = rng.lognormal(11, 1, size=n).round(2)
    return pd.DataFrame(
        {
            "step": np.sort(rng.integers(1, 48, size=n)),
            "type": types,
            "amount": amount,
            # Customer C0 repeats so causal history / new-recipient logic is exercised.
            "nameOrig": ["C0" if i % 50 == 0 else f"C{i}" for i in range(n)],
            "oldbalanceOrg": amount,
            "newbalanceOrig": 0.0,
            "nameDest": [f"M{i % 7}" for i in range(n)],
            "oldbalanceDest": 0.0,
            "newbalanceDest": 0.0,
            "isFraud": fraud,
            "isFlaggedFraud": 0,
        }
    )


def test_paysim_mapping_and_splits():
    df = _fake_paysim()
    customers, txs, summary = import_paysim.build_records(df, seed=1)

    assert summary["transaction_count"] == len(df)
    assert summary["actual_risk_count"] == int(df["isFraud"].sum())
    assert {t["transaction_type"] for t in txs} <= set(import_paysim.TYPE_MAP.values())
    assert all(t["scenario_type"].startswith("paysim_") for t in txs)

    # Same 20/40/40 procedure as simulator.py, stratified per (type, label)
    counts = summary["split_counts"]
    assert set(counts) == {"calibration", "validation", "evaluation"}
    assert 0.15 <= counts["calibration"] / len(txs) <= 0.25
    for split in ("validation", "evaluation"):
        assert sum(t["ground_truth_label"] for t in txs if t["split_name"] == split) > 0

    # Chronological order and causal derived features
    assert [t["timestamp"] for t in txs] == sorted(t["timestamp"] for t in txs)
    c0 = [t for t in txs if t["customer_code"] == "C0"]
    assert c0[0]["is_new_recipient"] is True
    assert c0[0]["transaction_frequency"] == 1.0

    # Customer profiles carry no label information
    for c in customers:
        assert "ground_truth_label" not in c and "isFraud" not in c
        assert c["typical_amount_max_kzt"] >= c["typical_amount_min_kzt"]


def test_paysim_split_is_deterministic():
    df = _fake_paysim()
    _, a, _ = import_paysim.build_records(df, seed=3)
    _, b, _ = import_paysim.build_records(df, seed=3)
    assert [t["split_name"] for t in a] == [t["split_name"] for t in b]


def test_paysim_persist_and_run_baseline(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'paysim.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    apply_safe_migrations(engine)
    Session = sessionmaker(bind=engine, future=True)
    db = Session()
    try:
        cfg = DefenseConfiguration(**get_default_config_payload())
        db.add(cfg)
        db.commit()

        customers, txs, summary = import_paysim.build_records(_fake_paysim(), seed=5)
        ds = import_paysim.persist(db, customers, txs, summary, name="t", description="", seed=5)

        # Negative seed keeps the dataset out of the UI's (transaction_count, seed) reuse lookup.
        assert ds.seed < 0
        assert db.query(SyntheticTransaction).filter_by(dataset_id=ds.id).count() == len(txs)

        exp = run_experiment_pipeline(db, ds, cfg, name="paysim baseline", split_name="evaluation")
        m = exp.metrics_json
        assert m["total_transactions"] == summary["split_counts"]["evaluation"]
        assert m["true_positives"] + m["false_negatives"] == sum(
            t["ground_truth_label"] for t in txs if t["split_name"] == "evaluation"
        )
    finally:
        db.close()
        engine.dispose()
