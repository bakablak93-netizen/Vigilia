"""
Test session setup: point the application at a throwaway SQLite database.

TestClient(app) runs the FastAPI lifespan, which calls init_db() and seeds defaults on whatever
VIGILIA_DATABASE_URL resolves to. Without this, tests would write to the working backend/vigilia.db.
conftest.py is imported before any test module, so the override is in place before app.config
reads (and caches) the settings.
"""

import os
from pathlib import Path
import shutil
import sys
import tempfile

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

_TMP_DIR = Path(tempfile.mkdtemp(prefix="vigilia_tests_"))
os.environ["VIGILIA_DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'vigilia_test.db').as_posix()}"


def pytest_sessionstart(session):
    from app.config import get_settings

    db_url = get_settings().database_url
    assert db_url.startswith(f"sqlite:///{_TMP_DIR.as_posix()}"), (
        f"Tests must not run against the working database, got {db_url}"
    )


def pytest_sessionfinish(session, exitstatus):
    try:
        from app.database import engine

        engine.dispose()
    except Exception:
        pass
    shutil.rmtree(_TMP_DIR, ignore_errors=True)
