"""The ±15% shift stress test is deterministic: same candidate + dataset + seed, same result.

Each run analyses and validates from scratch, as a user pressing "New test" would, so every run
creates a new evolution-run row. The perturbation must not depend on that row's id.
"""

from fastapi.testclient import TestClient

from test_comparison_scope import _blackbox_step1, client, live_external_b  # noqa: F401  (fixtures)

RUNS = 20
ALL_SCENARIOS = [
    "normal_activity",
    "unusual_amount",
    "new_recipient_risk",
    "duplicate_payment",
    "suspicious_sequence",
    "structuring_smurfing",
    "account_takeover_ato",
]


def _dataset(client: TestClient, risk_ratio: float) -> int:
    return client.post(
        "/api/datasets/generate",
        json={
            "seed": 42,
            "transaction_count": 1000,
            "customer_count": 100,
            "risk_ratio": risk_ratio,
            "scenarios": ALL_SCENARIOS,
        },
    ).json()["id"]


def _without_timing(value):
    """processing_time_ms is wall-clock time of the run, not part of the result."""
    if isinstance(value, dict):
        return {k: _without_timing(v) for k, v in value.items() if k != "processing_time_ms"}
    return value


def _shift(comparison: dict) -> dict:
    shift = comparison["adversarial_shift"]
    assert shift["status"] == "evaluated", shift
    return _without_timing(shift)


def test_internal_shift_is_identical_over_20_runs(client: TestClient):  # noqa: F811
    ds_id = _dataset(client, 0.2)
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]

    results = []
    for _ in range(RUNS):
        exp = client.post(
            "/api/experiments", json={"dataset_id": ds_id, "defense_config_id": cfg_id, "split_name": "all"}
        ).json()
        evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
        val = client.post(
            "/api/evolution/validate", json={"evolution_run_id": evo["id"], "candidate_key": "B"}
        ).json()
        results.append((val["verdict"], _shift(val["comparison_json"])))

    assert len({r[1]["perturbation"]["seed"] for r in results}) == 1
    assert all(r == results[0] for r in results), [
        (v, s["passed"], s["recall_delta_vs_clean"], s["fpr_delta_vs_clean"]) for v, s in results
    ]


def test_blackbox_threshold_shift_is_identical_over_20_runs(client: TestClient, live_external_b):  # noqa: F811
    ds_id = _dataset(client, 0.05)

    results = []
    for _ in range(RUNS):
        _, evo = _blackbox_step1(client, ds_id)
        val = client.post(
            "/api/external/evolution/validate", json={"evolution_run_id": evo["id"], "candidate_key": "T1"}
        ).json()
        results.append((val["verdict"], _shift(val["comparison_json"])))

    assert all(r == results[0] for r in results), [
        (v, s["passed"], s["recall_delta_vs_clean"], s["fpr_delta_vs_clean"]) for v, s in results
    ]
