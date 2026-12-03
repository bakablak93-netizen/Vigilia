"""
Reproduce the control-slice table of the standard demo (white-box and black-box), e.g. at the defence.

What it does
  Generates the demo dataset (1000 operations, 100 customers, 5% risk, all 7 scenarios, seed=42, as Demo
  mode does) and drives the same HTTP API calls as the UI:
    white-box  Defense v1.0 -> recommended candidate (step 1, "Improve", "Apply and verify");
    black-box  External Antifraud B: current version, new threshold T1, retest of the updated version.
  Every row is on the control slice (split "evaluation": 396 operations, 18 risky). Money is summed per
  operation with Decimal from the stored amounts, with no rounding. The verdict is the backend's own.

How to run (any Python 3.9+, standard library only)
  1. Start a stand. A fresh one gives dataset id 1, but any database works: the script only adds its own runs.
       Docker (START_DOCKER.bat): app and API on one port        -> --base http://localhost:5173
       START_WINDOWS.bat: backend on 8001, External B on 8010     -> default --base http://127.0.0.1:8001
  2. python scripts/repro_slice_table.py --base http://localhost:5173
     python scripts/repro_slice_table.py --json table.json      (also writes the table as JSON)

It talks to the backend over HTTP and never imports the app.
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from decimal import Decimal
from typing import Any, Dict, List

SCENARIOS = [
    "normal_activity",
    "unusual_amount",
    "new_recipient_risk",
    "duplicate_payment",
    "suspicious_sequence",
    "structuring_smurfing",
    "account_takeover_ato",
]
SEED = 42


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def __call__(self, path: str, body: Dict[str, Any] | None = None) -> Any:
        req = urllib.request.Request(
            self.base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="GET" if body is None else "POST",
        )
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read(), parse_float=Decimal)

    def rows(self, experiment_id: int) -> List[Dict[str, Any]]:
        out, page = [], 1
        while True:
            r = self(f"/api/experiments/{experiment_id}?page={page}&page_size=100")
            out += r["results"]
            if page * 100 >= r["total_results"]:
                return out
            page += 1


def table_row(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Routing of the risky operations and false blocks, with money, from per-operation rows."""
    decision = lambda x: (x.get("decision_trace_json") or {}).get("decision")  # noqa: E731
    risky = [x for x in rows if x["ground_truth_label"] == 1]
    blocked = [x for x in risky if x["predicted_label"] == 1]
    review = [x for x in risky if x["predicted_label"] == 0 and decision(x) == "review"]
    passed = [x for x in risky if x["predicted_label"] == 0 and decision(x) != "review"]
    false_blocks = [x for x in rows if x["predicted_label"] == 1 and x["ground_truth_label"] == 0]
    money = lambda xs: sum((Decimal(str(x["amount_kzt"])) for x in xs), Decimal("0"))  # noqa: E731
    return {
        "operations": len(rows),
        "risky": len(risky),
        "auto_block": len(blocked),
        "review": len(review),
        "passed_unchecked": len(passed),
        "false_blocks": len(false_blocks),
        "auto_block_kzt": money(blocked),
        "review_kzt": money(review),
        "passed_unchecked_kzt": money(passed),
        "false_blocks_kzt": money(false_blocks),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default="http://127.0.0.1:8001", help="backend URL")
    ap.add_argument("--json", help="also write the table to this JSON file")
    args = ap.parse_args()
    call = Api(args.base)

    ds = call(
        "/api/datasets/generate",
        {
            "name": f"Demo 1000 · seed={SEED}",
            "transaction_count": 1000,
            "customer_count": 100,
            "risk_ratio": 0.05,
            "scenarios": SCENARIOS,
            "seed": SEED,
        },
    )
    table: List[Dict[str, Any]] = []

    def add(step: str, experiment_id: int, verdict: str, scope: Dict[str, Any] | None = None) -> None:
        row = table_row(call.rows(experiment_id))
        if scope:  # the backend's own label of the slice must match what we counted
            assert (scope["transaction_count"], scope["actual_risk_events"]) == (row["operations"], row["risky"]), scope
        table.append({"step": step, **row, "verdict": verdict})

    # White-box: Defense v1.0 -> recommended candidate, validated on the control slice.
    base_cfg = [c for c in call("/api/defense/configurations") if c["is_baseline"]][0]
    exp = call("/api/experiments", {"dataset_id": ds["id"], "defense_config_id": base_cfg["id"], "split_name": "all"})
    evo = call("/api/evolution/analyze", {"experiment_id": exp["id"]})
    key = evo["selected_candidate_key"]
    val = call("/api/evolution/validate", {"evolution_run_id": evo["id"], "candidate_key": key})
    scope = val["comparison_json"]["comparison_scope"]
    add(f"WB before: {base_cfg['version']}", val["final_baseline_experiment_id"], "—", scope)
    add(f"WB after: candidate {key}", val["final_candidate_experiment_id"], val["verdict"], scope)

    # Black-box: External Antifraud B. Step 1 on the whole set, as in the UI; each check starts a new run.
    bb = [
        e for e in call("/api/external/engines")
        if e["adapter_type"] == "external_api" and e.get("diagnostic_mode") == "black_box"
    ][0]

    def bb_step1() -> Dict[str, Any]:
        x = call("/api/external/experiments",
                 {"engine_id": bb["id"], "dataset_id": ds["id"], "split_name": "all", "profile": "baseline"})
        return call("/api/external/evolution/analyze", {"experiment_id": x["id"]})

    t1 = call("/api/external/evolution/validate", {"evolution_run_id": bb_step1()["id"], "candidate_key": "T1"})
    tc = t1["comparison_json"]
    add("BB before: current vendor version", tc["final_baseline_experiment_id"], "—", tc["comparison_scope"])
    add("BB after: new threshold T1", tc["final_candidate_experiment_id"], t1["verdict"], tc["comparison_scope"])

    rt = call("/api/external/evolution/retest",
              {"evolution_run_id": bb_step1()["id"], "profile": "updated", "version_label": "B-1.2-updated"})
    rc = rt["comparison_json"]
    # The retest's "before" is the same current version on the same slice; show it only if it differs.
    rt_before = table_row(call.rows(rc["final_baseline_experiment_id"]))
    t1_before = {k: v for k, v in table[2].items() if k not in ("step", "verdict")}
    if rt_before != t1_before:
        add("BB before (retest): current vendor version", rc["final_baseline_experiment_id"], "—", rc["comparison_scope"])
    add("BB after: retest of the updated vendor version", rc["final_candidate_experiment_id"], rt["verdict"],
        rc["comparison_scope"])

    cols = ["auto_block", "review", "passed_unchecked", "false_blocks",
            "auto_block_kzt", "review_kzt", "passed_unchecked_kzt", "false_blocks_kzt", "verdict"]
    print(f"Dataset id {ds['id']}, seed={SEED}; control slice: {scope['transaction_count']} operations, "
          f"{scope['actual_risk_events']} risky. Money in KZT, not rounded.\n")
    print("| step | " + " | ".join(cols) + " |")
    print("|---" * (len(cols) + 1) + "|")
    for r in table:
        print(f"| {r['step']} | " + " | ".join(str(r[c]) for c in cols) + " |")
    bd = rc.get("batch_dependence") or {}
    for side in ("baseline", "candidate"):
        if bd.get(side):
            s = bd[side]
            print(f"\nBatch dependence ({side}): decision changes for {s['decision_changed']} of {s['compared']} "
                  f"operations, risk score for {s['score_changed']} (slice sent alone vs inside the step-1 set).")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"seed": SEED, "rows": table, "batch_dependence": bd}, f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
