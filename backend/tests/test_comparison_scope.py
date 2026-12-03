"""Every before/after comparison states the slice it was computed on (split + operation count)."""

from pathlib import Path
import re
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


INTERNAL_NAME = re.compile(r"\[(?:Evo|Retest|Compare|Demo)[^\]]*\]")


def _assert_no_internal_names(client: TestClient, experiment_id: int) -> None:
    """No "[Evo-...]" / "[Retest]" run name anywhere in the JSON or HTML report, in any language."""
    for lang in ("ru", "kk", "en"):
        for fmt in ("json", "html"):
            body = client.get(f"/api/reports/{experiment_id}/export?format={fmt}&lang={lang}").text
            found = INTERNAL_NAME.findall(body)
            assert not found, (experiment_id, lang, fmt, found[:3])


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
    # White-box verdict in the report: the backend's verdict; a caveat only for a weak "improved".
    assert report["verdict"]["verdict"] == val["verdict"]
    weak = val["verdict"] == "improved" and (
        ev["candidate"]["recall"] < 0.5
        or ev["candidate"]["false_decline_amount"] > ev["candidate"]["prevented_fraud_amount"] + 0.5
    )
    assert (report["verdict"]["caveats"] is not None) == weak
    if val["verdict"] == "improved" and not weak:
        assert report["verdict"]["headline_ru"] == "Улучшение подтверждено"
        assert "Улучшение подтверждено" in final_html
    assert report["batch_dependence"] is None
    assert "Зависимость от состава пакета" not in final_html
    assert client.get(f"/api/reports/{exp['id']}").json()["verdict"] is None
    _assert_no_internal_names(client, val["final_candidate_experiment_id"])
    _assert_no_internal_names(client, val["final_baseline_experiment_id"])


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

    # Retest of the vendor's updated version: "before" and "after" on the same control slice,
    # each sent to the vendor as its own batch; the step-1 scope (whole set) is attached for reference.
    exp, evo = _blackbox_step1(client, ds["id"])
    rt = client.post(
        "/api/external/evolution/retest",
        json={"evolution_run_id": evo["id"], "profile": "updated", "version_label": "B-1.2-updated"},
    )
    assert rt.status_code == 200, rt.text
    rc = rt.json()["comparison_json"]
    assert exp["split_name"] == "all"
    assert rc["comparison_scope"] == {"split_name": "evaluation", "transaction_count": 396, "actual_risk_events": 18}
    base_slice = client.get(f"/api/experiments/{rc['final_baseline_experiment_id']}?page=1&page_size=1").json()["experiment"]
    cand_slice = client.get(f"/api/experiments/{rc['final_candidate_experiment_id']}?page=1&page_size=1").json()["experiment"]
    for e in (base_slice, cand_slice):
        assert e["split_name"] == "evaluation"
        assert e["metrics_json"]["total_transactions"] == 396
        assert e["metrics_json"]["actual_risk_events"] == 18
    assert rc["evaluation_split"]["baseline"]["total_transactions"] == 396
    assert rc["evaluation_split"]["candidate"]["total_transactions"] == 396
    assert rc["evaluation_split"]["baseline"]["missed_fraud_amount"] == base_slice["metrics_json"]["missed_fraud_amount"]
    assert rc["full_dataset_scope"]["split_name"] == "all"
    assert rc["full_dataset"]["baseline"]["missed_fraud_amount"] == exp["metrics_json"]["missed_fraud_amount"]
    assert rc["adversarial_shift"]["status"] == "evaluated"
    _assert_routing_split(rc["evaluation_split"]["candidate"])
    _assert_routing_split(rc["full_dataset"]["candidate"])
    assert rt.json()["comparison_json"]["comparison_kind"] == "vendor_retest"
    # Batch dependence: recount from the stored rows (slice alone vs the same operations in the step-1 batch).
    def _rows(eid):
        out, page = {}, 1
        while True:
            r = client.get(f"/api/experiments/{eid}?page={page}&page_size=100").json()
            for x in r["results"]:
                out[x["transaction_id"]] = (x["predicted_label"], (x["decision_trace_json"] or {}).get("decision"), x["risk_score"])
            if page * 100 >= r["total_results"]:
                return out
            page += 1

    full_cand_id = rt.json()["candidate_experiment_id"]
    for side, alone_id, inside_id in (
        ("baseline", rc["final_baseline_experiment_id"], exp["id"]),
        ("candidate", rc["final_candidate_experiment_id"], full_cand_id),
    ):
        alone, inside = _rows(alone_id), _rows(inside_id)
        bd = rc["batch_dependence"][side]
        assert bd["compared"] == 396
        assert bd["decision_changed"] == sum(1 for t in alone if alone[t][:2] != inside[t][:2])
        assert bd["score_changed"] == sum(1 for t in alone if alone[t][2] != inside[t][2])
    # The report opened from step 3 states the backend's verdict, not the run status.
    ctx = client.get(f"/api/reports/{rc['final_candidate_experiment_id']}").json()["evolution_context"]
    assert ctx["verdict"] == rt.json()["verdict"] != "completed"
    # Reports opened from step 3 carry the verdict caveat and the batch dependence, with the screen's numbers.
    rep = client.get(f"/api/reports/{rc['final_candidate_experiment_id']}/export?format=json").json()
    cand = rc["evaluation_split"]["candidate"]
    assert rep["verdict"]["verdict"] == rt.json()["verdict"]
    # Seed 42: the retest is "improved" with 7 of 18 risky auto-blocked, so the caveat must be there.
    assert rep["verdict"]["verdict"] == "improved" and rep["verdict"]["caveats"] is not None
    assert rep["batch_dependence"] == rc["batch_dependence"]
    low = cand["recall"] < 0.5
    exceeds = cand["false_decline_amount"] > cand["prevented_fraud_amount"] + 0.5
    if rep["verdict"]["verdict"] == "improved" and (low or exceeds):
        cav = rep["verdict"]["caveats"]
        assert (cav["low_detection"], cav["false_blocks_exceed_blocked"]) == (low, exceeds)
        assert (cav["detection"], cav["false_block_amount"], cav["blocked_amount"]) == (
            cand["recall"], cand["false_decline_amount"], cand["prevented_fraud_amount"]
        )
        assert rep["verdict"]["headline_ru"].startswith("Формально улучшено")
    else:
        assert rep["verdict"]["caveats"] is None
    html_rt = client.get(f"/api/reports/{rc['final_candidate_experiment_id']}/export?format=html").text
    assert "<h2>Вердикт" in html_rt and rep["verdict"]["headline_ru"] in html_rt
    if rep["verdict"]["caveats"]:
        c = rep["verdict"]["caveats"]
        if c["low_detection"]:
            assert f"выявление {c['detection'] * 100:.1f}% — ниже 50%".replace(".", ",") in html_rt
        if c["false_blocks_exceed_blocked"]:
            assert "ложные блокировки " in html_rt and "больше заблокированного" in html_rt
        assert "Улучшение подтверждено" not in html_rt
    assert "Зависимость от состава пакета" in html_rt
    # Shift block: +pp vs baseline is not green when detection is under 50% (rule 3).
    assert "К базе на сдвиге</div><div class=\"val val-good\"" not in html_rt
    assert "К базе на сдвиге</div><div class=\"val \"" in html_rt
    for side in ("baseline", "candidate"):
        bd = rc["batch_dependence"][side]
        assert (
            f"решение меняется у {bd['decision_changed']} из {bd['compared']} операций, балл риска — у {bd['score_changed']}."
            in html_rt
        )
    # Internal run names never reach a report; the retest gets a human name.
    assert rep["report_metadata"]["experiment_name"] == (
        "External Antifraud B (чёрный ящик), обновлённая версия · retest на контрольном срезе"
    )
    _assert_no_internal_names(client, rc["final_candidate_experiment_id"])
    _assert_no_internal_names(client, rt.json()["candidate_experiment_id"])
    # The step-1 report is not the "after" side of anything: no verdict, no batch dependence.
    rep1 = client.get(f"/api/reports/{exp['id']}/export?format=json").json()
    assert rep1["verdict"] is None and rep1["batch_dependence"] is None

    # History lists the retest once, on the step-1 scope; the slice runs are internal.
    retests = [e for e in client.get("/api/experiments").json() if "Retest" in e["name"]]
    assert [(e["name"].split("]")[0] + "]", e["split_name"]) for e in retests] == [("[Retest]", "all")]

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
    assert tc["batch_dependence"]["baseline"]["compared"] == tc["comparison_scope"]["transaction_count"]
    assert tc["batch_dependence"]["candidate"]["compared"] == tc["comparison_scope"]["transaction_count"]
    _assert_routing_split(tc["full_dataset"]["candidate"])
    _assert_no_internal_names(client, tc["final_candidate_experiment_id"])
    _assert_no_internal_names(client, tc["final_baseline_experiment_id"])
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


