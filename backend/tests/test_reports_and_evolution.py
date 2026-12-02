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


def test_stress_test_not_run_is_reported_as_not_run(client: TestClient, monkeypatch):
    """A skipped adversarial shift check must be passed=None everywhere, never a pass."""
    import app.services.defense_evolution as de

    original = de._load_split_memory_buffers

    def no_eval_buffers(db, dataset_id, split_name, scenarios=None):
        # The shift check is the only consumer of the evaluation buffers: an empty slice is exactly the
        # backend's "insufficient evaluation transactions" branch.
        if split_name == "evaluation":
            return [], {}, {}
        return original(db, dataset_id, split_name, scenarios)

    monkeypatch.setattr(de, "_load_split_memory_buffers", no_eval_buffers)

    exp_id = _plain_experiment(client)
    analyzed = client.post("/api/evolution/analyze", json={"experiment_id": exp_id})
    assert analyzed.status_code == 201, analyzed.text
    validated = client.post("/api/evolution/validate", json={"evolution_run_id": analyzed.json()["id"]})
    assert validated.status_code == 200, validated.text
    evo = validated.json()

    adv = evo["comparison_json"]["adversarial_shift"]
    assert adv["status"] == "unavailable"
    assert adv["passed"] is None
    assert evo["comparison_json"]["guardrail_report"]["checks"]["adversarial_shift_ok"] is None
    assert "Adversarial shift" not in evo["tradeoff_assessment"]

    report_json = client.get(f"/api/reports/{exp_id}/export", params={"format": "json"})
    assert report_json.status_code == 200
    assert '"passed": null' in report_json.text
    assert '"passed": true' not in report_json.text

    report_csv = client.get(f"/api/reports/{exp_id}/export", params={"format": "csv"})
    assert report_csv.status_code == 200
    assert "unavailable,not_run" in report_csv.text

    report_html = client.get(f"/api/reports/{exp_id}/export", params={"format": "html"})
    assert report_html.status_code == 200
    assert "Стресс-тест не проводился" in report_html.text
    assert "Устойчиво к сдвигу" not in report_html.text


def test_verdict_ignores_a_stress_test_that_did_not_run():
    from app.services.defense_evolution import _compare_metric_dicts, evaluate_evolution_verdict

    base = {"recall": 0.5, "precision": 0.9, "f1_score": 0.64, "false_positive_rate": 0.005,
            "true_positives": 10, "false_positives": 1, "false_negatives": 10, "true_negatives": 400,
            "total_transactions": 421, "actual_risk_events": 20, "predicted_risk_events": 11}
    cand = {**base, "recall": 0.8, "f1_score": 0.85, "true_positives": 16, "false_negatives": 4,
            "predicted_risk_events": 17}
    cmp_ = _compare_metric_dicts(base, cand)
    for key in ("total_transactions", "actual_risk_events", "predicted_risk_events"):
        cmp_["candidate"].setdefault(key, cand[key])
        cmp_["baseline"].setdefault(key, base[key])

    not_run = {"status": "unavailable", "passed": None}
    v_none, _, gr_none = evaluate_evolution_verdict(cmp_, cmp_, adversarial_shift=None)
    v_not_run, _, gr_not_run = evaluate_evolution_verdict(cmp_, cmp_, adversarial_shift=not_run)
    assert v_not_run == v_none
    assert gr_not_run["checks"]["adversarial_shift_ok"] is None


def test_html_report_is_russian_and_never_fakes_zero(client: TestClient):
    """RU report: no English headings/buttons; unmeasurable shares are "—"; FPR carries absolute counts."""
    import re

    exp_id = _plain_experiment(client)
    page = client.get(f"/api/reports/{exp_id}/export?format=html").text
    for english in (
        "Print / Save PDF",
        "Scenario Effectiveness Breakdown",
        "Analytical Summary",
        "Confusion Matrix",
        "Experiment Report",
        "Generated from isolated",
        "No parameter changes",
        "Total Transactions",
    ):
        assert english not in page, english
    assert "Печать / сохранить в PDF" in page
    assert "Результаты по сценариям" in page
    assert "Итог и рекомендации по правилам" in page

    row = re.search(r"<tr><td><strong>Обычная активность</strong></td>(.*?)</tr>", page)
    assert row, "normal activity row missing"
    cells = re.findall(r"<td class='num'>(.*?)</td>", row.group(1))
    # Operations, risky, blocked, not blocked, false blocks, auto-block share, precision, F1, FPR
    assert cells[1] == "0"
    assert cells[5] == "—" and cells[2] == "—" and cells[3] == "—"
    assert re.fullmatch(r"\d+,\d% \(\d+ из \d+\)", cells[8]), cells[8]


def test_html_report_uses_local_fonts_served_by_backend(client: TestClient):
    exp_id = _plain_experiment(client)
    page = client.get(f"/api/reports/{exp_id}/export?format=html").text
    assert '<link rel="stylesheet" href="/vendor/fonts/fonts.css" />' in page
    assert "fonts.googleapis" not in page
    css = client.get("/vendor/fonts/fonts.css")
    assert css.status_code == 200 and "font-family: 'Inter'" in css.text
    font = client.get("/vendor/fonts/inter-cyrillic-ext-wght-normal.woff2")
    assert font.status_code == 200 and len(font.content) > 1000


def test_disabled_engines_are_hidden_and_cannot_run(client: TestClient, monkeypatch):
    """VIGILIA_DISABLED_ENGINES hides an engine the deployment does not run (Docker: mock_bank_ml on 8020)."""
    from app.config import get_settings

    before = client.get("/api/external/engines").json()
    mock = next(e for e in before if e["code"] == "mock_bank_ml")  # registered while not disabled

    monkeypatch.setenv("VIGILIA_DISABLED_ENGINES", "mock_bank_ml")
    get_settings.cache_clear()
    try:
        after = client.get("/api/external/engines").json()
        assert "mock_bank_ml" not in {e["code"] for e in after}
        assert {"external_b", "external_b_blackbox"} <= {e["code"] for e in after}

        assert client.get(f"/api/external/engines/{mock['id']}/status").status_code == 404
        run = client.post(
            "/api/external/experiments",
            json={"engine_id": mock["id"], "dataset_id": 1, "split_name": "evaluation"},
        )
        assert run.status_code == 404
        cmp_ = client.post(
            "/api/external/compare",
            json={"dataset_id": 1, "split_name": "evaluation", "left_engine_id": mock["id"]},
        )
        assert cmp_.status_code == 404
    finally:
        monkeypatch.delenv("VIGILIA_DISABLED_ENGINES")
        get_settings.cache_clear()
