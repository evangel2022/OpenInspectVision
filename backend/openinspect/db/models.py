"""Domain entities for the persisted inspection workflow (Phase 3).

Plain dataclasses mirroring the SQLite rows; repositories convert between
``sqlite3.Row`` and these types, and the API layer converts them to Pydantic
models (``openinspect/schemas/business.py``). ``to_dict()`` produces the exact
JSON shape the frontend consumes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Optional

TaskStatus = Literal["scheduled", "running", "paused", "completed", "interrupted", "failed", "cancelled"]
RunStatus = Literal["running", "paused", "completed", "stopped", "interrupted", "failed"]
EventSeverity = Literal["critical", "major", "minor", "info"]
EventStatus = Literal["open", "acknowledged", "resolved", "false_positive"]
BusinessProvenance = Literal["model_inference", "manual", "simulation"]

TASK_STATUSES: tuple[str, ...] = ("scheduled", "running", "paused", "completed", "interrupted", "failed", "cancelled")
RUN_STATUSES: tuple[str, ...] = ("running", "paused", "completed", "stopped", "interrupted", "failed")
EVENT_SEVERITIES: tuple[str, ...] = ("critical", "major", "minor", "info")
EVENT_STATUSES: tuple[str, ...] = ("open", "acknowledged", "resolved", "false_positive")
PROVENANCE_VALUES: tuple[str, ...] = ("model_inference", "manual", "simulation")

#: Allowed task state transitions (enforced by TaskService).
TASK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("running", "cancelled"),
    "running": ("paused", "completed", "interrupted", "failed", "cancelled"),
    "paused": ("running", "completed", "interrupted", "cancelled"),
    "interrupted": ("running", "completed", "cancelled"),
    "completed": (),
    "failed": (),
    "cancelled": (),
}


def utcnow_iso() -> str:
    """ISO-8601 timestamp with local offset and millisecond precision."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


@dataclass
class InspectionTask:
    id: str
    code: str
    name: str
    description: str = ""
    source_id: Optional[str] = None
    model_id: Optional[str] = None
    status: str = "scheduled"
    configuration: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    current_run_id: Optional[str] = None
    operator: str = "local"
    provenance: str = "manual"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "description": self.description,
            "sourceId": self.source_id,
            "modelId": self.model_id,
            "status": self.status,
            "configuration": self.configuration,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "startedAt": self.started_at,
            "completedAt": self.completed_at,
            "currentRunId": self.current_run_id,
            "operator": self.operator,
            "provenance": self.provenance,
        }


@dataclass
class InspectionRun:
    id: str
    task_id: str
    session_id: Optional[str] = None
    source_id: Optional[str] = None
    source_name: Optional[str] = None
    model_id: Optional[str] = None
    backend: Optional[str] = None
    status: str = "running"
    start_time: str = ""
    end_time: Optional[str] = None
    elapsed_seconds: Optional[float] = None
    processed_frames: int = 0
    dropped_frames: int = 0
    failed_frames: int = 0
    average_fps: Optional[float] = None
    p50_latency_ms: Optional[float] = None
    p95_latency_ms: Optional[float] = None
    p95_e2e_ms: Optional[float] = None
    model_load_ms: Optional[float] = None
    events_total: int = 0
    events_open: int = 0
    events_by_severity: dict[str, int] = field(default_factory=dict)
    result_summary: dict[str, Any] = field(default_factory=dict)
    error_summary: Optional[str] = None
    provenance: str = "model_inference"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "taskId": self.task_id,
            "sessionId": self.session_id,
            "sourceId": self.source_id,
            "sourceName": self.source_name,
            "modelId": self.model_id,
            "backend": self.backend,
            "status": self.status,
            "startTime": self.start_time,
            "endTime": self.end_time,
            "elapsedSeconds": self.elapsed_seconds,
            "processedFrames": self.processed_frames,
            "droppedFrames": self.dropped_frames,
            "failedFrames": self.failed_frames,
            "averageFps": self.average_fps,
            "p50LatencyMs": self.p50_latency_ms,
            "p95LatencyMs": self.p95_latency_ms,
            "p95E2eMs": self.p95_e2e_ms,
            "modelLoadMs": self.model_load_ms,
            "eventsTotal": self.events_total,
            "eventsOpen": self.events_open,
            "eventsBySeverity": self.events_by_severity,
            "resultSummary": self.result_summary,
            "errorSummary": self.error_summary,
            "provenance": self.provenance,
        }


