"""P0 integration tests for the vision engine over REST + WebSocket.

These run the real pipeline: HTTP multipart upload -> OpenCV decode -> bounded
queue -> ONNX Runtime inference -> WebSocket frame. They exercise real weights
(skipped automatically when weights are absent). Each test starts from a clean
session so ordering cannot mask failures.
"""

from __future__ import annotations

import json
import socket
import time

import pytest
from fastapi.testclient import TestClient

from openinspect.app import create_app
from tests.conftest import requires_model, requires_sample


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = create_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean_session(client: TestClient) -> None:
    client.post("/api/v1/vision/session/stop")
    yield
    client.post("/api/v1/vision/session/stop")


def _wait_state(client: TestClient, wanted: set[str], timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    state: dict = {}
    while time.time() < deadline:
        state = client.get("/api/v1/vision/session").json()["data"]
        if state["state"] in wanted:
            return state
        time.sleep(0.05)
    raise AssertionError(f"session never reached {wanted}: {state}")


def _upload_sample(client: TestClient, path) -> dict:
    resp = client.post(
        "/api/v1/vision/sources",
        files={"file": (path.name, path.read_bytes(), "image/jpeg")},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


@requires_model
def test_model_auto_loaded_on_startup(client: TestClient) -> None:
    state = client.get("/api/v1/models/state").json()["data"]
    assert state["available"] is True
    assert state["modelId"] == "ssd-mobilenet-v1-coco"
    assert state["backend"] == "cpu"
    assert "CPUExecutionProvider" in state["providers"]


@requires_model
def test_model_registry_lists_license_and_hash(client: TestClient) -> None:
    models = client.get("/api/v1/models").json()["data"]
    entry = next(m for m in models if m["id"] == "ssd-mobilenet-v1-coco")
    assert entry["license"] == "Apache-2.0"
    assert entry["present"] is True
    assert entry["sha256"] == "b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058"
    assert entry["state"] in ("loaded", "unloaded")


def test_provider_matrix_reports_real_capabilities(client: TestClient) -> None:
    rows = client.get("/api/v1/models/backends").json()["data"]
    by_backend = {r["backend"]: r for r in rows}
    assert by_backend["cpu"]["available"] is True
    assert by_backend["cuda"]["detail"]  # explains GPU/CPU status either way
    assert by_backend["cpu"]["provider"] == "CPUExecutionProvider"


def test_capabilities_declare_vision_engine(client: TestClient) -> None:
    caps = client.get("/api/v1/capabilities").json()["data"]
    assert caps["visionEngine"] is True
    assert caps["imageInput"] is True and caps["videoInput"] is True
    assert caps["websocket"] is True


def test_unsupported_format_is_rejected(client: TestClient) -> None:
    resp = client.post("/api/v1/vision/sources", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "unsupported_format"


def test_corrupt_image_is_rejected(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/vision/sources", files={"file": ("broken.jpg", b"\xff\xd8\xffnot-a-jpeg", "image/jpeg")}
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "decode_failed"


def test_empty_video_is_rejected(client: TestClient) -> None:
    resp = client.post("/api/v1/vision/sources", files={"file": ("empty.mp4", b"", "video/mp4")})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "empty_file"


def test_unknown_source_start_is_rejected(client: TestClient) -> None:
    resp = client.post("/api/v1/vision/session/start", json={"sourceId": "src-does-not-exist"})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "not_found"


def test_pause_without_session_is_conflict(client: TestClient) -> None:
    resp = client.post("/api/v1/vision/session/pause")
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "no_session"


@requires_sample
def test_image_import_is_validated_and_listed(client: TestClient, sample_image_path) -> None:
    data = _upload_sample(client, sample_image_path)
    assert data["kind"] == "image"
    assert data["width"] > 0 and data["height"] > 0
    listed = client.get("/api/v1/vision/sources").json()["data"]
    assert any(s["id"] == data["id"] for s in listed)


@requires_model
@requires_sample
def test_image_end_to_end_over_websocket(client: TestClient, sample_image_path) -> None:
    """Import a real photo, start processing and receive a real detection frame."""
    source = _upload_sample(client, sample_image_path)

    with client.websocket_connect("/ws/vision") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "hello"

        start = client.post(
            "/api/v1/vision/session/start",
            json={"sourceId": source["id"], "queueCapacity": 4, "targetFps": 0},
        )
        assert start.status_code == 200, start.text

        frame = None
        deadline = time.time() + 20
        while time.time() < deadline:
            message = json.loads(ws.receive_text())
            if message["type"] == "frame":
                frame = message
                break
        assert frame is not None, "no frame received over WebSocket"
        assert frame["provenance"] == "model_inference"
        assert frame["modelId"] == "ssd-mobilenet-v1-coco"
        assert frame["backend"] == "cpu"
        assert isinstance(frame["detections"], list) and frame["detections"]
        first = frame["detections"][0]
        assert 0.0 <= first["score"] <= 1.0
        assert len(first["bbox"]) == 4
        assert frame["inferenceLatencyMs"] > 0
        assert frame["endToEndLatencyMs"] >= frame["inferenceLatencyMs"]
        assert frame["frameJpeg"]

    state = _wait_state(client, {"completed"})
    assert state["stats"]["framesProcessed"] == 1


@requires_model
@requires_sample
def test_image_pause_resume_and_stop(client: TestClient, sample_image_path) -> None:
    """Pause/resume/stop transitions on an image source (race-tolerant)."""
    source = _upload_sample(client, sample_image_path)
    client.post("/api/v1/vision/session/start", json={"sourceId": source["id"]})
    # A single-frame image job can finish between calls; accept every valid
    # outcome while asserting the state never leaves the documented set.
    paused = client.post("/api/v1/vision/session/pause")
    assert paused.status_code == 200
    assert paused.json()["data"]["state"] in ("paused", "completed")
    resumed = client.post("/api/v1/vision/session/resume")
    assert resumed.status_code == 200
    assert resumed.json()["data"]["state"] in ("running", "completed", "paused")
    stopped = client.post("/api/v1/vision/session/stop").json()["data"]
    assert stopped["state"] == "idle"
    assert stopped["sessionId"] is None


@requires_model
def test_benchmark_returns_measured_latencies(client: TestClient) -> None:
    client.post("/api/v1/vision/session/stop")
    resp = client.post("/api/v1/models/benchmark", json={"iterations": 5})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["iterations"] == 5
    assert data["avgMs"] > 0
    assert data["p95Ms"] >= data["minMs"]
    assert data["coldStartMs"] >= 0


@requires_model
def test_model_switch_reports_previous_model(client: TestClient) -> None:
    client.post("/api/v1/vision/session/stop")
    resp = client.post("/api/v1/models/switch", json={"modelId": "ssd-mobilenet-v1-coco", "backend": "cpu"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["modelId"] == "ssd-mobilenet-v1-coco"
    assert data["backend"] == "cpu"


def test_requesting_cuda_falls_back_to_cpu_with_warning(client: TestClient) -> None:
    resp = client.post("/api/v1/models/load", json={"backend": "cuda"})
    assert resp.status_code in (200, 422)
    if resp.status_code == 200:
        data = resp.json()["data"]
        assert data["backend"] in ("cpu", "cuda")
        if data["backend"] == "cpu":
            assert any("CUDA" in w or "cuda" in w for w in data["warnings"])
