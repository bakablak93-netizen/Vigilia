"""Recommendation texts exist in RU, KZ and EN, rendered from the same measured parameters, without raw keys."""

from pathlib import Path
import re
import sys

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.rec_texts import TEMPLATES, norm_lang, render  # noqa: E402
from test_comparison_scope import _blackbox_step1, client, live_external_b  # noqa: E402,F401

RAW_KEYS = re.compile(
    r"\b(normal_activity|unusual_amount|new_recipient_risk|duplicate_payment|suspicious_sequence|"
    r"structuring_smurfing|account_takeover_ato|unusual_frequency|hypothesis_\w+|fp_\w+)\b"
)
KAZAKH_LETTERS = set("әғқңөұүһі")


def _check_texts(rec: dict) -> None:
    i18n = rec["i18n"]
    assert set(i18n) == {"ru", "kk", "en"}
    for lang in ("ru", "kk"):
        joined = " ".join(i18n[lang].values())
        assert not RAW_KEYS.search(joined), (lang, joined)
        assert re.search("[а-яА-Я]", joined), (lang, joined)
    assert KAZAKH_LETTERS & set(" ".join(i18n["kk"].values()).lower())
    assert not RAW_KEYS.search(" ".join(i18n["en"].values()))


def test_render_all_templates_in_all_languages():
    params = {
        "n": 3, "avg_score": "12.5", "threshold": "55.0", "ratio_span": "3.0–4.1", "old_thresh": "4.8",
        "signals_span": "1", "required": 2, "new_ctx": "1.7", "old_ctx": "2.2", "min_span": "7.5–9.3",
        "old_win": 5, "new_win": 15, "ops_span": "2", "new_thresh": "3", "old": "5.0", "new": "4.0",
        "slices_span": "3", "cum_span": "2.10", "fpr": "6.3%", "n_fp": 7, "rule": "duplicate_payment",
        "rule_precision": "40.0%", "n_near": 2, "n_fn": 5, "old_dt": "55.0", "scenario": "account_takeover_ato",
        "fn": 8, "risk": 8, "recall": "11.1%", "codes": ["TXN-1", "TXN-2"], "config": "ato_window_min=10", "fp": 2,
    }
    for key in TEMPLATES:
        for lang in ("ru", "kk", "en"):
            out = render(key, params, lang)
            text = " ".join(out.values())
            assert "{" not in text and not RAW_KEYS.search(text), (key, lang, text)
    ru = render("missed_amount_outliers", params, "ru")["explanation"]
    assert "3,0–4,1" in ru and "4,8" in ru  # decimal comma in Russian
    assert norm_lang("kz") == "kk" and norm_lang("xx") == "ru"


def test_internal_recommendations_carry_three_languages(client: TestClient):
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 1000, "customer_count": 100, "risk_ratio": 0.05},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post("/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id}).json()
    recs = client.get(f"/api/experiments/{exp['id']}?page=1&page_size=1").json()["recommendations"]
    assert recs
    for rec in recs:
        _check_texts(rec)
        # English is the historical text, kept in the legacy fields.
        assert rec["i18n"]["en"]["title"] == rec["title"]
        assert rec["i18n"]["en"]["explanation"] == rec["explanation"]

    page = client.get(f"/api/reports/{exp['id']}/export?format=html").text
    ru = recs[0]["i18n"]["ru"]
    assert ru["title"] in page and "Ожидаемый эффект:" in page
    assert ru["explanation"].split(".")[0] in page  # the measured explanation, not just the rule name
    assert "Изменения параметров:" in page
    report = client.get(f"/api/reports/{exp['id']}").json()
    assert report["recommendations"][0]["i18n"]["kk"]["title"] == recs[0]["i18n"]["kk"]["title"]


def test_black_box_recommendations_in_kazakh(client: TestClient, live_external_b):
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 1000, "customer_count": 100, "risk_ratio": 0.05},
    ).json()
    _, evo = _blackbox_step1(client, ds["id"])
    recs = evo["recommendations_json"]
    assert recs
    for rec in recs:
        _check_texts(rec)
    first = recs[0]["i18n"]["kk"]
    assert "сценарийін тексеруді күшейту" in first["title"]
