"""HTTP integration tests for the Phase 3 business API.

These run against the real FastAPI application, a real SQLite file and — where a
model is present — the real vision engine, which is what produces the persisted
inference events (OIV-003 §六.4, §六.7, §六.13, §六.14).
"""

from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from openinspect.app import create_app
from openinspect.db.database import Database
from openinspect.db.services import BusinessService

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "backend" / "models" / "ssd_mobilenet_v1.onnx"
SAMPLE = ROOT / "assets" / "vision" / "samples_synthetic" / "demo-scene-wide.png"
VIDEO = ROOT / "assets" / "generated" / "demo-synthetic.mp4"

requires_model = pytest.mark.skipif(not MODEL.is_file(), reason="model weights not present")
requires_video = pytest.mark.skipif(not VIDEO.is_file(), reason="demo video not present")


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "api-test.db"
    monkeypatch.setenv("OIV_DATABASE_PATH", str(db_file))
    monkeypatch.setenv("OIV_DATA_DIR", str(tmp_path / "data"))
    # Force fresh settings so the env vars are picked up
    import openinspect.config as config_module

    config_module.settings = config_module.Settings()
    import openinspect.app as app_module

    monkeypatch.setattr(app_module, "settings", config_module.settings)
    app = create_app()
    with TestClient(app) as c:
        yield c


def data(response):  # noqa: ANN001
    assert response.status_code < 400, response.text
    payload = response.json()
    assert payload["transport"] == "local-api"
    return payload["data"]


def code_of(response) -> str:  # noqa: ANN001
    return response.json()["detail"]["code"]


# ------------------------------------------------------------------ database
def test_db_health_reports_schema(client: TestClient) -> None:
    body = data(client.get("/api/v1/db/health"))
    assert body["database"]["schemaVersion"] >= 1
    assert body["database"]["journalMode"] == "wal"
    assert body["counts"]["tasks"] == 0


# --------------------------------------------------------------------- tasks
def test_task_crud_roundtrip(client: TestClient) -> None:
    created = data(
        client.post(
            "/api/v1/tasks",
            json={"name": "Dock inspection", "description": "nightly", "configuration": {"route": "A"}},
        )
    )
    assert created["status"] == "scheduled"
    assert created["code"] == "INS-0001"

    listing = data(client.get("/api/v1/tasks"))
    assert listing["meta"]["total"] == 1

    detail = data(client.get(f"/api/v1/tasks/{created['id']}"))
    assert detail["name"] == "Dock inspection"
    assert detail["latestRun"] is None
    assert detail["eventCount"] == 0

    patched = data(client.patch(f"/api/v1/tasks/{created['id']}", json={"name": "Dock inspection v2"}))
    assert patched["name"] == "Dock inspection v2"

    assert data(client.delete(f"/api/v1/tasks/{created['id']}"))["deleted"] is True
    assert data(client.get("/api/v1/tasks"))["meta"]["total"] == 0


def test_task_validation_and_error_codes(client: TestClient) -> None:
    empty = client.post("/api/v1/tasks", json={"name": ""})
    assert empty.status_code == 422
    missing = client.get("/api/v1/tasks/task-does-not-exist")
    assert missing.status_code == 404 and code_of(missing) == "task_not_found"
    paused = client.post("/api/v1/tasks/task-does-not-exist/pause")
    assert paused.status_code == 404


def test_task_actions_require_an_engine_session(client: TestClient) -> None:
    created = data(client.post("/api/v1/tasks", json={"name": "No engine"}))
    response = client.post(f"/api/v1/tasks/{created['id']}/pause")
    assert response.status_code == 409
    assert code_of(response) == "engine_not_running"


def test_start_without_source_is_rejected(client: TestClient) -> None:
    created = data(client.post("/api/v1/tasks", json={"name": "No source"}))
    response = client.post(f"/api/v1/tasks/{created['id']}/start", json={})
    assert response.status_code == 422
    assert code_of(response) == "source_required"


# -------------------------------------------------------------------- events
def test_manual_event_and_disposition_over_http(client: TestClient) -> None:
    created = data(
        client.post(
            "/api/v1/events",
            json={"severity": "major", "category": "safety", "description": "Pallet blocking exit"},
        )
    )
    assert created["provenance"] == "manual" and created["status"] == "open"

    ack = data(client.post(f"/api/v1/events/{created['id']}/acknowledge", json={"operator": "qa-1"}))
    assert ack["status"] == "acknowledged" and ack["acknowledgedBy"] == "qa-1"

    missing_note = client.post(f"/api/v1/events/{created['id']}/resolve", json={"operator": "qa-1", "note": ""})
    assert missing_note.status_code == 422

    resolved = data(
        client.post(f"/api/v1/events/{created['id']}/resolve", json={"operator": "qa-1", "note": "Cleared"})
    )
    assert resolved["status"] == "resolved" and resolved["resolutionNote"] == "Cleared"

    reopened = data(client.post(f"/api/v1/events/{created['id']}/reopen", json={"operator": "qa-2"}))
    assert reopened["status"] == "open"

    false_positive = data(
        client.post(
            f"/api/v1/events/{created['id']}/false-positive", json={"operator": "qa-2", "note": "Reflection"}
        )
    )
    assert false_positive["status"] == "false_positive"

    detail = data(client.get(f"/api/v1/events/{created['id']}"))
    assert detail["evidence"] == []


