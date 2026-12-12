"""Bounded-queue frame pipeline with latest-frame drop policy.

Design (OIV-002 P0-2):

* A producer thread decodes frames (capture stage) and offers them to a
  **bounded** queue. When the queue is full the *oldest* frame is dropped and
  counted — the producer never blocks on a slow consumer.
* A consumer thread pops, preprocesses, runs inference, post-processes and
  publishes a :class:`FrameResult` for the current ``generation`` (the session).
* Pausing stops the consumer from taking new work (the decoder keeps its
  position); stopping bumps the generation, which causes any stale in-flight
  work to be discarded instead of published.
* Every stage is timed with ``perf_counter`` — nothing here estimates latency.
* All resources (capture handles, threads, queue) are released deterministically
  by :meth:`VideoPipeline.stop`.
"""

from __future__ import annotations

import base64
import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import cv2
import numpy as np

from .engine import InferenceEngine
from .h264 import FrameEncoder, encode_jpeg_b64
from .types import Detection, FrameMetrics, FrameResult

log = logging.getLogger(__name__)

# Box colours (RGB) shared with the frontend palette order.
COLORS = [
    (0.79, 0.14, 185 / 255),
    (0.74, 0.13, 252 / 255),
    (0.83, 0.15, 78 / 255),
    (0.72, 0.17, 152 / 255),
    (0.70, 0.20, 22 / 255),
    (0.75, 0.15, 320 / 255),
]
BOX_COLORS_BGR = [(int(r * 255), int(g * 255), int(b * 255)) for r, g, b in COLORS]


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


def encode_jpeg_b64(frame: np.ndarray, quality: int = 70) -> str:
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return base64.b64encode(buf.tobytes()).decode("ascii")


@dataclass
class _FramePacket:
    frame_id: int
    source_index: int
    frame: np.ndarray
    produced_at: float  # perf_counter at capture completion
    capture_ms: float  # measured decode duration of this frame
    source_ts: float  # seconds from the start of the source


@dataclass
class PipelineStats:
    session_id: str = ""
    state: str = "idle"
    fps: float = 0.0
    frames_processed: int = 0
    frames_dropped: int = 0
    frames_failed: int = 0
    queue_depth: int = 0
    queue_capacity: int = 0
    queue_max_depth: int = 0
    last_frame_id: int = 0
    started_at: Optional[str] = None
    source_id: Optional[str] = None
    model_id: Optional[str] = None
    backend: Optional[str] = None
    detection_count: int = 0
    loops: int = 0
    first_frame_at: Optional[str] = None
    updated_at: Optional[str] = None
    # Rolling latency windows (ms) — measured, not estimated.
    inference_ms_window: list[float] = field(default_factory=list)
    e2e_ms_window: list[float] = field(default_factory=list)
    queue_age_ms_window: list[float] = field(default_factory=list)
    dropped_history: list[int] = field(default_factory=list)

    def to_dict(self, window: int = 120) -> dict[str, Any]:
        return {
            "sessionId": self.session_id,
            "state": self.state,
            "fps": round(self.fps, 2),
            "framesProcessed": self.frames_processed,
            "framesDropped": self.frames_dropped,
            "framesFailed": self.frames_failed,
            "queueDepth": self.queue_depth,
            "queueCapacity": self.queue_capacity,
            "queueMaxDepth": self.queue_max_depth,
            "lastFrameId": self.last_frame_id,
            "startedAt": self.started_at,
            "sourceId": self.source_id,
            "modelId": self.model_id,
            "backend": self.backend,
            "detectionCount": self.detection_count,
            "firstFrameAt": self.first_frame_at,
            "updatedAt": self.updated_at,
            "inferenceLatencyMs": _summary(self.inference_ms_window[-window:]),
            "endToEndLatencyMs": _summary(self.e2e_ms_window[-window:]),
            "queueAgeMs": _summary(self.queue_age_ms_window[-window:]),
        }


def _summary(values: list[float]) -> dict[str, Optional[float]]:
    if not values:
        return {"avg": None, "p95": None, "max": None, "last": None}
    ordered = sorted(values)
    k = (len(ordered) - 1) * 0.95
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return {
        "avg": round(sum(values) / len(values), 3),
        "p95": round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 3),
        "max": round(ordered[-1], 3),
        "last": round(values[-1], 3),
    }


PublishFn = Callable[[FrameResult, Optional[str]], None]
ErrorFn = Callable[[str, str], None]


