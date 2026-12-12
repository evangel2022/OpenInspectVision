"""Pydantic wire models for the Phase 3 business API."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

TaskStatusT = Literal["scheduled", "running", "paused", "completed", "interrupted", "failed", "cancelled"]
EventSeverityT = Literal["critical", "major", "minor", "info"]
EventStatusT = Literal["open", "acknowledged", "resolved", "false_positive"]
ProvenanceT = Literal["model_inference", "manual", "simulation"]


# ------------------------------------------------------------------- tasks
class TaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    sourceId: Optional[str] = None
    modelId: Optional[str] = None
    configuration: dict[str, Any] = Field(default_factory=dict)
    operator: str = Field(default="local", max_length=64)
    provenance: ProvenanceT = "manual"


class TaskUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)
    sourceId: Optional[str] = None
    modelId: Optional[str] = None
    configuration: Optional[dict[str, Any]] = None


class TaskStartRequest(BaseModel):
    sourceId: Optional[str] = None
    modelId: Optional[str] = None
    backend: str = "auto"
    targetFps: float = Field(default=0.0, ge=0.0, le=120.0)
    queueCapacity: int = Field(default=3, ge=1, le=64)
    loop: bool = False


class TaskStopRequest(BaseModel):
    status: Literal["completed", "cancelled", "interrupted"] = "completed"
    reason: Optional[str] = Field(default=None, max_length=500)


class TaskOut(BaseModel):
    id: str
    code: str
    name: str
    description: str
    sourceId: Optional[str]
    modelId: Optional[str]
    status: TaskStatusT
    configuration: dict[str, Any]
    createdAt: str
    updatedAt: str
    startedAt: Optional[str]
    completedAt: Optional[str]
    currentRunId: Optional[str]
    operator: str
    provenance: ProvenanceT


# ------------------------------------------------------------------ events
class EventAcknowledge(BaseModel):
    operator: str = Field(default="local", max_length=64)
    note: Optional[str] = Field(default=None, max_length=1000)


class EventResolve(BaseModel):
    operator: str = Field(default="local", max_length=64)
    note: str = Field(min_length=1, max_length=1000)


class EventManualCreate(BaseModel):
    severity: EventSeverityT
    category: str = Field(default="manual", max_length=60)
    description: str = Field(min_length=1, max_length=2000)
    eventType: str = Field(default="manual_finding", max_length=60)
    taskId: Optional[str] = None
    sourceId: Optional[str] = None
    operator: str = Field(default="local", max_length=64)


class EventOut(BaseModel):
    id: str
    code: str
    taskId: Optional[str]
    runId: Optional[str]
    eventType: str
    severity: EventSeverityT
    category: str
    confidence: Optional[float]
    description: str
    sourceId: Optional[str]
    sourceName: Optional[str]
    frameId: Optional[int]
    timestamp: str
    provenance: ProvenanceT
    status: EventStatusT
    dedupeKey: Optional[str]
    acknowledgedAt: Optional[str]
    acknowledgedBy: Optional[str]
    resolvedAt: Optional[str]
    resolvedBy: Optional[str]
    resolutionNote: Optional[str]
    operator: Optional[str]
    detections: list[dict[str, Any]]
    createdAt: str


# -------------------------------------------------------------------- runs
class RunOut(BaseModel):
    id: str
    taskId: str
    sessionId: Optional[str]
    sourceId: Optional[str]
    sourceName: Optional[str]
    modelId: Optional[str]
    backend: Optional[str]
    status: Literal["running", "paused", "completed", "stopped", "interrupted", "failed"]
    startTime: str
    endTime: Optional[str]
    elapsedSeconds: Optional[float]
    processedFrames: int
    droppedFrames: int
    failedFrames: int
    averageFps: Optional[float]
    p50LatencyMs: Optional[float]
    p95LatencyMs: Optional[float]
    p95E2eMs: Optional[float]
    modelLoadMs: Optional[float]
    eventsTotal: int
    eventsOpen: int
    eventsBySeverity: dict[str, int]
    resultSummary: dict[str, Any]
    errorSummary: Optional[str]
    provenance: ProvenanceT


# ---------------------------------------------------------------------- api
class PageMeta(BaseModel):
    total: int
    limit: int
    offset: int
    page: int
    pages: int


class TaskPage(BaseModel):
    items: list[TaskOut]
    meta: PageMeta


class EventPage(BaseModel):
    items: list[EventOut]
    meta: PageMeta


class RunPage(BaseModel):
    items: list[RunOut]
    meta: PageMeta

class BackupRestoreRequest(BaseModel):
    fileName: str = Field(min_length=1, max_length=255)
    confirm: bool = False