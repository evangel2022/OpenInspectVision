"""Vision runtime wiring: engine, sources, pipeline and the result hub.

One :class:`VisionRuntime` lives on ``app.state`` and is shared by the REST
router and the WebSocket endpoint.
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .hub import WebSocketHub
from .vision.engine import InferenceEngine
from .vision.loader import ModelLoadError
from .vision.pipeline import VideoPipeline
from .vision.sources import SourceError, SourceStore

log = logging.getLogger(__name__)

# Max annotated-frame size pushed to browsers (base64 chars ≈ 1.33 × JPEG bytes).
MAX_JPEG_B64 = 260_000


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class VisionRuntime:
    def __init__(self, models_dir: Path, data_dir: Path, inference_threads: int | None = None) -> None:
        self.models_dir = models_dir
        self.inference_threads = inference_threads
        self.data_dir = data_dir
        from .vision.h264 import probe_h264  # noqa: PLC0415

        # H.264 access units do not decode standalone in browsers; JPEG is the
        # interoperable default. OIV_STREAM_CODEC=h264 flips the encoder if an
        # MP4-fragment muxer is wired in (see docs/PHASE2_ACCEPTANCE.md).
        codec = os.environ.get("OIV_STREAM_CODEC", "jpeg").lower()
        # probe_h264() refuses to load the GPL libx264 build unless the operator
        # acknowledges it with OIV_ALLOW_GPL_CODECS=1 (see THIRD_PARTY_LICENSES.md).
        self.stream_prefer_h264 = codec == "h264" and probe_h264()
        # Phase 3: optional business listener (run tracking + event persistence).
        # The engine only calls the hooks; it never knows about SQLite.
        self.listener: Any = None
        self._session_started_monotonic: float | None = None
        self.engine = InferenceEngine(models_dir, inference_threads=inference_threads)
        self.sources = SourceStore(data_dir)
        self.hub = WebSocketHub()
        self._lock = threading.RLock()
        self._pipeline: Optional[VideoPipeline] = None
        self._last_error: Optional[str] = None
        self._last_pipeline_stats: Optional[dict[str, Any]] = None

    # ---------------------------------------------------------- listener hooks
    def attach_listener(self, listener: Any) -> None:
        self.listener = listener

    def _notify(self, hook: str, *args: Any, **kwargs: Any) -> None:
        listener = self.listener
        if listener is None:
            return
        fn = getattr(listener, hook, None)
        if fn is None:
            return
        try:
            fn(*args, **kwargs)
        except Exception:  # noqa: BLE001 - persistence must never break streaming
            log.exception("business listener hook %s failed", hook)

    def finish_stats(self) -> dict[str, Any]:
        """Snapshot the pipeline's measured statistics while it is still alive.

        Falls back to the snapshot taken by :meth:`stop` when the pipeline has
        already finished on its own (EOF), so a run summary is never empty.
        """
        pipeline = self._pipeline
        if pipeline is None:
            return dict(self._last_pipeline_stats or {})
        return {
            "frames_processed": pipeline.stats.frames_processed,
            "frames_dropped": pipeline.stats.frames_dropped,
            "frames_failed": pipeline.stats.frames_failed,
            "fps": pipeline.stats.fps,
            "inference_ms_window": list(pipeline.stats.inference_ms_window),
            "e2e_ms_window": list(pipeline.stats.e2e_ms_window),
            "queue_age_ms_window": list(pipeline.stats.queue_age_ms_window),
            "queue_capacity": pipeline.stats.queue_capacity,
            "queue_max_depth": pipeline.stats.queue_max_depth,
            "last_frame_id": pipeline.stats.last_frame_id,
            "loops": pipeline.stats.loops,
        }

    def _finish_listener(self, status: str) -> None:
        """Finalise the persisted run with the pipeline's measured stats."""
        listener = self.listener
        if listener is None:
            return
        self._notify("finish", stats=self.finish_stats(), status=status)

    # ------------------------------------------------------------------ model
    def auto_load(self) -> None:
        """Load the default model at startup if its weights are present."""
        artifact = self.engine.catalog.default_artifact()
        if artifact is None:
            log.warning("no model weights present; vision engine starts without a model")
            return
        try:
            state = self.engine.load(artifact.id, "auto")
            log.info("auto-loaded model %s on %s", state["modelId"], state["backend"])
        except ModelLoadError as exc:
            self._last_error = str(exc)
            log.warning("auto-load failed: %s", exc)
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)
            log.exception("auto-load crashed")

    def model_state(self) -> dict[str, Any]:
        state = self.engine.state()
        state["available"] = self.engine.is_loaded
        state["lastError"] = self._last_error
        return state

    # --------------------------------------------------------------- session
    def _to_wire(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Camera JSON, trim per-frame metrics, and drop the image if too heavy.

        The WebSocket must never let one client clog the loop: an oversized
        annotated JPEG is dropped without dropping the detections.
        """
        wire = dict(payload)
        metrics = wire.get("metrics") or {}
        wire["metrics"] = {k: round(float(v), 3) for k, v in metrics.items() if isinstance(v, (int, float))}
        for key in ("inferenceLatencyMs", "endToEndLatencyMs", "fps"):
            if isinstance(wire.get(key), (int, float)):
                wire[key] = round(float(wire[key]), 3)
        jpeg = wire.get("frameJpeg")
        if jpeg and len(jpeg) > MAX_JPEG_B64:
            wire["frameJpeg"] = None
            wire["imageDropped"] = True
        return wire

    def _on_publish(self, frame, jpeg: Optional[str]) -> None:
        payload = frame.to_dict()
        if jpeg:
            payload["frameJpeg"] = jpeg
        self.hub.publish_threadsafe(self.hub.frame_message(self._to_wire(payload)), kind="frame")
        self._notify("on_frame", frame)
        if frame.frame_id % 10 == 0:  # periodic state snapshot for late joiners
            self.hub.snapshot(self.session_state())

    def _on_error(self, code: str, message: str) -> None:
        self._last_error = f"{code}: {message}"
        self.hub.error(code, message)
        self.hub.snapshot(self.session_state())
        self._notify("on_error", code, message)
        if code in ("capture_error", "inference_error"):
            # Release resources: the worker thread has already exited.
            with self._lock:
                if self._pipeline is not None and self._pipeline.state == "error":
                    self._pipeline.stop()
            with self._lock:
                self._pipeline = None
            self._finish_listener("failed")

    def start(
        self,
        source_id: str,
        *,
        model_id: Optional[str],
        backend: str,
        target_fps: float,
        queue_capacity: int,
        loop: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            item = self.sources.get(source_id)
            if item is None:
                raise SourceError("not_found", f"source '{source_id}' does not exist")
            if not self.engine.is_loaded or (model_id and model_id != self.engine.model_id()):
                self.engine.load(model_id, backend)
            if backend and backend != "auto" and backend != self.engine.backend():
                self.engine.load(model_id, backend)
            self._stop_locked()
            cap, _ = self.sources.open_capture(source_id)
            pipeline = VideoPipeline(
                self.engine,
                queue_capacity=queue_capacity,
                target_fps=target_fps,
                publish=self._on_publish,
                on_error=self._on_error,
                prefer_h264=self.stream_prefer_h264,
                loop=loop,
            )
            if item.descriptor.kind == "image":
                # A still image has a single frame: cache it so an active session
                # keeps producing frames (and events) instead of ending instantly.
                if loop:
                    image = self.sources.read_image(source_id)
                    pipeline._image_frame = image  # noqa: SLF001 - documented internal hook
                self._last_error = None
            self._pipeline = pipeline
            pipeline.start(cap, source_id, self.engine.model_id(), self.engine.backend())
            self._last_error = None
            state = self.session_state()
        self.hub.snapshot(state)
        self.hub.event("state", {"session": state})
        return state

    def pause(self) -> dict[str, Any]:
        with self._lock:
            if self._pipeline is None:
                raise SourceError("no_session", "no processing session is active")
            self._pipeline.pause()
            state = self.session_state()
        self.hub.snapshot(state)
        self.hub.event("state", {"session": state})
        self._notify("on_paused")
        return state

    def resume(self) -> dict[str, Any]:
        with self._lock:
            if self._pipeline is None:
                raise SourceError("no_session", "no processing session is active")
            self._pipeline.resume()
            state = self.session_state()
        self.hub.snapshot(state)
        self.hub.event("state", {"session": state})
        self._notify("on_resumed")
        return state

    def stop(self, *, run_status: str = "stopped") -> dict[str, Any]:
        with self._lock:
            pipeline = self._pipeline
            was_completed = pipeline is not None and pipeline.state == "completed"
            if pipeline is not None:
                # Capture the measured stats *before* teardown: a pipeline that has
                # already reached EOF keeps its final counters, but the runtime must
                # not depend on the object surviving the stop.
                self._last_pipeline_stats = self.finish_stats()
                pipeline.stop()
                self._pipeline = None
            else:
                # Nothing to stop: the pipeline already finished on its own (EOF)
                # and the listener has already closed the persisted run. Concluding
                # it again would overwrite the measured summary.
                return self.session_state()
            state = self.session_state()
        self.hub.snapshot(state)
        self.hub.event("state", {"session": state})
        # A stop() that was overtaken by a start() (quick restart) must not finalise
        # the run that start() is about to open.
        if self._pipeline is None:
            self._finish_listener("completed" if was_completed else run_status)
            self._last_pipeline_stats = None
        return state

    def _stop_locked(self) -> None:
        if self._pipeline is not None:
            self._pipeline.stop()
            self._pipeline = None

    def shutdown(self) -> None:
        with self._lock:
            had_pipeline = self._pipeline is not None
            self._stop_locked()
            self.engine.unload()
        if had_pipeline:
            self._finish_listener("interrupted")

    def session_info(self) -> dict[str, Any]:
        """Source/model descriptors for the open session (used when persisting a run)."""
        pipeline = self._pipeline
        if pipeline is None:
            return {}
        item = self.sources.get(pipeline.stats.source_id or "")
        descriptor = item.descriptor.to_dict() if item else {}
        return {
            "sourceId": descriptor.get("id"),
            "sourceName": descriptor.get("name"),
            "modelId": pipeline.stats.model_id,
            "backend": pipeline.stats.backend,
        }

    def model_load_ms(self) -> Optional[float]:
        state = self.engine.state()
        load_ms = state.get("loadMs")
        return float(load_ms) if load_ms is not None else None

    def session_state(self) -> dict[str, Any]:
        pipeline = self._pipeline
        if pipeline is None:
            return {
                "sessionId": None,
                "state": "idle",
                "sourceId": None,
                "modelId": self.engine.model_id(),
                "backend": self.engine.backend(),
                "stats": None,
                "error": self._last_error,
            }
        stats = pipeline.stats.to_dict()
        return {
            "sessionId": pipeline.session_id,
            "state": pipeline.state,
            "sourceId": stats.get("sourceId"),
            "modelId": stats.get("modelId"),
            "backend": stats.get("backend"),
            "stats": stats,
            "error": self._last_error,
        }

    # -------------------------------------------------------------- analytics
    def frame_depth(self) -> int:
        p = self._pipeline
        return p.queue.qsize() if p is not None else 0


