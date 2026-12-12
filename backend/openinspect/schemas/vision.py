"""FastAPI schemas for the vision API (mirror of openinspect.vision.types)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ProvenanceT = Literal["model_inference", "classical_cv", "replay", "simulation", "fixture", "none"]


class DetectionOut(BaseModel):
    classId: int
    label: str
    score: float
    bbox: tuple[float, float, float, float]


class FrameOut(BaseModel):
    frameId: int
    sourceId: str
    sourceFrameIndex: int
    timestamp: str
    inferenceStatus: Literal["ok", "no_detections", "error", "skipped"]
    detections: list[DetectionOut]
    inferenceLatencyMs: float
    endToEndLatencyMs: float
    metrics: dict[str, float]
    fps: float
    provenance: ProvenanceT
    droppedFrames: int
    queueDepth: int
    queueCapacity: int
    modelId: Optional[str] = None
    backend: Optional[str] = None
    error: Optional[str] = None
    frameJpeg: Optional[str] = Field(default=None, description="JPEG of the annotated frame (base64)")


class SessionState(BaseModel):
    sessionId: Optional[str] = None
    state: Literal["idle", "running", "paused", "stopped", "completed", "error"] = "idle"
    sourceId: Optional[str] = None
    modelId: Optional[str] = None
    backend: Optional[str] = None
    stats: Optional[dict[str, Any]] = None
    error: Optional[str] = None


class StartRequest(BaseModel):
    sourceId: str
    modelId: Optional[str] = None
    backend: Optional[str] = "auto"
    targetFps: float = Field(default=0.0, ge=0.0, le=120.0, description="0 = process as fast as the source allows")
    queueCapacity: int = Field(default=3, ge=1, le=64)
    loop: bool = Field(default=False, description="rewind a video source at EOF (long-running stability runs)")


class LoadModelRequest(BaseModel):
    modelId: Optional[str] = None
    backend: str = "auto"


class SwitchModelRequest(BaseModel):
    modelId: str
    backend: str = "auto"


class BenchmarkRequest(BaseModel):
    modelId: Optional[str] = None
    backend: Optional[str] = None
    iterations: int = Field(default=30, ge=1, le=500)


class SourceOut(BaseModel):
    id: str
    name: str
    kind: Literal["image", "video", "virtual"]
    width: int
    height: int
    fps: float
    durationSec: Optional[float]
    frameCount: Optional[int]
    fileName: str
    sizeBytes: int
    importedAt: str
    provenance: ProvenanceT


class DetectorOut(BaseModel):
    id: str
    name: str
    kind: Literal["model_inference", "classical_cv"]
    modelId: Optional[str]
    backend: str
    inputSize: str
    classes: list[str]


class ModelOut(BaseModel):
    id: str
    name: str
    version: str
    task: str
    format: str
    fileName: str
    classes: int
    license: str
    licenseUrl: str = ""
    source: str
    description: str = ""
    present: bool
    state: str
    backend: Optional[str] = None
    device: Optional[str] = None
    sizeMb: float
    inputShape: Optional[list[Any]] = None
    sha256: Optional[str] = None
    avgInferenceMs: Optional[float] = None
    p95InferenceMs: Optional[float] = None
    provenance: str = "model_inference"