def test_uploaded_retest_compares_on_the_control_slice(client: TestClient):
    """Step 1 and retest from CSV over the whole set: both sides are cut to the same control slice."""
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 1000, "customer_count": 100, "risk_ratio": 0.05},
    ).json()
    txs = []
    for page in range(1, 10):
        items = client.get(f"/api/datasets/{ds['id']}?page={page}&page_size=200").json()["transactions"]
        txs += items
        if len(items) < 200:
            break

    def csv(cut: float) -> str:
        lines = ["transaction_id,predicted_label,risk_score"]
        for t in txs:
            pred = 1 if t["amount_kzt"] >= cut else 0
            lines.append(f"{t['transaction_code']},{pred},{80 if pred else 20}")
        return "\n".join(lines)

    def imported(content: str, split: str) -> dict:
        r = client.post(
            "/api/external/import",
            json={"dataset_id": ds["id"], "version_label": "v", "file_format": "csv", "content": content, "split_name": split},
        )
        assert r.status_code == 201, r.text
        return r.json()

    base_all = imported(csv(900_000), "all")
    evo = client.post("/api/external/evolution", json={"experiment_id": base_all["id"]}).json()
    rt = client.post(
        "/api/external/evolution/retest",
        json={"evolution_run_id": evo["id"], "file_format": "csv", "content": csv(600_000), "version_label": "v2"},
    )
    assert rt.status_code == 200, rt.text
    rc = rt.json()["comparison_json"]
    assert rc["comparison_scope"]["split_name"] == "evaluation"
    assert rc["comparison_scope"]["transaction_count"] == 396

    # Cut from stored step-1 decisions == the same CSV imported on the slice directly.
    base_direct = imported(csv(900_000), "evaluation")["metrics_json"]
    cand_direct = imported(csv(600_000), "evaluation")["metrics_json"]
    keys = ["total_transactions", "true_positives", "false_positives", "review_fraud_count", "allowed_fraud_count",
            "prevented_fraud_amount", "review_fraud_amount", "allowed_fraud_amount", "false_decline_amount"]
    for k in keys:
        assert rc["evaluation_split"]["baseline"][k] == base_direct[k], k
        assert rc["evaluation_split"]["candidate"][k] == cand_direct[k], k
    assert rc["full_dataset_scope"]["split_name"] == "all"
    assert rc["full_dataset"]["baseline"]["total_transactions"] == 1000
    assert rc["batch_dependence"] is None  # uploaded decisions do not depend on the batch
