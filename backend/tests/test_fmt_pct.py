"""Reports format percentages exactly like the interface (frontend utils/formatPct)."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.reports import fmt_pct  # noqa: E402

from test_comparison_scope import client  # noqa: E402,F401  (fixture)


def test_comma_in_ru_and_kk_point_in_en():
    assert fmt_pct(38.888, "ru") == "38,9%"
    assert fmt_pct(38.888, "kk") == "38,9%"
    assert fmt_pct(38.888, "en") == "38.9%"
    assert fmt_pct(0.7937, "ru", 2) == "0,79%"
    assert fmt_pct(0.7937, "en", 2) == "0.79%"


def test_same_cases_as_the_frontend_test():
    # Mirrors frontend/tests/formatPct.test.ts.
    assert fmt_pct(2, "ru") == "2,0%"
    assert fmt_pct(0, "kk") == "0,0%"
    assert fmt_pct(100, "en") == "100.0%"
    assert fmt_pct(33.333, "ru", 1, signed=True, unit=" п.п.") == "+33,3 п.п."
    assert fmt_pct(-5.25, "en", 1, signed=True) == "-5.3%"
    assert fmt_pct(-5.25, "ru", 1, signed=True) == "-5,3%"
    assert fmt_pct(-0.01, "ru") == "0,0%"
    assert fmt_pct(0, "ru", 1, signed=True) == "0,0%"
    for value in (None, float("nan"), float("inf"), "", "abc"):
        assert fmt_pct(value, "ru") == "н/д"
        assert fmt_pct(value, "kk") == "дерек жоқ"
        assert fmt_pct(value, "en") == "n/a"
    assert fmt_pct(0, "ru") == "0,0%"  # a real zero stays a zero


def test_html_report_follows_the_language(client):
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 400, "customer_count": 40, "risk_ratio": 0.1},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()
    m = exp["metrics_json"]
    share = m["true_positives"] / m["actual_risk_events"] * 100
    ru = client.get(f"/api/reports/{exp['id']}/export?format=html&lang=ru").text
    en = client.get(f"/api/reports/{exp['id']}/export?format=html&lang=en").text
    kk = client.get(f"/api/reports/{exp['id']}/export?format=html&lang=kk").text
    assert f'<div class="val">{fmt_pct(share, "ru")}</div>' in ru and "," in fmt_pct(share, "ru")
    assert f'<div class="val">{fmt_pct(share, "kk")}</div>' in kk
    assert f'<div class="val">{fmt_pct(share, "en")}</div>' in en and "." in fmt_pct(share, "en")


def test_missing_shift_gain_reads_unavailable_in_the_report(client):
    """'vs baseline under the shift' without a stored gain: "н/д" / "дерек жоқ" / "n/a", not "—" or "+0,0"."""
    import copy

    from app.database import get_db
    from app.main import app
    from app.models import EvolutionRun
    from app.services.reports import shift_gain_class

    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 1000, "customer_count": 100, "risk_ratio": 0.05},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()
    evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    val = client.post(
        "/api/evolution/validate", json={"evolution_run_id": evo["id"], "candidate_key": evo["selected_candidate_key"]}
    ).json()
    assert val["comparison_json"]["adversarial_shift"]["status"] == "evaluated"

    db = next(app.dependency_overrides[get_db]())
    run = db.get(EvolutionRun, val["id"])
    cj = copy.deepcopy(run.comparison_json)
    cj["adversarial_shift"]["recall_gain_vs_baseline_shifted"] = None
    run.comparison_json = cj
    db.commit()
    db.close()

    for lang, na in (("ru", "н/д"), ("kk", "дерек жоқ"), ("en", "n/a")):
        doc = client.get(f"/api/reports/{val['final_candidate_experiment_id']}/export?format=html&lang={lang}").text
        assert f'К базе на сдвиге</div><div class="val ">{na}</div>' in doc, lang
    assert shift_gain_class("improved", 0.9, None) == ""
    assert fmt_pct(None, "ru", 1, signed=True, unit=" п.п.") == "н/д"
