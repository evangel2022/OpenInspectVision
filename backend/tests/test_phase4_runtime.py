"""Phase 4 runtime reliability: health checks, structured logs, shutdown, errors.

(OIV-004 §三.1–4, §九 "应用重启和异常退出测试")
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "backend" / "models" / "ssd_mobilenet_v1.onnx"


@pytest.fixture()
def app_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OIV_DATABASE_PATH", str(tmp_path / "runtime.db"))
    monkeypatch.setenv("OIV_DATA_DIR", str(tmp_path / "data"))
    import openinspect.config as config_module

    config_module.settings = config_module.Settings()
    import openinspect.app as app_module

    monkeypatch.setattr(app_module, "settings", config_module.settings)
    app = app_module.create_app()
    return app


def data(resp):  # noqa: ANN001
    assert resp.status_code < 400, resp.text
    return resp.json()["data"]


# ---------------------------------------------------------------- health §三.1
def test_startup_checks_cover_required_components(app_env) -> None:  # noqa: ANN001
    checks = app_env.state.startup_checks
    names = {c.name for c in checks}
    assert {
        "data-directory",
        "database",
        "input-directory",
        "model-directory",
        "vision-engine",
        "log-directory",
        "disk-space",
    } <= names
    by_name = {c.name: c for c in checks}
    assert by_name["data-directory"].status == "ok"
    assert by_name["database"].status == "ok"
    assert by_name["input-directory"].status == "ok"


def test_diagnostics_endpoint_reports_operational_state(app_env) -> None:  # noqa: ANN001
    with TestClient(app_env) as client:
        payload = data(client.get("/api/v1/system/diagnostics"))
        assert payload["status"] in ("ok", "warn", "fail")
        assert payload["checks"]
        assert payload["logs"]["ok"] is True
        assert "versions" in payload or "version" in payload
        models = payload["models"]
        assert models is not None and "models" in models


# ------------------------------------------------------------- log §三.5–6
def test_structured_log_file_is_written(app_env, tmp_path: Path) -> None:  # noqa: ANN001
    with TestClient(app_env) as client:
        client.get("/api/v1/system/health")
        log_file = Path(app_env.state.log_status["file"])
        assert log_file.is_file(), "log file was not created"
        text = log_file.read_text(encoding="utf-8", errors="replace")
        assert "startup check database: ok" in text
        assert "logging configured" in text
        # Format: timestamp LEVEL module message
        first = next(line for line in text.splitlines() if "INFO" in line or "WARNING" in line)
        assert first[:4].isdigit() and first[4] == "-" and "T" in first[:12]


def test_log_records_carry_task_and_error_context(app_env) -> None:  # noqa: ANN001
    from openinspect.logsetup import bind_context, clear_context

    log_file = Path(app_env.state.log_status["file"])
    with TestClient(app_env) as client:
        bind_context(task_id="INS-TEST-1", run_id="run-test-1")
        try:
            logging.getLogger("openinspect.test").warning(
                "simulated failure", extra={"error_code": "task_not_found"}
            )
        finally:
            clear_context()
        for handler in logging.getLogger().handlers:
            handler.flush()
        text = log_file.read_text(encoding="utf-8", errors="replace")
        line = next(l for l in text.splitlines() if "simulated failure" in l)
        assert "task_id=INS-TEST-1" in line
        assert "run_id=run-test-1" in line
        assert "error_code=task_not_found" in line


def test_log_rotation_configuration(app_env) -> None:  # noqa: ANN001
    from openinspect.logsetup import BACKUP_COUNT, MAX_BYTES, log_rotation_status

    status = log_rotation_status(Path(app_env.state.log_status["file"]).parent.parent)
    assert status["maxTotalBytes"] == MAX_BYTES * (BACKUP_COUNT + 1)
    assert status["diskGuardBytes"] > 0
    assert status["ok"] is True


# ------------------------------------------------------- graceful shutdown §三.2
def test_shutdown_releases_engine_and_websocket(app_env) -> None:  # noqa: ANN001
    with TestClient(app_env) as client:
        if MODEL.is_file():
            state = data(client.get("/api/v1/models/state"))
            assert state["state"] in ("loaded", "unloaded")
        hub = app_env.state.vision.hub
        assert hub.client_count == 0
    # After the lifespan exits the engine must be unloaded and the hub empty.
    assert app_env.state.vision.engine.state()["state"] in ("unloaded", "error")
    assert app_env.state.vision.hub.client_count == 0


def test_shutdown_marks_running_session_interrupted(app_env) -> None:  # noqa: ANN001
    """Stopping the service mid-run must leave the run 'interrupted', never 'running'."""
    if not MODEL.is_file():
        pytest.skip("model weights not present")
    video = ROOT / "assets" / "generated" / "demo-synthetic.mp4"
    if not video.is_file():
        pytest.skip("demo video not present")
    client = TestClient(app_env)
    with client:
        source = data(
            client.post("/api/v1/vision/sources", files={"file": ("clip.mp4", video.read_bytes(), "video/mp4")})
        )
        task = data(client.post("/api/v1/tasks", json={"name": "shutdown test", "sourceId": source["id"]}))
        started = data(
            client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"], "loop": True})
        )
        run_id = started["run"]["id"]
        deadline = time.time() + 25
        while time.time() < deadline:
            stats = data(client.get("/api/v1/vision/session")).get("stats") or {}
            if (stats.get("framesProcessed") or 0) >= 10:
                break
            time.sleep(0.3)
    # Lifespan exited -> database closed; re-open to inspect the persisted state.
    from openinspect.db.database import Database

    db = Database(Path(app_env.state.business.db.path))
    db.initialise()
    try:
        status = db.scalar("SELECT status FROM inspection_runs WHERE id = ?", (run_id,))
        task_status = db.scalar("SELECT status FROM inspection_tasks WHERE id = ?", (task["id"],))
    finally:
        db.close()
    assert status in ("interrupted", "completed", "stopped")
    assert task_status in ("interrupted", "completed", "cancelled")


# ------------------------------------------------------- unified errors §三.4
def test_error_responses_have_stable_shape(app_env) -> None:  # noqa: ANN001
    with TestClient(app_env) as client:
        cases = [
            ("GET", "/api/v1/tasks/task-missing", None, 404, "task_not_found"),
            ("GET", "/api/v1/events/evt-missing", None, 404, "event_not_found"),
            ("GET", "/api/v1/runs/run-missing", None, 404, "run_not_found"),
            ("POST", "/api/v1/tasks", {"name": ""}, 422, None),
            ("POST", "/api/v1/events", {"severity": "nonsense", "description": "x"}, 422, None),
        ]
        for method, path, body, status, code in cases:
            response = client.request(method, path, json=body)
            assert response.status_code == status, f"{path} -> {response.status_code}"
            payload = response.json()
            if code:
                assert payload["detail"]["code"] == code
                assert payload["detail"]["message"]
            else:
                # FastAPI validation errors are structured lists, not HTML.
                assert isinstance(payload["detail"], list)


def test_backup_restore_requires_confirm_over_http(app_env) -> None:  # noqa: ANN001
    with TestClient(app_env) as client:
        created = data(client.post("/api/v1/backups"))
        name = Path(created["fileName"]).name
        refusal = client.post("/api/v1/backups/restore", json={"fileName": name, "confirm": False})
        assert refusal.status_code == 409
        assert refusal.json()["detail"]["code"] == "restore_not_confirmed"
        listed = data(client.get("/api/v1/backups"))
        assert any(b["fileName"] == name for b in listed["backups"])