@dataclass
class InspectionEvent:
    id: str
    code: str
    task_id: Optional[str] = None
    run_id: Optional[str] = None
    event_type: str = "object_detected"
    severity: str = "info"
    category: str = "object-detection"
    confidence: Optional[float] = None
    description: str = ""
    source_id: Optional[str] = None
    source_name: Optional[str] = None
    frame_id: Optional[int] = None
    timestamp: str = ""
    provenance: str = "model_inference"
    status: str = "open"
    dedupe_key: Optional[str] = None
    acknowledged_at: Optional[str] = None
    acknowledged_by: Optional[str] = None
    resolved_at: Optional[str] = None
    resolved_by: Optional[str] = None
    resolution_note: Optional[str] = None
    operator: Optional[str] = None
    detections: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "taskId": self.task_id,
            "runId": self.run_id,
            "eventType": self.event_type,
            "severity": self.severity,
            "category": self.category,
            "confidence": self.confidence,
            "description": self.description,
            "sourceId": self.source_id,
            "sourceName": self.source_name,
            "frameId": self.frame_id,
            "timestamp": self.timestamp,
            "provenance": self.provenance,
            "status": self.status,
            "dedupeKey": self.dedupe_key,
            "acknowledgedAt": self.acknowledged_at,
            "acknowledgedBy": self.acknowledged_by,
            "resolvedAt": self.resolved_at,
            "resolvedBy": self.resolved_by,
            "resolutionNote": self.resolution_note,
            "operator": self.operator,
            "detections": self.detections,
            "createdAt": self.created_at,
        }


@dataclass
class ModelRecord:
    id: str
    name: str
    version: str
    format: str
    model_path: str
    sha256: str
    license: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    # --- Phase 4 (schema v2): verification state -------------------------------
    source_url: str = ""
    status: str = "unverified"
    integrity_ok: bool = False
    license_ok: bool = False
    size_bytes: Optional[int] = None
    last_verified_at: Optional[str] = None
    last_loaded_at: Optional[str] = None
    last_error: Optional[str] = None
    verification: dict[str, Any] = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return self.status == "present" and self.integrity_ok and self.license_ok

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "format": self.format,
            "modelPath": self.model_path,
            "sha256": self.sha256,
            "license": self.license,
            "metadata": self.metadata,
            "createdAt": self.created_at,
            "sourceUrl": self.source_url,
            "status": self.status,
            "integrityOk": self.integrity_ok,
            "licenseOk": self.license_ok,
            "usable": self.usable,
            "sizeBytes": self.size_bytes,
            "lastVerifiedAt": self.last_verified_at,
            "lastLoadedAt": self.last_loaded_at,
            "lastError": self.last_error,
            "verification": self.verification,
        }


@dataclass
class EventEvidence:
    id: str
    event_id: str
    kind: str
    mime: str
    path: str
    width: Optional[int] = None
    height: Optional[int] = None
    size_bytes: Optional[int] = None
    caption: str = ""
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "eventId": self.event_id,
            "kind": self.kind,
            "mime": self.mime,
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "sizeBytes": self.size_bytes,
            "caption": self.caption,
            "createdAt": self.created_at,
            "url": f"/api/v1/events/{self.event_id}/evidence/{self.id}",
        }


