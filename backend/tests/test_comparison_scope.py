"""Every before/after comparison states the slice it was computed on (split + operation count)."""

from pathlib import Path
import sys
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
for p in (BACKEND_ROOT, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.database import Base, apply_safe_migrations, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DefenseConfiguration  # noqa: E402
from app.services.antifraud_connector import validate_allowed_engine_url  # noqa: E402
from app.services.defense_engine import get_default_config_payload  # noqa: E402
from app.services.external_testing import seed_default_engines  # noqa: E402
from external_antifraud_b.app import app as external_b_app  # noqa: E402
from test_routing_split import _assert_routing_split  # noqa: E402


class _AsgiSyncTransport(httpx.BaseTransport):
    def __init__(self, asgi_app):
        self._tc = TestClient(asgi_app)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode("ascii")
        r = self._tc.request(request.method, path, content=request.content, headers=dict(request.headers))
        return httpx.Response(status_code=r.status_code, headers=r.headers, content=r.content)


@pytest.fixture
def client(tmp_path: Path):
    test_engine = create_engine(
        f"sqlite:///{tmp_path / 'routing_scope.db'}", connect_args={"check_same_thread": False}, future=True
    )
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, future=True)
    Base.metadata.create_all(bind=test_engine)
    apply_safe_migrations(test_engine)
    db = SessionLocal()
    db.add(DefenseConfiguration(**get_default_config_payload()))
    db.commit()
    seed_default_engines(db)
    db.close()

    def override_get_db():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    test_engine.dispose()


def test_internal_evolution_labels_slices_and_full_candidate_matches(client: TestClient):
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 1000, "customer_count": 100, "risk_ratio": 0.05},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()
    _assert_routing_split(exp["metrics_json"])

    evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    val = client.post(
        "/api/evolution/validate", json={"evolution_run_id": evo["id"], "candidate_key": evo["selected_candidate_key"]}
    ).json()
    cmp_ = val["comparison_json"]

    # Before/after on step 3: both sides on the same held-out slice, and the slice is stated.
    scope = cmp_["comparison_scope"]
    ev = cmp_["evaluation_split"]
    assert scope["split_name"] == "evaluation"
    assert scope["transaction_count"] == ev["baseline"]["total_transactions"] == ev["candidate"]["total_transactions"]
    assert scope["transaction_count"] < 1000

    # The full-dataset pair links step 3 back to step 1 (same 1000 operations).
    full_scope = cmp_["full_dataset_scope"]
    assert full_scope == {"split_name": "all", "transaction_count": 1000, "actual_risk_events": 50}
    assert cmp_["full_dataset"]["baseline"]["missed_fraud_amount"] == exp["metrics_json"]["missed_fraud_amount"]

    # History lists the full-dataset candidate run; it must be the same numbers as full_dataset.candidate
    # and must not be mislabeled as a stress test.
    history = client.get("/api/experiments").json()
    full_exp = next(e for e in history if e["id"] == cmp_["full_candidate_experiment_id"])
    assert "весь набор" in full_exp["name"] and "Stress" not in full_exp["name"]
    assert full_exp["metrics_json"]["recall"] == cmp_["full_dataset"]["candidate"]["recall"]
    for side in ("baseline", "candidate"):
        _assert_routing_split(ev[side])
        _assert_routing_split(cmp_["full_dataset"][side])

    # The report opened from step 3 is the held-out candidate: it states the slice and shows
    # before/after on that same slice; the step-1 report states the full dataset.
    final_html = client.get(f"/api/reports/{val['final_candidate_experiment_id']}/export?format=html").text
    n = scope["transaction_count"]
    assert f"Срез: контрольный срез · {n} операций" in final_html
    assert "Было / стало на одном срезе" in final_html
    assert "На ручной проверке" in final_html and "Пропущено без проверки" in final_html
    step1_html = client.get(f"/api/reports/{exp['id']}/export?format=html").text
    assert "Срез: весь набор · 1000 операций · 50 рискованных" in step1_html
    assert "Было / стало на одном срезе" not in step1_html
    report = client.get(f"/api/reports/{val['final_candidate_experiment_id']}").json()
    assert report["before_after"]["candidate"]["recall"] == ev["candidate"]["recall"]


@pytest.fixture
def live_external_b():
    with patch("app.services.external_testing.ExternalHttpConnector.__init__", autospec=True) as mock_init:

        def init_with_transport(self, base_url, timeout_sec=8.0, transport=None):
            self.base_url = validate_allowed_engine_url(base_url)
            self.timeout_sec = timeout_sec
            self.transport = _AsgiSyncTransport(external_b_app)

        mock_init.side_effect = init_with_transport
        yield