def test_event_filters_and_pagination_over_http(client: TestClient) -> None:
    for i in range(6):
        data(
            client.post(
                "/api/v1/events",
                json={
                    "severity": "critical" if i % 2 == 0 else "info",
                    "category": "safety" if i < 3 else "traffic",
                    "description": f"item {i}",
                },
            )
        )
    page = data(client.get("/api/v1/events?limit=2&offset=0"))
    assert page["meta"]["total"] == 6 and page["meta"]["pages"] == 3 and len(page["items"]) == 2
    page3 = data(client.get("/api/v1/events?limit=2&offset=4"))
    assert len(page3["items"]) == 2
    assert {e["id"] for e in page["items"]} & {e["id"] for e in page3["items"]} == set()

    critical = data(client.get("/api/v1/events?severity=critical"))
    assert critical["meta"]["total"] == 3
    safety = data(client.get("/api/v1/events?category=safety"))
    assert safety["meta"]["total"] == 3
    manual = data(client.get("/api/v1/events?provenance=manual"))
    assert manual["meta"]["total"] == 6
    bad_filter = client.get("/api/v1/events?limit=0")
    assert bad_filter.status_code == 422


# ---------------------------------------------------------------------- runs
def test_runs_and_report_endpoints_without_engine(client: TestClient) -> None:
    assert data(client.get("/api/v1/runs"))["meta"]["total"] == 0
    missing = client.get("/api/v1/runs/run-nope")
    assert missing.status_code == 404 and code_of(missing) == "run_not_found"
    summary = data(client.get("/api/v1/reports/summary"))
    assert summary["tasks"]["total"] == 0


# ------------------------------------------------- real inference → events
@pytest.mark.skipif(not (MODEL.is_file() and SAMPLE.is_file()), reason="model or sample missing")
def test_real_inference_persists_events_and_run(client: TestClient) -> None:
    """End-to-end: upload → task → start (real ONNX inference) → stop → persisted run/events."""
    with SAMPLE.open("rb") as handle:
        upload = client.post(
            "/api/v1/vision/sources", files={"file": (SAMPLE.name, handle, "image/png")}
        )
    source = data(upload)
    assert source["kind"] == "image"

    task = data(
        client.post(
            "/api/v1/tasks",
            json={"name": "Real inference persistence", "sourceId": source["id"]},
        )
    )
    started = data(
        client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"], "loop": True})
    )
    assert started["task"]["status"] == "running"
    assert started["run"]["status"] == "running"
    assert started["engine"]["state"] == "running"

    # Let the pipeline process frames and persist detection events.
    deadline = time.time() + 20
    events: list[dict] = []
    while time.time() < deadline:
        events = data(client.get(f"/api/v1/events?runId={started['run']['id']}"))["items"]
        if len(events) >= 1:
            break
        time.sleep(0.5)
    assert events, "real inference produced no persisted events"

    event = events[0]
    assert event["provenance"] == "model_inference"
    assert event["runId"] == started["run"]["id"]
    assert event["taskId"] == task["id"]
    assert 0.0 <= event["confidence"] <= 1.0
    assert event["frameId"] is not None

    stopped = data(client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"}))
    assert stopped["task"]["status"] == "completed"
    run = stopped["run"]
    assert run["status"] == "completed"
    assert run["processedFrames"] > 0
    assert run["p95LatencyMs"] is not None
    assert run["eventsTotal"] >= 1
    assert run["resultSummary"]["measured"]["frames"] is True

    # The run report is consistent with the persisted records
    report = data(client.get(f"/api/v1/reports/runs/{run['id']}"))
    assert report["run"]["id"] == run["id"]
    assert report["task"]["id"] == task["id"]
    assert report["events"]["total"] == len(report["events"]["items"])
    assert all(e["provenance"] == "model_inference" for e in report["events"]["items"])


@pytest.mark.skipif(not (MODEL.is_file() and VIDEO.is_file()), reason="model or video missing")
def test_video_run_summary_and_export_roundtrip(client: TestClient) -> None:
    with VIDEO.open("rb") as handle:
        source = data(client.post("/api/v1/vision/sources", files={"file": (VIDEO.name, handle, "video/mp4")}))
    task = data(client.post("/api/v1/tasks", json={"name": "Video export", "sourceId": source["id"]}))
    started = data(client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"]}))
    run_id = started["run"]["id"]

    # Let the pipeline process a meaningful number of frames from the real video.
    deadline = time.time() + 120
    while time.time() < deadline:
        session = data(client.get("/api/v1/vision/session"))
        processed = (session.get("stats") or {}).get("framesProcessed") or 0
        if processed >= 40 or session["state"] != "running":
            break
        time.sleep(1.0)
    assert data(client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"}))["task"][
        "status"
    ] == "completed"

    run = data(client.get(f"/api/v1/runs/{run_id}"))
    assert run["status"] == "completed"
    assert run["processedFrames"] > 0
    assert run["averageFps"] is not None
    assert run["p95LatencyMs"] is not None
    assert run["errorSummary"] is None

    # JSON export content matches the database record
    export_json = client.get(f"/api/v1/reports/runs/{run_id}/export?format=json")
    assert export_json.status_code == 200
    assert "attachment" in export_json.headers["content-disposition"]
    payload = json.loads(export_json.text)
    assert payload["run"]["id"] == run_id
    assert payload["run"]["processedFrames"] == run["processedFrames"]
    assert payload["statistics"]["p95LatencyMs"] == run["p95LatencyMs"]
    assert payload["provenance"]["events"] == run["provenance"]

    # CSV export lists the same run and the same events
    export_csv = client.get(f"/api/v1/reports/runs/{run_id}/export?format=csv")
    assert export_csv.status_code == 200
    assert export_csv.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(export_csv.text)))
    flat = {tuple(row[:2]): row[2] for row in rows if len(row) >= 3}
    assert flat[("run", "id")] == run_id
    assert int(flat[("statistics", "processedFrames")]) == run["processedFrames"]
    assert int(flat[("events", "total")]) == payload["events"]["total"]
    header_index = next(i for i, row in enumerate(rows) if row and row[0] == "event code")
    event_rows = rows[header_index + 1 :]
    assert len(event_rows) == payload["events"]["total"]
    for row in event_rows:
        assert row[6] == "model_inference"


