"""The product is called VIGILIA everywhere a user sees it: the JSON report and the API docs (/docs)."""

from fastapi.testclient import TestClient

from app.config import APP_VERSION
from test_comparison_scope import client  # noqa: F401  (fixture)

OLD_NAME = "Intelligent Bank Defense Laboratory"


def test_api_docs_title_and_description_say_vigilia(client: TestClient):  # noqa: F811
    info = client.get("/openapi.json").json()["info"]
    assert info["title"] == f"VIGILIA {APP_VERSION}"
    assert info["description"].startswith("VIGILIA")
    assert OLD_NAME not in info["title"] + info["description"]
    docs = client.get("/docs").text
    assert f"VIGILIA {APP_VERSION}" in docs and OLD_NAME not in docs


def test_json_report_platform_is_vigilia(client: TestClient):  # noqa: F811
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 300, "customer_count": 30, "risk_ratio": 0.05},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()
    resp = client.get(f"/api/reports/{exp['id']}/export?format=json")
    assert resp.status_code == 200
    assert resp.json()["report_metadata"]["platform"] == f"VIGILIA {APP_VERSION}"
    assert OLD_NAME not in resp.text
