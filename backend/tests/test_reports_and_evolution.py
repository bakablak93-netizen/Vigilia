"""Regression tests for report export on plain experiments and for no-op Defense Evolution runs."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database import Base, apply_safe_migrations, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DefenseConfiguration  # noqa: E402
from app.services.defense_engine import get_default_config_payload  # noqa: E402


@pytest.fixture
def client(tmp_path: Path):
    test_engine = create_engine(
        f"sqlite:///{tmp_path / 'test_reports.db'}", connect_args={"check_same_thread": False}, future=True
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, future=True)
    Base.metadata.create_all(bind=test_engine)
    apply_safe_migrations(test_engine)

    db = TestingSessionLocal()
    db.add(DefenseConfiguration(**get_default_config_payload()))
    db.commit()
    db.close()

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    test_engine.dispose()


def _plain_experiment(client: TestClient) -> int:
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 600, "customer_count": 60, "risk_ratio": 0.05},
    )
    assert ds.status_code == 201, ds.text
    cfg_id = client.get("/api/defense/configurations").json()[0]["id"]
    exp = client.post("/api/experiments", json={"dataset_id": ds.json()["id"], "defense_config_id": cfg_id})
    assert exp.status_code == 201, exp.text
    return exp.json()["id"]


def test_report_and_exports_for_experiment_without_evolution(client: TestClient):
    exp_id = _plain_experiment(client)

    report = client.get(f"/api/reports/{exp_id}")
    assert report.status_code == 200, report.text
    assert report.json()

    for fmt, ctype in (("json", "application/json"), ("csv", "text/csv"), ("html", "text/html")):
        resp = client.get(f"/api/reports/{exp_id}/export", params={"format": fmt})
        assert resp.status_code == 200, f"{fmt}: {resp.text[:300]}"
        assert resp.headers["content-type"].startswith(ctype)
        assert resp.content


def test_evolution_with_no_changes_creates_no_new_version(client: TestClient):
    exp_id = _plain_experiment(client)
    configs_before = client.get("/api/defense/configurations").json()
    baseline = next(c for c in configs_before if c["is_baseline"])

    analyzed = client.post("/api/evolution/analyze", json={"experiment_id": exp_id})
    assert analyzed.status_code == 201, analyzed.text

    # A candidate identical to the baseline: zero changed parameters.
    validated = client.post(
        "/api/evolution/validate",
        json={
            "evolution_run_id": analyzed.json()["id"],
            "custom_rules_config": baseline["rules_config_json"],
            "custom_decision_threshold": baseline["decision_threshold"],
        },
    )
    assert validated.status_code == 200, validated.text
    evo = validated.json()

    assert evo["verdict"] == "no_improvement_found"
    assert evo["status"] == "completed"
    assert evo["candidate_config_id"] is None
    assert evo["changed_params_json"] == []
    cmp_ = evo["comparison_json"]
    assert cmp_["no_changes"] is True
    assert cmp_["candidate_version"] == cmp_["baseline_version"] == baseline["version"]
    assert cmp_["evaluation_split"]["baseline"] == cmp_["evaluation_split"]["candidate"]

    configs_after = client.get("/api/defense/configurations").json()
    assert len(configs_after) == len(configs_before)
    assert client.get(f"/api/reports/{exp_id}").status_code == 200


def test_inspector_samples_cover_every_weakness(client: TestClient):
    """Each scenario with misses has a real FN example, each with false blocks a real FP example."""
    exp_id = _plain_experiment(client)
    report = client.get(f"/api/intelligence/{exp_id}")
    assert report.status_code == 200, report.text
    data = report.json()
    samples = data["transaction_inspector_samples"]
    have = {(s["scenario_type"], s["outcome"]) for s in samples}
    checked = 0
    for w in data["weakness_explorer"]:
        if w["missed_risks"] > 0:
            assert (w["scenario_type"], "FN") in have, f"no FN example for {w['scenario_type']}"
            checked += 1
        if w["false_positives"] > 0:
            assert (w["scenario_type"], "FP") in have, f"no FP example for {w['scenario_type']}"
            checked += 1
    assert checked > 0
    assert len({s["transaction_code"] for s in samples}) == len(samples)