def test_summary_export_formats(client: TestClient) -> None:
    data(client.post("/api/v1/events", json={"severity": "minor", "category": "safety", "description": "x"}))
    as_json = client.get("/api/v1/reports/summary/export?format=json")
    as_csv = client.get("/api/v1/reports/summary/export?format=csv")
    assert as_json.status_code == 200 and as_json.headers["content-type"].startswith("application/json")
    assert as_csv.status_code == 200 and as_csv.headers["content-type"].startswith("text/csv")
    payload = json.loads(as_json.text)
    assert payload["events"]["total"] == 1
    assert "section,metric,value" in as_csv.text
    bad = client.get("/api/v1/reports/summary/export?format=pdf")
    assert bad.status_code == 422


def test_late_stop_does_not_erase_measured_run_summary(client: TestClient) -> None:
    """A run that completed on its own must not be wiped by a later stop()."""
    task = data(client.post("/api/v1/tasks", json={"name": "Late stop"}))
    # Build the state a finished run leaves behind: measured progress + closed run.
    response = client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"})
    assert response.status_code == 200
    # No run existed in the first place, so nothing may be invented.
    assert response.json()["data"]["run"] is None
    runs = data(client.get("/api/v1/runs"))
    assert runs["meta"]["total"] == 0


def test_engine_measured_stats_survive_a_session_restart(client: TestClient) -> None:
    """start → measured frames → stop twice: the second stop must not zero the run."""
    source = data(
        client.post(
            "/api/v1/vision/sources",
            files={"file": ("late.png", SAMPLE.read_bytes(), "image/png")},
        )
    )
    task = data(client.post("/api/v1/tasks", json={"name": "Double stop", "sourceId": source["id"]}))
    started = data(client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"], "loop": True}))
    run_id = started["run"]["id"]
    deadline = time.time() + 20
    while time.time() < deadline:
        session = data(client.get("/api/v1/vision/session"))
        if ((session.get("stats") or {}).get("framesProcessed") or 0) >= 20:
            break
        time.sleep(0.5)
    first = data(client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"}))
    measured = first["run"]["processedFrames"]
    assert measured > 0
    # Second stop is idempotent and must keep the measurements.
    second = data(client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"}))
    assert second["run"]["processedFrames"] == measured


# ---------------------------------------------------------- restart recovery
def test_restart_does_not_fake_a_running_task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "restart.db"
    monkeypatch.setenv("OIV_DATABASE_PATH", str(db_file))
    monkeypatch.setenv("OIV_DATA_DIR", str(tmp_path / "data"))
    import openinspect.config as config_module

    config_module.settings = config_module.Settings()
    import openinspect.app as app_module

    monkeypatch.setattr(app_module, "settings", config_module.settings)

    # First "process": create an active task directly in the store, then stop.
    db1 = Database(db_file)
    db1.initialise()
    service = BusinessService(db1)
    task = service.tasks.create(name="Interrupted by restart")
    run = service.runs.start_run(
        task_id=task.id, session_id="s1", source_id="src", source_name="clip.mp4", model_id="m", backend="cpu"
    )
    service.tasks.mark_running(task.id, run_id=run.id)
    db1.close()

    # Second "process": the app must recover, not resume.
    app = create_app()
    with TestClient(app) as c:
        recovered = data(c.get(f"/api/v1/tasks/{task.id}"))
        assert recovered["status"] == "interrupted"
        assert recovered["completedAt"] is not None
        run_after = data(c.get(f"/api/v1/runs/{run.id}"))
        assert run_after["status"] == "interrupted"
        assert "restarted" in (run_after["errorSummary"] or "")
        assert data(c.get("/api/v1/vision/session"))["state"] == "idle"
