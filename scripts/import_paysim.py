"""
Import the public PaySim mobile-money fraud dataset into the VIGILIA database as a Dataset.

PaySim (Lopez-Rojas et al., 2016) is itself a *simulated* dataset, calibrated on one month of
real mobile-money logs. It is an external, independently generated benchmark, not real bank data.

Source formats accepted (columns are identical):
  * Kaggle CSV:  PS_20174392719_1491204439457_log.csv  (ealaxi/paysim1)
  * Parquet:     financial_txns.parquet (HF mirror purulalwani/Synthetic-Financial-Datasets-For-Fraud-Detection;
                 needs `pip install pyarrow`)

What this script does NOT do: it does not touch simulator.py or the generation logic. It only
writes new rows (Dataset / VirtualCustomer / SyntheticTransaction) using the existing ORM models.

Field mapping (PaySim -> VIGILIA)
  step (hour 1..743)        -> timestamp = 2026-01-01 00:00 UTC + step hours (hour of day = step % 24)
  type                      -> transaction_type  TRANSFER->p2p_transfer, PAYMENT->merchant_payment,
                                                 CASH_OUT->cash_out, CASH_IN->cash_in, DEBIT->debit
  type                      -> scenario_type     "paysim_<type>"   (only used for per-segment reporting)
  amount                    -> amount_kzt        (unit is PaySim's local currency; NOT converted)
  nameOrig                  -> customer_code
  nameDest                  -> recipient_code
  (derived, causal)         -> is_new_recipient: first time this customer pays this recipient
  (derived, causal)         -> transaction_frequency: customer's tx count in prior 24h + 1
  isFraud                   -> ground_truth_label (never shown to the Defense Engine)
  constant                  -> channel = "mobile_app" (PaySim is a mobile-money service)
  old/new balances,
  isFlaggedFraud            -> metadata_json only (the Defense Engine never sees metadata_json)

Customer profiles: PaySim customers almost never repeat (≈1 transaction per nameOrig), so a
per-customer baseline cannot be estimated. Each customer gets the population profile of the
transaction type of its first transaction, computed ONLY on the calibration split
(p05 / p95 / mean / std of amount). Labels are not used to build profiles.

Splits: same procedure as simulator.py — seeded shuffle inside each (scenario_type, label)
bucket, then the same 10-slot STRATA_CYCLE (20% calibration / 40% validation / 40% evaluation).

Usage:
  python scripts/import_paysim.py --input PATH [--sample-size 100000] [--seed 42]
                                  [--db-url sqlite:///path.db]
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"

PAYSIM_COLUMNS = [
    "step", "type", "amount", "nameOrig", "oldbalanceOrg", "newbalanceOrig",
    "nameDest", "oldbalanceDest", "newbalanceDest", "isFraud", "isFlaggedFraud",
]

TYPE_MAP = {
    "TRANSFER": "p2p_transfer",
    "PAYMENT": "merchant_payment",
    "CASH_OUT": "cash_out",
    "CASH_IN": "cash_in",
    "DEBIT": "debit",
}

# Copied verbatim from simulator.generate_synthetic_dataset (kept local so the generator is untouched).
STRATA_CYCLE = [
    "validation", "evaluation", "calibration", "validation", "evaluation",
    "validation", "evaluation", "calibration", "validation", "evaluation",
]

BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)
SOURCE_TAG = "paysim"
NAME_PREFIX = "[EXTERNAL] PaySim"


def load_paysim(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".parquet":
        df = pd.read_parquet(path, columns=PAYSIM_COLUMNS)
    else:
        df = pd.read_csv(path, usecols=PAYSIM_COLUMNS)
    missing = set(PAYSIM_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"Input is not PaySim-shaped, missing columns: {sorted(missing)}")
    return df


def sample_rows(df: pd.DataFrame, sample_size: int, seed: int) -> pd.DataFrame:
    """Uniform random sample: keeps PaySim's natural fraud rate (no oversampling)."""
    if sample_size and sample_size < len(df):
        df = df.sample(n=sample_size, random_state=seed)
    # Original row order inside an hour is the only intra-step ordering PaySim provides.
    return df.sort_index(kind="stable").reset_index(drop=True)


