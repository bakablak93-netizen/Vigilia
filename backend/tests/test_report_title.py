"""The printable HTML report's tab title and heading follow the interface language (?lang=)."""

import re

from fastapi.testclient import TestClient

from test_comparison_scope import client  # noqa: F401  (fixture)

EXPECTED = {
    "ru": ("Отчёт VIGILIA #", "Анализ и проверка банковских антифрод-систем"),
    "kk": ("Есеп VIGILIA #", "Банктік антифрод-жүйелерді талдау және тексеру"),
    "en": ("Report VIGILIA #", "Analysis and verification of banking antifraud systems"),
}


def _title_and_h1(doc: str) -> tuple[str, str]:
    title = re.search(r"<title>(.*?)</title>", doc, re.S).group(1)
    h1 = re.search(r"<h1>(.*?)</h1>", doc, re.S).group(1)
    return title, h1


def test_report_title_and_heading_in_each_language(client: TestClient):  # noqa: F811
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 300, "customer_count": 30, "risk_ratio": 0.05},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()

    for lang, (title_start, tagline) in EXPECTED.items():
        doc = client.get(f"/api/reports/{exp['id']}/export?format=html&lang={lang}").text
        title, h1 = _title_and_h1(doc)
        assert title.startswith(f"{title_start}{exp['id']} — "), (lang, title)
        assert tagline in h1, (lang, h1)
        assert "Intelligent Bank Defense Laboratory" not in title + h1

    # No lang: Russian, as before.
    assert _title_and_h1(client.get(f"/api/reports/{exp['id']}/export?format=html").text)[0].startswith("Отчёт")
    assert client.get(f"/api/reports/{exp['id']}/export?format=html&lang=de").status_code == 422
