"""The candidate the backend recommends is recorded and survives validation of another candidate.

Step 2 marks "(recommended)" on this key, never on a rejected candidate. On the demo set
(1000 operations, risk 20%, seed 42) the backend picks B, and D is a regression on validation.
"""

from fastapi.testclient import TestClient

from test_comparison_scope import client  # noqa: F401  (fixture)

ALL_SCENARIOS = [
    "normal_activity",
    "unusual_amount",
    "new_recipient_risk",
    "duplicate_payment",
    "suspicious_sequence",
    "structuring_smurfing",
    "account_takeover_ato",
]


def test_recommended_candidate_is_kept_and_regression_is_not_it(client: TestClient):  # noqa: F811
    ds = client.post(
        "/api/datasets/generate",
        json={
            "seed": 42,
            "transaction_count": 1000,
            "customer_count": 100,
            "risk_ratio": 0.2,
            "scenarios": ALL_SCENARIOS,
        },
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()

    evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    verdicts = {c["key"]: c["validation_verdict"] for c in evo["candidates_json"]}
    recommended = evo["comparison_json"]["recommended_candidate_key"]

    assert recommended == evo["selected_candidate_key"] == "B"
    assert verdicts["D"] == "rejected_regression"
    assert verdicts[recommended] != "rejected_regression"

    # The user validates D anyway: the run now points at D, the recommendation still says B.
    val = client.post("/api/evolution/validate", json={"evolution_run_id": evo["id"], "candidate_key": "D"}).json()
    assert val["selected_candidate_key"] == "D"
    assert val["verdict"] == "rejected_regression"
    assert val["comparison_json"]["recommended_candidate_key"] == "B"