# ------------------------------------------------------------------ row mappers
def task_from_row(row) -> InspectionTask:  # noqa: ANN001
    return InspectionTask(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        description=row["description"],
        source_id=row["source_id"],
        model_id=row["model_id"],
        status=row["status"],
        configuration=_loads(row["configuration"], {}),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        current_run_id=row["current_run_id"],
        operator=row["operator"],
        provenance=row["provenance"],
    )


def run_from_row(row) -> InspectionRun:  # noqa: ANN001
    return InspectionRun(
        id=row["id"],
        task_id=row["task_id"],
        session_id=row["session_id"],
        source_id=row["source_id"],
        source_name=row["source_name"],
        model_id=row["model_id"],
        backend=row["backend"],
        status=row["status"],
        start_time=row["start_time"],
        end_time=row["end_time"],
        elapsed_seconds=row["elapsed_seconds"],
        processed_frames=row["processed_frames"],
        dropped_frames=row["dropped_frames"],
        failed_frames=row["failed_frames"],
        average_fps=row["average_fps"],
        p50_latency_ms=row["p50_latency_ms"],
        p95_latency_ms=row["p95_latency_ms"],
        p95_e2e_ms=row["p95_e2e_ms"],
        model_load_ms=row["model_load_ms"],
        events_total=row["events_total"],
        events_open=row["events_open"],
        events_by_severity=_loads(row["events_by_severity"], {}),
        result_summary=_loads(row["result_summary"], {}),
        error_summary=row["error_summary"],
        provenance=row["provenance"],
    )


def event_from_row(row) -> InspectionEvent:  # noqa: ANN001
    return InspectionEvent(
        id=row["id"],
        code=row["code"],
        task_id=row["task_id"],
        run_id=row["run_id"],
        event_type=row["event_type"],
        severity=row["severity"],
        category=row["category"],
        confidence=row["confidence"],
        description=row["description"],
        source_id=row["source_id"],
        source_name=row["source_name"],
        frame_id=row["frame_id"],
        timestamp=row["timestamp"],
        provenance=row["provenance"],
        status=row["status"],
        dedupe_key=row["dedupe_key"],
        acknowledged_at=row["acknowledged_at"],
        acknowledged_by=row["acknowledged_by"],
        resolved_at=row["resolved_at"],
        resolved_by=row["resolved_by"],
        resolution_note=row["resolution_note"],
        operator=row["operator"],
        detections=_loads(row["detections"], []),
        created_at=row["created_at"],
    )


def model_from_row(row) -> ModelRecord:  # noqa: ANN001
    keys = row.keys()
    return ModelRecord(
        id=row["id"],
        name=row["name"],
        version=row["version"],
        format=row["format"],
        model_path=row["model_path"],
        sha256=row["sha256"],
        license=row["license"],
        metadata=_loads(row["metadata"], {}),
        created_at=row["created_at"],
        source_url=row["source_url"] if "source_url" in keys else "",
        status=row["status"] if "status" in keys else "unverified",
        integrity_ok=bool(row["integrity_ok"]) if "integrity_ok" in keys else False,
        license_ok=bool(row["license_ok"]) if "license_ok" in keys else False,
        size_bytes=row["size_bytes"] if "size_bytes" in keys else None,
        last_verified_at=row["last_verified_at"] if "last_verified_at" in keys else None,
        last_loaded_at=row["last_loaded_at"] if "last_loaded_at" in keys else None,
        last_error=row["last_error"] if "last_error" in keys else None,
        verification=_loads(row["verification"], {}) if "verification" in keys else {},
    )


def evidence_from_row(row) -> EventEvidence:  # noqa: ANN001
    return EventEvidence(
        id=row["id"],
        event_id=row["event_id"],
        kind=row["kind"],
        mime=row["mime"],
        path=row["path"],
        width=row["width"],
        height=row["height"],
        size_bytes=row["size_bytes"],
        caption=row["caption"],
        created_at=row["created_at"],
    )
