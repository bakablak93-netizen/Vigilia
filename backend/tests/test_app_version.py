"""The application version has one source (APP_VERSION in app/config.py) and every surface shows it."""

from pathlib import Path
import re
import subprocess
import sys

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))

from app.config import APP_TITLE, APP_VERSION, get_settings  # noqa: E402
from app.main import app  # noqa: E402


def test_api_docs_and_health_use_app_version():
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        openapi = client.get("/openapi.json").json()
    assert health["version"] == APP_VERSION
    assert health["service"] == APP_TITLE
    assert openapi["info"]["version"] == APP_VERSION
    assert openapi["info"]["title"] == APP_TITLE
    assert get_settings().app_name == APP_TITLE


def test_service_manager_and_bat_read_the_same_line():
    out = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "vigilia_service_manager.py"), "version"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert out == APP_VERSION
    # The .bat files parse 'APP_VERSION = "<x>"' with findstr /b; keep that exact shape.
    cfg = (REPO / "backend" / "app" / "config.py").read_text(encoding="utf-8")
    assert re.search(r'^APP_VERSION = "[^"]+"$', cfg, re.M)


def test_no_hardcoded_version_labels_left():
    files = [
        REPO / "START_WINDOWS.bat",
        REPO / "STOP_WINDOWS.bat",
        REPO / "scripts" / "vigilia_service_manager.py",
        REPO / "backend" / "app" / "services" / "reports.py",
        REPO / "backend" / "app" / "config.py",
    ]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"VIGILIA \d+\.\d+", text), f
