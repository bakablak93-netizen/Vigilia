"""START_WINDOWS.bat relies on the service manager waiting until every started service answers."""

from pathlib import Path
import importlib.util
import sys

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("vigilia_service_manager", REPO / "scripts" / "vigilia_service_manager.py")
sm = importlib.util.module_from_spec(spec)
sys.modules["vigilia_service_manager"] = sm
spec.loader.exec_module(sm)


def _patch_common(monkeypatch, tmp_path, health):
    monkeypatch.setattr(sm, "LOGS_DIR", tmp_path)
    monkeypatch.setattr(sm, "PIDS_FILE", tmp_path / "pids.json")
    monkeypatch.setattr(sm, "LAUNCHER_LOG", tmp_path / "launcher.log")
    monkeypatch.setattr(sm, "_find_python_exe", lambda: "python")
    monkeypatch.setattr(sm, "_find_npm_cmd", lambda: "npm.cmd")
    monkeypatch.setattr(sm, "get_listening_pids", lambda port: [])
    monkeypatch.setattr(sm, "get_process_name", lambda pid: "python.exe")
    monkeypatch.setattr(sm, "_spawn_independent_process", lambda svc: 4242)
    monkeypatch.setattr(sm.time, "sleep", lambda s: None)
    monkeypatch.setattr(sm, "probe_http_health", health)


def test_start_waits_until_every_service_answers(monkeypatch, tmp_path, capsys):
    calls = {"n": 0}

    def health(url, marker, timeout=2.0):
        calls["n"] += 1
        # Nothing answers before spawning; afterwards every service answers from the 4th probe on.
        ok = calls["n"] > 6
        return {"ok": ok, "status": 200 if ok else 0, "matches": ok, "error": "" if ok else "refused"}

    _patch_common(monkeypatch, tmp_path, health)
    assert sm.cmd_start(ready_timeout=30) == 0
    out = capsys.readouterr().out
    assert out.count("готов -> HTTP 200 OK") == 3


def test_start_fails_after_timeout_with_named_service(monkeypatch, tmp_path, capsys):
    def health(url, marker, timeout=2.0):
        ok = ":5173" not in url  # frontend never comes up
        return {"ok": False, "status": 0, "matches": False, "error": "refused"} if not ok else {
            "ok": True, "status": 200, "matches": True, "error": ""}

    clock = {"t": 1000.0}
    monkeypatch.setattr(sm.time, "time", lambda: clock.__setitem__("t", clock["t"] + 1.0) or clock["t"])
    _patch_common(monkeypatch, tmp_path, health)
    assert sm.cmd_start(ready_timeout=12) == 1
    out = capsys.readouterr().out
    assert "VIGILIA Frontend UI не ответил HTTP 200" in out and "за 12 с" in out
    assert "Ждём готовности" in out  # progress is printed while waiting


def test_version_action_prints_app_version(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["vigilia_service_manager.py", "version"])
    assert sm.main() == 0
    assert capsys.readouterr().out.strip() == sm.get_app_version() != "?"
