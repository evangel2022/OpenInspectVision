"""Phase 4 P0-2: input source pre-validation (OIV-004 §二.2).

Covers: unknown source, deleted file, unreadable file (permission / bad
content), unsupported format, and the runtime case where a validated file
disappears while the pipeline is running.
"""

from __future__ import annotations

import os
import stat
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "backend" / "models" / "ssd_mobilenet_v1.onnx"
VIDEO = ROOT / "assets" / "generated" / "demo-synthetic.mp4"
SAMPLE = ROOT / "assets" / "vision" / "samples_synthetic" / "demo-scene-wide.png"


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OIV_DATABASE_PATH", str(tmp_path / "src.db"))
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


def code_of(resp) -> str:  # noqa: ANN001
    return resp.json()["detail"]["code"]


def upload(client: TestClient, path: Path, name: str | None = None, mime: str = "video/mp4") -> dict:
    return data(client.post("/api/v1/vision/sources", files={"file": (name or path.name, path.read_bytes(), mime)}))


def start(client: TestClient, source_id: str) -> dict:  # noqa: ANN001
    task = data(client.post("/api/v1/tasks", json={"name": f"src {time.time()}", "sourceId": source_id}))
    return client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source_id, "loop": True})


def test_unknown_source_id_is_rejected_before_engine_start(client: TestClient) -> None:
    task = data(client.post("/api/v1/tasks", json={"name": "unknown source", "sourceId": "src-does-not-exist"}))
    response = client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": "src-does-not-exist"})
    assert response.status_code == 422
    assert code_of(response) == "source_unknown"
    # The task must not have entered a running state.
    assert data(client.get(f"/api/v1/tasks/{task['id']}"))["status"] == "scheduled"
    assert data(client.get("/api/v1/runs"))["meta"]["total"] == 0


def test_deleted_file_is_detected_before_start(client: TestClient) -> None:
    source = upload(client, VIDEO if VIDEO.is_file() else SAMPLE)
    store = client.app.state.vision.sources
    item = store.get(source["id"])
    assert item is not None
    item.path.unlink()  # simulate the operator removing the file
    task = data(client.post("/api/v1/tasks", json={"name": "deleted file", "sourceId": source["id"]}))
    response = client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"]})
    assert response.status_code == 422
    assert code_of(response) == "source_missing"
    assert data(client.get(f"/api/v1/tasks/{task['id']}"))["status"] == "scheduled"


def test_truncated_file_is_rejected(client: TestClient) -> None:
    source = upload(client, VIDEO if VIDEO.is_file() else SAMPLE)
    store = client.app.state.vision.sources
    item = store.get(source["id"])
    assert item is not None
    item.path.write_bytes(b"")  # emptied on disk after import
    task = data(client.post("/api/v1/tasks", json={"name": "empty file", "sourceId": source["id"]}))
    response = client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"]})
    assert response.status_code == 422
    assert code_of(response) == "source_unreadable"


def test_corrupted_content_is_rejected_with_decode_error(client: TestClient) -> None:
    source = upload(client, VIDEO if VIDEO.is_file() else SAMPLE)
    store = client.app.state.vision.sources
    item = store.get(source["id"])
    assert item is not None
    item.path.write_bytes(b"\x00\x01\x02\x03 not a decodable media file" * 100)
    task = data(client.post("/api/v1/tasks", json={"name": "corrupt", "sourceId": source["id"]}))
    response = client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"]})
    assert response.status_code == 422
    assert code_of(response) in {"decode_failed", "source_unreadable"}


def test_unsupported_extension_is_rejected(client: TestClient) -> None:
    # The importer rejects it too, but the pre-flight must also guard the stored path.
    source = upload(client, VIDEO if VIDEO.is_file() else SAMPLE)
    store = client.app.state.vision.sources
    item = store.get(source["id"])
    assert item is not None
    renamed = item.path.with_suffix(".txt")
    item.path.replace(renamed)
    item.path = renamed
    task = data(client.post("/api/v1/tasks", json={"name": "wrong ext", "sourceId": source["id"]}))
    response = client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"]})
    assert response.status_code == 422
    assert code_of(response) == "unsupported_format"


@pytest.mark.skipif(not MODEL.is_file() or not VIDEO.is_file(), reason="needs model + demo video")
def test_file_removed_after_start_is_handled_at_runtime(client: TestClient) -> None:
    """A source deleted *while running* must not crash the service."""
    source = upload(client, VIDEO)
    task = data(client.post("/api/v1/tasks", json={"name": "runtime removal", "sourceId": source["id"]}))
    response = client.post(f"/api/v1/tasks/{task['id']}/start", json={"sourceId": source["id"], "loop": True})
    assert response.status_code == 200, response.text
    run_id = response.json()["data"]["run"]["id"]
    time.sleep(2)  # let the pipeline open the capture
    store = client.app.state.vision.sources
    item = store.get(source["id"])
    assert item is not None
    try:
        item.path.unlink()
    except OSError:
        pass  # the decoder may still hold the handle on Windows
    time.sleep(1.5)
    # The service stays responsive regardless of whether the capture failed.
    assert client.get("/api/v1/system/health").status_code == 200
    session = data(client.get("/api/v1/vision/session"))
    assert session["state"] in ("running", "paused", "completed", "error", "idle")
    stopped = data(client.post(f"/api/v1/tasks/{task['id']}/stop", json={"status": "completed"}))
    assert stopped["task"]["status"] == "completed"
    run = data(client.get(f"/api/v1/runs/{run_id}"))
    assert run["status"] in ("completed", "interrupted", "failed")


def test_preflight_reports_dimensions(client: TestClient) -> None:
    source = upload(client, VIDEO if VIDEO.is_file() else SAMPLE)
    store = client.app.state.vision.sources
    info = store.preflight(source["id"])
    assert info["width"] > 0 and info["height"] > 0
    assert info["sizeBytes"] > 0
    assert info["sourceId"] == source["id"]