class VideoPipeline:
    """Runs one source through capture -> queue -> inference -> publish."""

    def __init__(
        self,
        engine: InferenceEngine,
        *,
        queue_capacity: int = 8,
        target_fps: float = 0.0,
        publish: PublishFn,
        on_error: Optional[ErrorFn] = None,
        jpeg_quality: int = 50,
        annotate: bool = True,
        prefer_h264: bool = False,
        loop: bool = False,
    ) -> None:
        if queue_capacity < 1:
            raise ValueError("queue_capacity must be >= 1")
        self.engine = engine
        self.queue: "queue.Queue[_FramePacket]" = queue.Queue(maxsize=queue_capacity)
        self.queue_capacity = queue_capacity
        self.publish = publish
        self.on_error = on_error
        self.jpeg_quality = jpeg_quality
        self.annotate = annotate
        self.loop = loop
        #: Still-image source: the decoded frame is cached and re-served every read.
        self._image_frame: "np.ndarray | None" = None
        self.encoder = FrameEncoder(prefer_h264=prefer_h264) if annotate else None

        self.session_id = f"sess-{int(time.time() * 1000):x}"
        # Target is expressed in *processed* frames per second. A file source is
        # decoded in a burst, so the producer must be paced to the inference
        # budget (default 20 fps, OIV-002 target is >= 15) instead of flooding
        # the bounded queue and forcing drop-oldest on every frame.
        self.target_fps = target_fps if target_fps and target_fps > 0 else 20.0
        self.stats = PipelineStats(
            session_id=self.session_id,
            queue_capacity=queue_capacity,
            state="idle",
            started_at=_now_iso(),
        )
        self._generation = 0
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._paused = threading.Event()  # set => paused
        self._threads: list[threading.Thread] = []
        self._cap: Optional[cv2.VideoCapture] = None
        self._frame_seq = 0
        self._first_frame_time: Optional[float] = None
        self._last_processed_time: Optional[float] = None
        self._fps_value = 0.0
        self._capture_done = False

    # ------------------------------------------------------------------ control
    def start(self, cap: cv2.VideoCapture, source_id: str, model_id: Optional[str], backend: Optional[str]) -> None:
        with self._lock:
            self._cap = cap
            self.stats.source_id = source_id
            self.stats.model_id = model_id
            self.stats.backend = backend
            self.stats.state = "running"
            self._generation += 1
            gen = self._generation
            self._stop_event.clear()
            self._paused.clear()
            self._capture_done = False
            self._threads = [
                threading.Thread(target=self._producer, args=(gen,), name=f"oiv-capture-{self.session_id}", daemon=True),
                threading.Thread(target=self._consumer, args=(gen,), name=f"oiv-infer-{self.session_id}", daemon=True),
            ]
            for t in self._threads:
                t.start()
        log.info("pipeline %s started (queue=%d, target_fps=%.1f)", self.session_id, self.queue_capacity, self.target_fps)

    def pause(self) -> None:
        with self._lock:
            if self.stats.state != "running":
                return
            self._paused.set()
            self.stats.state = "paused"
        log.info("pipeline %s paused", self.session_id)

    def resume(self) -> None:
        with self._lock:
            if self.stats.state != "paused":
                return
            self._paused.clear()
            self.stats.state = "running"
        log.info("pipeline %s resumed", self.session_id)

    def stop(self, timeout: float = 3.0) -> dict[str, Any]:
        """Stop all threads, release the capture handle and the queue contents."""
        with self._lock:
            already_finished = self.stats.state in ("completed", "error", "stopped")
            self._generation += 1  # invalidates any in-flight work
            self._stop_event.set()
            self._paused.clear()
            threads = list(self._threads)
            self._threads = []
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break
        for t in threads:
            t.join(timeout=timeout)
        with self._lock:
            if self._cap is not None:
                self._cap.release()
                self._cap = None
            self.stats.queue_depth = self.queue.qsize()
            self.stats.updated_at = _now_iso()
            if not already_finished:
                self.stats.state = "stopped"
        log.info(
            "pipeline %s %s (processed=%d dropped=%d)",
            self.session_id,
            self.stats.state,
            self.stats.frames_processed,
            self.stats.frames_dropped,
        )
        return self.stats.to_dict()

    @property
    def state(self) -> str:
        return self.stats.state

    def is_alive(self) -> bool:
        return any(t.is_alive() for t in self._threads)

    # ------------------------------------------------------------------ workers
    def _rewind(self) -> None:
        """Restart the source: seek videos to frame 0, re-decode still images from disk."""
        cap = self._cap
        if cap is None:
            return
        if self._image_frame is not None:
            return  # still-image source re-serves the cached frame below
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    def _read(self) -> tuple[bool, "np.ndarray | None"]:
        """Read one frame; a still image source re-serves its only frame."""
        if self._image_frame is not None:
            return True, self._image_frame
        assert self._cap is not None
        return self._cap.read()

    def _producer(self, gen: int) -> None:
        interval = 1.0 / self.target_fps if self.target_fps and self.target_fps > 0 else 0.0
        next_due = time.perf_counter()
        loops = 0
        try:
            while not self._stop_event.is_set() and gen == self._generation:
                if self._paused.is_set():
                    time.sleep(0.01)
                    continue
                assert self._cap is not None
                cap_start = time.perf_counter()
                ok, frame = self._read()
                cap_end = time.perf_counter()
                if not ok or frame is None:
                    # End of file (or a single-image source, which has exactly one
                    # frame). With loop enabled rewind instead of completing, so a
                    # still image can drive a continuous run.
                    if self.loop and not self._stop_event.is_set() and gen == self._generation:
                        self._rewind()
                        loops += 1
                        self.stats.loops = loops
                        time.sleep(0.01)  # a still image would otherwise spin hot
                        continue
                    self._finish_capture(gen)
                    return
                self._frame_seq += 1
                if self._first_frame_time is None:
                    self._first_frame_time = cap_end
                packet = _FramePacket(
                    frame_id=self._frame_seq,
                    source_index=self._frame_seq,
                    frame=frame,
                    produced_at=cap_end,
                    capture_ms=(cap_end - cap_start) * 1000.0,
                    source_ts=cap_end - (self._first_frame_time or cap_end),
                )
                self._offer(packet)
                if interval:
                    next_due += interval
                    sleep_for = next_due - time.perf_counter()
                    if sleep_for > 0:
                        time.sleep(sleep_for)
        except Exception as exc:  # noqa: BLE001 - surface pipeline errors to the UI
            log.exception("capture thread crashed")
            self._fail(gen, "capture_error", str(exc))

    def _offer(self, packet: _FramePacket) -> None:
        """Bounded offer with drop-oldest policy (never blocks the producer)."""
        while True:
            try:
                self.queue.put_nowait(packet)
                break
            except queue.Full:
                try:
                    self.queue.get_nowait()
                    self.stats.frames_dropped += 1
                    self.stats.dropped_history.append(packet.frame_id)
                    if len(self.stats.dropped_history) > 500:
                        self.stats.dropped_history = self.stats.dropped_history[-500:]
                except queue.Empty:
                    pass
        self.stats.queue_depth = self.queue.qsize()
        self.stats.queue_max_depth = max(self.stats.queue_max_depth, self.stats.queue_depth)

    def _consumer(self, gen: int) -> None:
        while not self._stop_event.is_set() and gen == self._generation:
            try:
                packet = self.queue.get(timeout=0.1)
            except queue.Empty:
                if self._capture_done and self.queue.empty():
                    self._complete(gen)
                    return
                continue
            if self._paused.is_set():
                # Paused: hold the frame until resumed (or stopped).
                while self._paused.is_set() and not self._stop_event.is_set() and gen == self._generation:
                    time.sleep(0.01)
                if gen != self._generation or self._stop_event.is_set():
                    # Stopped while holding a frame: stop means stop.
                    return
                self.stats.state = "running"
            try:
                self._process(gen, packet)
            except Exception as exc:  # noqa: BLE001
                log.exception("inference thread error")
                self.stats.frames_failed += 1
                self._fail(gen, "inference_error", str(exc))
                return
            self.stats.queue_depth = self.queue.qsize()
        # Producer finished and the queue is empty: the session is complete.
        # (stop() bumps the generation, so a stopped pipeline never lands here.)
        if gen == self._generation and self._capture_done:
            self._complete(gen)

    def _process(self, gen: int, packet: _FramePacket) -> None:
        take_start = time.perf_counter()
        queue_age_ms = (take_start - packet.produced_at) * 1000.0
        result = self.engine.run(packet.frame, frame_id=packet.frame_id)
        inf_ms = result.inference_ms
        done = time.perf_counter()
        e2e_ms = (done - packet.produced_at) * 1000.0

        if gen != self._generation:
            return  # stale frame from a previous session — discard

        with self._lock:
            self.stats.frames_processed += 1
            self.stats.last_frame_id = packet.frame_id
            self.stats.detection_count = len(result.detections)
            self.stats.inference_ms_window.append(result.inference_ms)
            self.stats.e2e_ms_window.append(e2e_ms)
            self.stats.queue_age_ms_window.append(queue_age_ms)
            for win in (self.stats.inference_ms_window, self.stats.e2e_ms_window, self.stats.queue_age_ms_window):
                if len(win) > 600:
                    del win[:-600]
            now = time.perf_counter()
            if self._last_processed_time is not None:
                dt = now - self._last_processed_time
                if dt > 0:
                    inst = 1.0 / dt
                    self._fps_value = inst if self._fps_value == 0 else self._fps_value * 0.8 + inst * 0.2
            self._last_processed_time = now
            self.stats.fps = self._fps_value
            self.stats.state = "running" if not self._paused.is_set() else "paused"
            self.stats.updated_at = _now_iso()
            if self.stats.first_frame_at is None:
                self.stats.first_frame_at = _now_iso()
            queue_depth = self.stats.queue_depth
            dropped = self.stats.frames_dropped
            fps = self.stats.fps

        status = "ok" if result.ok and result.detections else "no_detections"
        if not result.ok:
            status = "error"
        jpeg = ""
        mime = "image/jpeg"
        if self.annotate and self.encoder is not None:
            annotated = draw_detections(packet.frame, result.detections)
            jpeg = self.encoder.encode(annotated) or ""
            mime = self.encoder.mime

        frame_result = FrameResult(
            frame_id=packet.frame_id,
            source_id=self.stats.source_id or "",
            source_frame_index=packet.source_index,
            timestamp=_now_iso(),
            inference_status=status,
            detections=result.detections,
            metrics=FrameMetrics(
                capture_latency_ms=packet.capture_ms,
                preprocessing_latency_ms=result.preprocessing_ms,
                inference_latency_ms=result.inference_ms,
                postprocessing_latency_ms=result.postprocessing_ms,
                end_to_end_latency_ms=e2e_ms,
                queue_age_ms=queue_age_ms,
            ),
            fps=fps,
            provenance=result.provenance,  # type: ignore[arg-type]
            dropped_frames=dropped,
            queue_depth=queue_depth,
            queue_capacity=self.queue_capacity,
            model_id=result.model_id,
            backend=result.backend,
            error=result.error,
            frame_jpeg_b64=jpeg or None,
            frame_mime=mime,
        )
        self.publish(frame_result, jpeg or None)

    def _finish_capture(self, gen: int) -> None:
        """Producer reached EOF. The consumer decides between completed/stopped."""
        with self._lock:
            if gen != self._generation:
                return
            self._capture_done = True
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def _complete(self, gen: int) -> None:
        with self._lock:
            if gen != self._generation or self.stats.state in ("completed", "stopped", "error"):
                return
            self.stats.state = "completed"
            self.stats.fps = 0.0
            self.stats.updated_at = _now_iso()
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        log.info("pipeline %s completed (%d frames)", self.session_id, self.stats.frames_processed)

    def _fail(self, gen: int, code: str, message: str) -> None:
        with self._lock:
            if gen != self._generation:
                return
            self.stats.state = "error"
            self.stats.updated_at = _now_iso()
        if self.on_error:
            self.on_error(code, message)


def draw_detections(frame: np.ndarray, detections: list[Detection]) -> np.ndarray:
    """Draw labelled boxes on a copy of the frame (BGR)."""
    out = frame.copy()
    h, w = out.shape[:2]
    for det in detections:
        b = det.bbox
        x1, y1, x2, y2 = int(b.x1 * w), int(b.y1 * h), int(b.x2 * w), int(b.y2 * h)
        color = BOX_COLORS_BGR[det.class_id % len(BOX_COLORS_BGR)]
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        label = f"{det.label} {det.score:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(out, (x1, max(0, y1 - th - 6)), (x1 + tw + 6, y1), color, -1)
        cv2.putText(
            out,
            label,
            (x1 + 3, max(th, y1 - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (10, 15, 20),
            1,
            cv2.LINE_AA,
        )
    return out


