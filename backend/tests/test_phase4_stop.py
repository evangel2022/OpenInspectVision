"""Phase 4 P0-1: repeated / concurrent Stop must be idempotent (OIV-004 §二.1).

Every test runs against the real FastAPI app, a real SQLite file and the real
vision engine, so the assertions cover the actual stop path an operator uses.
"""

from __future__ import annotations

import concurrent.futures
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "backend" / "models" / "ssd_mobilenet_v1.onnx"
VIDEO = ROOT / "assets" / "generated" / "demo-synthetic.mp4"

requires_model = pytest.mark.skipif(not MODEL.is_file(), reason="model weights not present")


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OIV_DATABASE_PATH", str(tmp_path / "stop.db"))
    monkeypatch.setenv("OIV_DATA_DIR", str(tmp_path / "data"))
    import openinspect.config as config_module

    config_module.settings = config_module.Settings()
    import openinspect.app as app_module

    monkeypatch.setattr(app_module, "settings", config_module.settings)
    app = app_module.create_app()
    with TestClient(app) as c:
        yield c


def data(resp):  # noqa: ANN001
    assert resp.status_code < 400, resp.text
    return resp.json()["data"]


def make_source(client: TestClient) -> str:
    if VIDEO.is_file():
        payload, name, mime = VIDEO.read_bytes(), "clip.mp4", "video/mp4"
    else:
        sample = ROOT / "assets" / "vision" / "samples_synthetic" / "demo-scene-wide.png"
        payload, name, mime = sample.read_bytes(), "still.png", "image/png"
    source = data(client.post("/api/v1/vision/sources", files={"file": (name, payload, mime)}))
    return source["id"]


def start_task(client: TestClient, *, loop: bool = True) -> dict:
    source_id = make_source(client)
    task = data(client.post("/api/v1/tasks", json={"name": f"stop test {time.time()}", "sourceId": source_id}))
    started = data(
        client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source_id, "loop": loop})
    )
    return {"task": task, "started": started, "runId": started["run"]["id"]}


def wait_frames(client: TestClient, minimum: int = 15, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        stats = data(client.get("/api/v1/vision/session")).get("stats") or {}
        if (stats.get("framesProcessed") or 0) >= minimum:
            return
        time.sleep(0.3)
    raise AssertionError(f"pipeline did not reach {minimum} frames")


# ---------------------------------------------------------------- P0-1 tests
@requires_model
def test_repeated_stop_is_idempotent_and_preserves_measurements(client: TestClient) -> None:
    ctx = start_task(client)
    wait_frames(client)
    first = data(client.post(f"/api/v1/tasks/{ctx['task']['id']}/stop", json={"status": "completed"}))
    assert first["alreadyFinished"] is False
    assert first["outcome"] == "stopped"
    run = first["run"]
    assert run["status"] == "completed"
    assert run["processedFrames"] > 0
    assert run["p95LatencyMs"] is not None

    # Second and third stop: stable, no mutation, explicit flag.
    for _ in range(2):
        again = data(client.post(f"/api/v1/tasks/{ctx['task']['id']}/stop", json={"status": "completed"}))
        assert again["alreadyFinished"] is True
        assert again["outcome"] == "no-op"
        assert again["task"]["status"] == "completed"
        assert again["run"]["processedFrames"] == run["processedFrames"]
        assert again["run"]["averageFps"] == run["averageFps"]
        assert again["run"]["p95LatencyMs"] == run["p95LatencyMs"]
        assert again["run"]["status"] == "completed"


@requires_model
def test_stop_after_engine_finished_keeps_measured_summary(client: TestClient) -> None:
    """The pipeline may complete at EOF between start and Stop (regression: P0-1)."""
    ctx = start_task(client, loop=False)
    deadline = time.time() + 60
    while time.time() < deadline:
        state = data(client.get("/api/v1/vision/session"))["state"]
        if state not in ("running", "paused"):
            break
        time.sleep(0.5)
    stopped = data(client.post(f"/api/v1/tasks/{ctx['task']['id']}/stop", json={"status": "completed"}))
    assert stopped["run"]["processedFrames"] > 0
    again = data(client.post(f"/api/v1/tasks/{ctx['task']['id']}/stop", json={"status": "completed"}))
    assert again["alreadyFinished"] is True
    assert again["run"]["processedFrames"] == stopped["run"]["processedFrames"]


@requires_model
def test_concurrent_stop_requests_never_zero_statistics(client: TestClient) -> None:
    ctx = start_task(client)
    wait_frames(client)
    task_id = ctx["task"]["id"]

    def stop() -> dict:
        return data(client.post(f"/api/v1/tasks/{task_id}/stop", json={"status": "completed"}))

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: stop(), range(6)))

    # Exactly one request performed the transition; the rest are no-ops.
    outcomes = [r["outcome"] for r in results]
    assert outcomes.count("stopped") + outcomes.count("finalised") == 1
    assert outcomes.count("no-op") == len(results) - 1

    final_runs = {r["run"]["id"]: r["run"] for r in results}
    assert len(final_runs) == 1
    run = next(iter(final_runs.values()))
    assert run["status"] == "completed"
    assert run["processedFrames"] > 0
    assert run["p95LatencyMs"] is not None
    # Database agrees with every response (no state regression).
    stored = data(client.get(f"/api/v1/runs/{run['id']}"))
    assert stored["processedFrames"] == run["processedFrames"]
    assert stored["status"] == "completed"


@requires_model
def test_stop_then_cancel_does_not_regress_task_state(client: TestClient) -> None:
    ctx = start_task(client)
    wait_frames(client, 10)
    data(client.post(f"/api/v1/tasks/{ctx['task']['id']}/stop", json={"status": "completed"}))
    # Cancelling a completed task is rejected (stable error), not a silent rewrite.
    response = client.post(f"/api/v1/tasks/{ctx['task']['id']}/cancel")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_transition"
    task = data(client.get(f"/api/v1/tasks/{ctx['task']['id']}"))
    assert task["status"] == "completed"


@requires_model
def test_stop_on_scheduled_task_is_a_stable_noop(client: TestClient) -> None:
    task = data(client.post("/api/v1/tasks", json={"name": "never started"}))
    first = data(client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"}))
    # A scheduled task has no run: it is cancelled, and the response is explicit.
    assert first["alreadyFinished"] is False
    assert first["task"]["status"] == "cancelled"
    assert first["run"] is None
    second = data(client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"}))
    assert second["alreadyFinished"] is True
    assert second["task"]["status"] == "cancelled"


def test_task_locks_are_reference_counted() -> None:
    from openinspect.task_locks import TaskActionLocks

    locks = TaskActionLocks()
    with locks("task:a"):
        with locks("task:a"):  # re-entrant on the same thread
            pass
    with locks("task:b"):
        pass
    # Every scope released: no leaked entries.
    assert locks._locks == {}  # noqa: SLF001 - internal invariant under test
