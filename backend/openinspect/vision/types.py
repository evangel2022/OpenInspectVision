"""Typed data structures for the vision engine.

These dataclasses are the single source of truth for the wire contract exposed
by ``openinspect/routers/vision.py``. The REST schemas in
``openinspect/schemas/vision.py`` mirror them 1:1 (``to_dict`` produces the exact
JSON shape the frontend TypeScript types expect).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional

Provenance = Literal["model_inference", "classical_cv", "replay", "simulation", "fixture", "none"]

SourceKind = Literal["image", "video", "virtual"]
SessionState = Literal["idle", "running", "paused", "stopped", "completed", "error"]
DetectorKind = Literal["model_inference", "classical_cv"]
InferenceStatus = Literal["ok", "no_detections", "error", "skipped"]


@dataclass(frozen=True)
class BBox:
    """Normalised box in 0..1 image space: (x1, y1, x2, y2)."""

    x1: float
    y1: float
    x2: float
    y2: float

    def clamp(self) -> "BBox":
        x1 = min(max(self.x1, 0.0), 1.0)
        y1 = min(max(self.y1, 0.0), 1.0)
        x2 = min(max(self.x2, 0.0), 1.0)
        y2 = min(max(self.y2, 0.0), 1.0)
        return BBox(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))

    def as_list(self) -> list[float]:
        return [round(self.x1, 5), round(self.y1, 5), round(self.x2, 5), round(self.y2, 5)]


@dataclass(frozen=True)
class Detection:
    class_id: int
    label: str
    score: float
    bbox: BBox

    def to_dict(self) -> dict[str, Any]:
        return {
            "classId": self.class_id,
            "label": self.label,
            "score": round(float(self.score), 4),
            "bbox": self.bbox.as_list(),
        }


@dataclass
class SourceDescriptor:
    """A vision input that has been imported and validated.

    Container metadata is not always trustworthy: some WebM/VP8 muxers report a
    millisecond time base as both FPS and frame count (see OIV-008/OIV-009). The
    ``metadata*`` fields therefore record *where each value came from* and how
    much it should be trusted, instead of silently substituting a guess.

    Three frame counts are deliberately kept apart:

    * ``container_frame_count``  - what the container claims (may be wrong/absent)
    * ``decoded_frame_count``    - how many frames actually decoded during import
    * (runtime) ``framesProcessed`` - reported by the pipeline, never stored here
    """

    id: str
    name: str
    kind: SourceKind
    width: int
    height: int
    fps: float
    duration_sec: Optional[float]
    frame_count: Optional[int]
    file_name: str
    size_bytes: int
    imported_at: str
    provenance: Provenance = "model_inference"
    # --- metadata provenance (OIV-010 M3) -----------------------------------
    container_frame_count: Optional[int] = None
    decoded_frame_count: Optional[int] = None
    fps_source: str = "unknown"          # container | pts | unavailable
    frame_count_source: str = "unknown"  # container | pts | decoded | unavailable
    duration_source: str = "unknown"     # pts | container | unavailable
    metadata_confidence: str = "unknown"  # verified | estimated | unavailable
    metadata_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "durationSec": self.duration_sec,
            "frameCount": self.frame_count,
            "fileName": self.file_name,
            "sizeBytes": self.size_bytes,
            "importedAt": self.imported_at,
            "provenance": self.provenance,
            # additive fields (backwards compatible: existing clients ignore them)
            "containerFrameCount": self.container_frame_count,
            "decodedFrameCount": self.decoded_frame_count,
            "fpsSource": self.fps_source,
            "frameCountSource": self.frame_count_source,
            "durationSource": self.duration_source,
            "metadataConfidence": self.metadata_confidence,
            "metadataWarnings": list(self.metadata_warnings),
        }


@dataclass
class DetectorInfo:
    id: str
    name: str
    kind: DetectorKind
    model_id: Optional[str]
    backend: str
    input_size: str
    classes: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "modelId": self.model_id,
            "backend": self.backend,
            "inputSize": self.input_size,
            "classes": self.classes,
        }


@dataclass(frozen=True)
class FrameMetrics:
    """Per-frame timings, all measured with perf_counter_ns in the worker."""

    capture_latency_ms: float
    preprocessing_latency_ms: float
    inference_latency_ms: float
    postprocessing_latency_ms: float
    end_to_end_latency_ms: float
    queue_age_ms: float

    def to_dict(self) -> dict[str, float]:
        return {
            "captureLatencyMs": round(self.capture_latency_ms, 3),
            "preprocessingLatencyMs": round(self.preprocessing_latency_ms, 3),
            "inferenceLatencyMs": round(self.inference_latency_ms, 3),
            "postprocessingLatencyMs": round(self.postprocessing_latency_ms, 3),
            "endToEndLatencyMs": round(self.end_to_end_latency_ms, 3),
            "queueAgeMs": round(self.queue_age_ms, 3),
        }


@dataclass
class FrameResult:
    """One processed frame, transported over the WebSocket."""

    frame_id: int
    source_id: str
    source_frame_index: int
    timestamp: str
    inference_status: InferenceStatus
    detections: list[Detection]
    metrics: FrameMetrics
    fps: float
    provenance: Provenance
    dropped_frames: int = 0
    queue_depth: int = 0
    queue_capacity: int = 0
    model_id: Optional[str] = None
    backend: Optional[str] = None
    error: Optional[str] = None
    # Rendered frame (base64) attached by the pipeline for the WS stream.
    frame_jpeg_b64: Optional[str] = field(default=None, repr=False)
    # MIME type of the attached frame (H.264 access unit or JPEG).
    frame_mime: Optional[str] = None
    # Dimensions of the transported preview (may be smaller than the source when
    # the source exceeded the preview budget; detections stay normalised so the
    # client maps them onto whatever it displays).
    preview_width: Optional[int] = None
    preview_height: Optional[int] = None
    preview_scaled: bool = False
    # Set when the encoded preview still had to be discarded for transport.
    image_dropped: bool = False
    image_dropped_reason: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "frameId": self.frame_id,
            "sourceId": self.source_id,
            "sourceFrameIndex": self.source_frame_index,
            "timestamp": self.timestamp,
            "inferenceStatus": self.inference_status,
            "detections": [d.to_dict() for d in self.detections],
            "inferenceLatencyMs": self.metrics.inference_latency_ms,
            "endToEndLatencyMs": self.metrics.end_to_end_latency_ms,
            "metrics": self.metrics.to_dict(),
            "fps": round(self.fps, 2),
            "provenance": self.provenance,
            "droppedFrames": self.dropped_frames,
            "queueDepth": self.queue_depth,
            "queueCapacity": self.queue_capacity,
            "modelId": self.model_id,
            "backend": self.backend,
        }
        if self.error:
            payload["error"] = self.error
        if self.preview_width is not None and self.preview_height is not None:
            payload["previewWidth"] = self.preview_width
            payload["previewHeight"] = self.preview_height
            payload["previewScaled"] = self.preview_scaled
        if self.image_dropped:
            payload["imageDropped"] = True
            if self.image_dropped_reason:
                payload["imageDroppedReason"] = self.image_dropped_reason
        if self.frame_jpeg_b64:
            payload["frameJpeg"] = self.frame_jpeg_b64
            payload["frameMime"] = self.frame_mime or "image/jpeg"
        return payload