def _blackbox_step1(client: TestClient, dataset_id: int) -> tuple[dict, dict]:
    engines = {e["code"]: e for e in client.get("/api/external/engines").json()}
    exp = client.post(
        "/api/external/experiments",
        json={"engine_id": engines["external_b_blackbox"]["id"], "dataset_id": dataset_id, "split_name": "all",
              "profile": "baseline"},
    ).json()
    evo = client.post("/api/external/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    return exp, evo


def test_blackbox_retest_and_threshold_state_their_slice(client: TestClient, live_external_b):
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 1000, "customer_count": 100, "risk_ratio": 0.05},
    ).json()

    # Retest of the vendor's updated version: same slice as step 1.
    exp, evo = _blackbox_step1(client, ds["id"])
    rt = client.post(
        "/api/external/evolution/retest",
        json={"evolution_run_id": evo["id"], "profile": "updated", "version_label": "B-1.2-updated"},
    )
    assert rt.status_code == 200, rt.text
    rc = rt.json()["comparison_json"]
    assert rc["comparison_scope"]["split_name"] == exp["split_name"] == "all"
    assert rc["comparison_scope"]["transaction_count"] == 1000
    assert rc["evaluation_split"]["baseline"]["missed_fraud_amount"] == exp["metrics_json"]["missed_fraud_amount"]
    assert rc["full_dataset"] is None
    _assert_routing_split(rc["evaluation_split"]["candidate"])

    # External threshold (T1): tuned on validation, so headline is held-out; the step-1 slice is attached.
    exp2, evo2 = _blackbox_step1(client, ds["id"])
    t1 = client.post(
        "/api/external/evolution/validate", json={"evolution_run_id": evo2["id"], "candidate_key": "T1"}
    )
    assert t1.status_code == 200, t1.text
    tc = t1.json()["comparison_json"]
    assert tc["comparison_scope"]["split_name"] == "evaluation"
    assert tc["comparison_scope"]["transaction_count"] == tc["evaluation_split"]["baseline"]["total_transactions"]
    assert tc["full_dataset_scope"]["split_name"] == "all"
    assert tc["full_dataset"]["baseline"]["missed_fraud_amount"] == exp2["metrics_json"]["missed_fraud_amount"]
    _assert_routing_split(tc["full_dataset"]["candidate"])
    # Threshold check auto-blocks well under half of the risky operations: the report must not call it robust.
    if t1.json()["comparison_json"]["evaluation_split"]["candidate"]["recall"] < 0.5:
        html_t1 = client.get(f"/api/reports/{tc['final_candidate_experiment_id']}/export?format=html").text
        assert "Стабильно, но выявление низкое" in html_t1 or "меняется при сдвиге" in html_t1
        assert "Устойчиво к сдвигу" not in html_t1


def test_reset_returns_lab_to_clean_state(client: TestClient, live_external_b):
    """Settings → reset: History empty, only Defense v1.0, no evolutions/benchmarks/datasets; lab still works."""
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 600, "customer_count": 60, "risk_ratio": 0.05},
    ).json()
    base_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post("/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": base_id}).json()
    evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    client.post("/api/evolution/validate", json={"evolution_run_id": evo["id"], "candidate_key": "D"})
    bb_exp, bb_evo = _blackbox_step1(client, ds["id"])
    client.post("/api/external/evolution/retest", json={"evolution_run_id": bb_evo["id"], "profile": "updated"})
    assert len(client.get("/api/experiments").json()) > 0
    assert len(client.get("/api/defense/configurations").json()) > 1

    r = client.post("/api/demo/reset")
    assert r.status_code == 200, r.text

    assert client.get("/api/experiments").json() == []  # History
    assert client.get("/api/experiments?include_internal=true").json() == []
    configs = client.get("/api/defense/configurations").json()
    assert [(c["version"], c["is_baseline"]) for c in configs] == [("Defense v1.0", True)]
    assert client.get("/api/evolution/runs").json() == []
    assert client.get("/api/external/evolution").json() == []
    assert client.get("/api/benchmarks").json() == []
    assert client.get("/api/datasets").json() == []
    assert client.get(f"/api/reports/{exp['id']}").status_code == 404
    assert client.get(f"/api/reports/{bb_exp['id']}/export?format=html").status_code == 404
    engines = {e["code"]: e for e in client.get("/api/external/engines").json()}
    assert engines["external_b_blackbox"]["active_profile"] == "baseline"

    # The lab works from scratch afterwards and versions restart at v1.1.
    ds2 = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 600, "customer_count": 60, "risk_ratio": 0.05},
    ).json()
    exp2 = client.post("/api/experiments", json={"dataset_id": ds2["id"], "defense_config_id": configs[0]["id"]})
    assert exp2.status_code == 201, exp2.text
    evo2 = client.post("/api/evolution/analyze", json={"experiment_id": exp2.json()["id"]}).json()
    val2 = client.post("/api/evolution/validate", json={"evolution_run_id": evo2["id"], "candidate_key": "D"}).json()
    assert val2["comparison_json"]["candidate_version"] == "Defense v1.1"
