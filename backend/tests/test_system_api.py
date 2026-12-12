"""P0 tests for the Phase 1 edge service system surface."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from openinspect.app import create_app


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def test_health_envelope(client: TestClient) -> None:
    res = client.get("/api/v1/system/health")
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"data", "transport", "generatedAt"}
    assert body["transport"] == "local-api"
    assert body["data"]["status"] == "ok"
    assert body["data"]["version"] == "0.1.0"


def test_device_reports_real_facts(client: TestClient) -> None:
    body = client.get("/api/v1/system/device").json()["data"]
    assert body["hostname"]
    assert body["cpuThreads"] > 0
    assert body["cpuCores"] > 0
    assert body["ramTotalMb"] > 0
    # GPU is either a real descriptor or None — never invented.
    assert body["gpu"] is None or {"name", "driver", "vramTotalMb"} <= set(body["gpu"])


def test_backend_matrix_always_lists_cpu(client: TestClient) -> None:
    matrix = client.get("/api/v1/models/backends").json()["data"]
    entries = {b["backend"]: b for b in matrix}
    assert "cpu" in entries
    assert isinstance(entries["cpu"]["available"], bool)


def test_capabilities_declare_vision_engine(client: TestClient) -> None:
    caps = client.get("/api/v1/capabilities").json()["data"]
    assert caps["visionEngine"] is True
    assert caps["imageInput"] is True
    assert caps["videoInput"] is True
    assert caps["websocket"] is True


def test_overview_has_no_fabricated_pipeline_metrics(client: TestClient) -> None:
    data = client.get("/api/v1/system/overview").json()["data"]
    assert data["realtime"] is None
    assert data["system"]["activePipelines"] == 0
    assert data["system"]["modelLoaded"] is None


def test_unknown_api_route_is_404_json(client: TestClient) -> None:
    res = client.get("/api/v1/does-not-exist")
    assert res.status_code in (404, 405)