def assign_splits(df: pd.DataFrame, seed: int) -> pd.Series:
    """Stratified split identical in procedure to the simulator: per (scenario, label) bucket."""
    rng = np.random.default_rng(seed)
    splits = pd.Series(index=df.index, dtype=object)
    for _key, idx in df.groupby(["type", "isFraud"], sort=True).groups.items():
        order = np.array(list(idx))
        rng.shuffle(order)
        for pos, row_idx in enumerate(order):
            splits.at[row_idx] = STRATA_CYCLE[pos % len(STRATA_CYCLE)]
    return splits


def build_records(df: pd.DataFrame, seed: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Map a PaySim frame into VIGILIA customer and transaction dicts (no DB access)."""
    df = df.copy()
    df["split_name"] = assign_splits(df, seed)
    df["timestamp"] = [BASE_TIME + timedelta(hours=int(s)) for s in df["step"]]
    df = df.sort_values(["timestamp"], kind="stable").reset_index(drop=True)

    # Calibration-only population profiles per PaySim type (labels are not used).
    calib = df[df["split_name"] == "calibration"]
    all_amounts = calib["amount"] if len(calib) else df["amount"]
    days = max(1.0, (df["step"].max() - df["step"].min() + 1) / 24.0)

    def profile(amounts: pd.Series) -> Dict[str, float]:
        if len(amounts) < 5:
            amounts = all_amounts
        return {
            "typical_amount_min_kzt": float(round(amounts.quantile(0.05), 2)),
            "typical_amount_max_kzt": float(round(max(amounts.quantile(0.95), 1.0), 2)),
            "avg_amount_kzt": float(round(amounts.mean(), 2)),
            "std_amount_kzt": float(round(max(amounts.std(ddof=0) if len(amounts) > 1 else 0.0, 1.0), 2)),
        }

    type_profiles = {t: profile(calib.loc[calib["type"] == t, "amount"]) for t in TYPE_MAP}
    calib_freq = (len(calib) / max(1, calib["nameOrig"].nunique())) / days if len(calib) else 1.0 / days

    customers: Dict[str, Dict[str, Any]] = {}
    transactions: List[Dict[str, Any]] = []
    history_times: Dict[str, List[datetime]] = defaultdict(list)
    seen_pairs: Dict[str, set] = defaultdict(set)

    for i, row in enumerate(df.itertuples(index=False), start=1):
        cust = row.nameOrig
        ts = row.timestamp
        if cust not in customers:
            customers[cust] = {
                "customer_code": cust,
                "customer_type": "individual",
                "activity_category": "mobile_money",
                "customer_segment": "paysim_mobile_money",
                # Unknown in PaySim; 365 is the Defense Engine's own neutral default.
                "account_age_days": 365,
                **type_profiles[row.type],
                "avg_tx_frequency_per_day": float(round(calib_freq, 4)),
                "known_recipients_json": [],
            }
        hist = history_times[cust]
        cutoff = ts - timedelta(hours=24)
        recent = sum(1 for t in hist if t >= cutoff)
        hist.append(ts)
        is_new = row.nameDest not in seen_pairs[cust]
        seen_pairs[cust].add(row.nameDest)

        transactions.append(
            {
                "transaction_code": f"PS-{i:07d}",
                "customer_code": cust,
                "recipient_code": row.nameDest,
                "amount_kzt": float(round(row.amount, 2)),
                "timestamp": ts,
                "transaction_type": TYPE_MAP[row.type],
                "channel": "mobile_app",
                "is_new_recipient": bool(is_new),
                "customer_segment": "paysim_mobile_money",
                "transaction_frequency": float(recent + 1),
                "scenario_type": f"{SOURCE_TAG}_{row.type.lower()}",
                "split_name": row.split_name,
                "ground_truth_label": int(row.isFraud),
                "metadata_json": {
                    "source": SOURCE_TAG,
                    "paysim_step": int(row.step),
                    "paysim_type": row.type,
                    "oldbalance_orig": float(row.oldbalanceOrg),
                    "newbalance_orig": float(row.newbalanceOrig),
                    "oldbalance_dest": float(row.oldbalanceDest),
                    "newbalance_dest": float(row.newbalanceDest),
                    "paysim_is_flagged_fraud": int(row.isFlaggedFraud),
                },
            }
        )

    split_counts: Dict[str, int] = defaultdict(int)
    for t in transactions:
        split_counts[t["split_name"]] += 1
    summary = {
        "transaction_count": len(transactions),
        "customer_count": len(customers),
        "actual_risk_count": int(df["isFraud"].sum()),
        "risk_ratio": float(df["isFraud"].mean()) if len(df) else 0.0,
        "scenarios": sorted({t["scenario_type"] for t in transactions}),
        "split_counts": dict(split_counts),
        "type_profiles": type_profiles,
    }
    return list(customers.values()), transactions, summary


def persist(db, customers, transactions, summary, *, name: str, description: str, seed: int):
    from app.models import Dataset, SyntheticTransaction, VirtualCustomer

    dataset = Dataset(
        name=name,
        description=description,
        # Negative seed: the UI reuses datasets by (transaction_count, seed) and only uses
        # non-negative seeds, so an imported dataset can never be picked up by the demo flow.
        seed=-(abs(int(seed)) + 1),
        transaction_count=summary["transaction_count"],
        customer_count=summary["customer_count"],
        risk_ratio=round(summary["risk_ratio"], 6),
        actual_risk_count=summary["actual_risk_count"],
        scenarios_json=summary["scenarios"],
        split_counts_json=summary["split_counts"],
    )
    db.add(dataset)
    db.flush()
    db.bulk_insert_mappings(VirtualCustomer, [{**c, "dataset_id": dataset.id} for c in customers])
    db.bulk_insert_mappings(SyntheticTransaction, [{**t, "dataset_id": dataset.id} for t in transactions])
    db.commit()
    db.refresh(dataset)
    return dataset


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--input", required=True, type=Path, help="PaySim CSV or Parquet file")
    parser.add_argument("--sample-size", type=int, default=100_000, help="rows to sample (0 = all; full set is 6.36M)")
    parser.add_argument("--seed", type=int, default=42, help="sampling and split seed")
    parser.add_argument("--db-url", default=None, help="override VIGILIA_DATABASE_URL")
    args = parser.parse_args(argv)

    if args.db_url:
        os.environ["VIGILIA_DATABASE_URL"] = args.db_url
    sys.path.insert(0, str(BACKEND_ROOT))
    from app.database import SessionLocal, init_db  # noqa: E402

    raw = load_paysim(args.input)
    df = sample_rows(raw, args.sample_size, args.seed)
    customers, transactions, summary = build_records(df, args.seed)

    name = f"{NAME_PREFIX} ({summary['transaction_count']} tx · sample seed={args.seed})"
    description = (
        f"External PaySim benchmark: uniform sample of {summary['transaction_count']} of {len(raw)} rows "
        f"(seed {args.seed}), fraud rate {summary['risk_ratio']:.4%}. Simulated mobile-money data "
        "calibrated on real logs; amounts are not KZT. Balances kept in metadata only. "
        "Customer profiles = calibration-split population profile per transaction type."
    )
    init_db()
    db = SessionLocal()
    try:
        ds = persist(db, customers, transactions, summary, name=name, description=description, seed=args.seed)
    finally:
        db.close()

    print(f"Imported dataset id={ds.id}: {ds.name}")
    print(f"  transactions={summary['transaction_count']} customers={summary['customer_count']} "
          f"fraud={summary['actual_risk_count']} ({summary['risk_ratio']:.4%})")
    print(f"  splits={summary['split_counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
