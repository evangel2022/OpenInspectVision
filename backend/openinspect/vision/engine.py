"""Inference engine: model lifecycle + execution behind one interface.

Public surface (required by OIV-002 P0-3):

* ``ExecutionProviderManager`` (providers.py) — which backends exist here
* ``ModelLoader``          (loader.py)         — artifact validation + metadata
* ``InferenceEngine``      (this module)       — session lifecycle, switching
* ``ModelMetadata``        (loader.py)
* ``InferenceResult`` / ``InferenceMetrics``   (this module / types.py)

Model-specific logic lives exclusively in detector adapters
(``detectors.py``); the engine never knows what kind of network it runs.
"""

from __future__ import annotations

import gc
import logging
import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .catalog import ModelCatalog
from .detectors import create_detector, DetectorAdapter
from .loader import ModelLoadError, ModelLoader, ModelMetadata, PreprocessSpec
from .providers import ExecutionProviderManager
from .types import Detection

log = logging.getLogger(__name__)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


@dataclass
class InferenceMetrics:
    """Rolling, real measurements of one inference configuration."""

    count: int = 0
    total_ms: float = 0.0
    min_ms: float = float("inf")
    max_ms: float = 0.0
    last_ms: float = 0.0
    samples: deque[float] = field(default_factory=lambda: deque(maxlen=512))

    def record(self, ms: float) -> None:
        self.count += 1
        self.total_ms += ms
        self.min_ms = min(self.min_ms, ms)
        self.max_ms = max(self.max_ms, ms)
        self.last_ms = ms
        self.samples.append(ms)

    def percentile(self, p: float) -> Optional[float]:
        if not self.samples:
            return None
        ordered = sorted(self.samples)
        k = (len(ordered) - 1) * (p / 100.0)
        lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "avgMs": round(self.total_ms / self.count, 3) if self.count else None,
            "minMs": round(self.min_ms, 3) if self.count else None,
            "maxMs": round(self.max_ms, 3) if self.count else None,
            "lastMs": round(self.last_ms, 3) if self.count else None,
            "p50Ms": round(self.percentile(50), 3) if self.count else None,
            "p95Ms": round(self.percentile(95), 3) if self.count else None,
            "p99Ms": round(self.percentile(99), 3) if self.count else None,
            "stdMs": round(statistics.pstdev(self.samples), 3) if len(self.samples) > 1 else None,
        }

    def reset(self) -> None:
        self.count = 0
        self.total_ms = 0.0
        self.min_ms = float("inf")
        self.max_ms = 0.0
        self.last_ms = 0.0
        self.samples.clear()


@dataclass
class InferenceResult:
    frame_id: int
    detections: list[Detection]
    inference_ms: float
    preprocessing_ms: float
    postprocessing_ms: float
    ok: bool
    provenance: str
    error: Optional[str] = None
    model_id: Optional[str] = None
    backend: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "frameId": self.frame_id,
            "detections": [d.to_dict() for d in self.detections],
            "inferenceMs": round(self.inference_ms, 3),
            "preprocessingMs": round(self.preprocessing_ms, 3),
            "postprocessingMs": round(self.postprocessing_ms, 3),
            "ok": self.ok,
            "provenance": self.provenance,
            "modelId": self.model_id,
            "backend": self.backend,
            "error": self.error,
        }


class Preprocessor:
    """Applies a :class:`PreprocessSpec` and reports preprocessing time."""

    def __init__(self, metadata: ModelMetadata) -> None:
        self.metadata = metadata
        self.spec: PreprocessSpec = metadata.preprocessing
        self.size = (metadata.input_width, metadata.input_height)

    def run(self, frame_bgr: np.ndarray) -> tuple[Optional[np.ndarray], float]:
        start = time.perf_counter()
        img = self._letterbox(frame_bgr) if self.spec.resize == "letterbox" else cv2.resize(
            frame_bgr, self.size, interpolation=cv2.INTER_LINEAR
        )
        if self.spec.dtype == "float32":
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            tensor = rgb.astype(np.float32)
            if self.spec.layout == "NCHW":
                tensor = np.transpose(tensor, (2, 0, 1))
            mean = np.asarray(self.spec.mean, dtype=np.float32)
            std = np.asarray(self.spec.std, dtype=np.float32)
            if self.spec.layout == "NCHW":
                mean, std = mean[:, None, None], std[:, None, None]
            tensor = tensor * np.float32(self.spec.scale)
            tensor = tensor - mean
            tensor = tensor / std
        else:
            # uint8 / int8 models consume raw RGB pixels.
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            tensor = np.transpose(rgb, (2, 0, 1)) if self.spec.layout == "NCHW" else rgb
            tensor = tensor.astype(np.uint8 if self.spec.dtype == "uint8" else np.int8)
        tensor = np.ascontiguousarray(tensor[None, ...])
        elapsed = (time.perf_counter() - start) * 1000.0
        return tensor, elapsed

    def _letterbox(self, frame: np.ndarray) -> np.ndarray:
        w, h = self.size
        ih, iw = frame.shape[:2]
        scale = min(w / iw, h / ih)
        nw, nh = int(round(iw * scale)), int(round(ih * scale))
        resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((h, w, 3), self.spec.pad_value, dtype=np.uint8)
        top = (h - nh) // 2
        left = (w - nw) // 2
        canvas[top : top + nh, left : left + nw] = resized
        return canvas


class InferenceEngine:
    """Owns the ONNX session for the active model. Thread-safe for run()."""

    def __init__(self, models_dir: Path, inference_threads: int | None = None) -> None:
        self.models_dir = models_dir
        self.inference_threads = inference_threads
        self.catalog = ModelCatalog(models_dir)
        self.loader = ModelLoader()
        self.providers = ExecutionProviderManager()

        self._lock = threading.RLock()
        self._session: Any = None
        self._metadata: Optional[ModelMetadata] = None
        self._detector: Optional[DetectorAdapter] = None
        self._preprocessor: Optional[Preprocessor] = None
        self._backend: Optional[str] = None
        self._providers_used: list[str] = []
        self._warnings: list[str] = []
        self._state = "unloaded"
        self._last_error: Optional[str] = None
        self._loaded_at: Optional[str] = None
        self._load_ms: Optional[float] = None
        self._frame_counter = 0
        self.metrics = InferenceMetrics()
        self.metrics_by_backend: dict[str, InferenceMetrics] = {}

    # ---------------------------------------------------------------- state
    def state(self) -> dict[str, Any]:
        with self._lock:
            loaded = self._metadata is not None and self._session is not None
            return {
                "state": "loaded" if loaded else ("error" if self._last_error else "unloaded"),
                "modelId": self._metadata.id if self._metadata else None,
                "model": self._metadata.to_dict() if self._metadata else None,
                "backend": self._backend,
                "providers": list(self._providers_used),
                "warnings": list(self._warnings),
                "error": self._last_error,
                "loadedAt": self._loaded_at,
                "loadMs": round(self._load_ms, 2) if self._load_ms is not None else None,
                "metrics": self.metrics.to_dict(),
                "detector": self._detector.info().to_dict() if self._detector else None,
            }

    @property
    def is_loaded(self) -> bool:
        return self._session is not None and self._metadata is not None

    def metadata(self) -> Optional[ModelMetadata]:
        return self._metadata

    def backend(self) -> Optional[str]:
        return self._backend

    def model_id(self) -> Optional[str]:
        return self._metadata.id if self._metadata else None

    def detector(self) -> Optional[DetectorAdapter]:
        return self._detector

    def metrics_dict(self) -> dict[str, Any]:
        return self.metrics.to_dict()

    # ---------------------------------------------------------------- catalog
    def list_models(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for entry in self.catalog.entries():
            artifact = entry.artifact
            active = self._metadata is not None and self._metadata.id == artifact.id
            row = {
                "id": artifact.id,
                "name": artifact.name,
                "version": "1.0",
                "task": "object-detection",
                "format": "onnx",
                "fileName": artifact.file_name,
                "classes": 90,  # COCO detector classes (background is index 0)
                "license": artifact.license_name,
                "licenseUrl": artifact.license_url,
                "source": artifact.source_url or "user-supplied weights",
                "description": artifact.description,
                "present": entry.present,
                "state": ("loaded" if active else "unloaded") if entry.present else "missing",
                "backend": (self._backend if active else None),
                "device": (self._backend.upper() if active and self._backend else None),
                "sizeMb": round(artifact_expected_size(self.models_dir / artifact.file_name), 2),
                "inputShape": (self._metadata.inputs[0].shape if active and self._metadata else None),
                "sha256": (self._metadata.sha256 if active and self._metadata else artifact.expected_sha256 or None),
                "avgInferenceMs": (self.metrics.to_dict()["avgMs"] if active else None),
                "p95InferenceMs": (self.metrics.to_dict()["p95Ms"] if active else None),
                "provenance": "model_inference",
            }
            rows.append(row)
        return rows

    # ---------------------------------------------------------------- load
    @staticmethod
    def _warmup_tensor(metadata: ModelMetadata) -> np.ndarray:
        """Zero tensor matching the model input shape/layout/dtype."""
        h, w = metadata.input_height, metadata.input_width
        np_dtype = np.uint8 if metadata.preprocessing.dtype == "uint8" else (
            np.int8 if metadata.preprocessing.dtype == "int8" else np.float32
        )
        shape = (1, 3, h, w) if metadata.preprocessing.layout == "NCHW" else (1, h, w, 3)
        return np.zeros(shape, dtype=np_dtype)

    def load(self, model_id: Optional[str] = None, backend: str = "auto") -> dict[str, Any]:
        """Load (or hot-swap to) a model for the requested backend."""
        with self._lock:
            artifact = self.catalog.get(model_id) if model_id else self.catalog.default_artifact()
            if artifact is None:
                if model_id and self.catalog.get(model_id) is None:
                    raise ModelLoadError(f"unknown model id '{model_id}'")
                raise ModelLoadError(
                    "no model weights found. Run `python scripts/fetch_models.py` in the project root "
                    "(only model weights with a verified permissive license are fetched)."
                )
            started = time.perf_counter()
            try:
                metadata = self.loader.inspect(artifact, self.models_dir)
                chosen, providers, warnings = self.providers.resolve(backend)
                import onnxruntime as ort  # noqa: PLC0415

                opts = self.providers.session_options(providers, self.inference_threads)
                session = ort.InferenceSession(metadata.path, sess_options=opts, providers=providers)
                detector = create_detector(metadata)
                # Warm-up: first ORT run includes lazy kernel init; keep it out of user metrics.
                warm = self._warmup_tensor(metadata)
                input_name = session.get_inputs()[0].name
                session.run(None, {input_name: warm})
                load_ms = (time.perf_counter() - started) * 1000.0
            except ModelLoadError:
                self._last_error = "model load failed"
                raise
            except Exception as exc:  # noqa: BLE001
                self._last_error = str(exc)
                log.exception("model load failed")
                raise ModelLoadError(f"failed to load model: {exc}") from exc

            # Swap in (release the old session only after the new one is ready).
            previous = self._session
            self._session = session
            self._metadata = metadata
            self._detector = detector
            self._preprocessor = Preprocessor(metadata)
            self._backend = chosen
            self._providers_used = [p for p in session.get_providers()] if hasattr(session, "get_providers") else providers
            self._warnings = warnings
            self._last_error = None
            self._loaded_at = now_iso()
            self._load_ms = load_ms
            self.metrics.reset()
            self.metrics_by_backend.setdefault(chosen, InferenceMetrics())
            del previous
            gc.collect()
            return self.state()

    def unload(self) -> dict[str, Any]:
        with self._lock:
            self._session = None
            self._detector = None
            self._preprocessor = None
            self._metadata = None
            self._backend = None
            self._providers_used = []
            self._loaded_at = None
            self._load_ms = None
            gc.collect()
            return self.state()

    # ---------------------------------------------------------------- run
    def run(self, frame_bgr: np.ndarray, frame_id: int = 0) -> InferenceResult:
        """Run one inference. Never raises for model errors: reports them."""
        with self._lock:
            if self._session is None or self._metadata is None or self._preprocessor is None or self._detector is None:
                return InferenceResult(
                    frame_id=frame_id,
                    detections=[],
                    inference_ms=0.0,
                    preprocessing_ms=0.0,
                    postprocessing_ms=0.0,
                    ok=False,
                    provenance="none",
                    error="no model loaded",
                )
            session, pre, detector, meta, backend = (
                self._session,
                self._preprocessor,
                self._detector,
                self._metadata,
                self._backend,
            )

        pre_start = time.perf_counter()
        tensor, pre_ms = pre.run(frame_bgr)
        inf_start = time.perf_counter()
        try:
            out = session.run(None, {session.get_inputs()[0].name: tensor})
        except Exception as exc:  # noqa: BLE001
            log.warning("inference failed: %s", exc)
            return InferenceResult(
                frame_id=frame_id,
                detections=[],
                inference_ms=(time.perf_counter() - inf_start) * 1000.0,
                preprocessing_ms=pre_ms,
                postprocessing_ms=0.0,
                ok=False,
                provenance="none",
                error=f"inference error: {exc}",
                model_id=meta.id,
                backend=backend,
            )
        inf_ms = (time.perf_counter() - inf_start) * 1000.0

        post_start = time.perf_counter()
        try:
            names = [o.name for o in session.get_outputs()]
            outputs = {n: v for n, v in zip(names, out)}
            h, w = frame_bgr.shape[:2]
            detections = detector.postprocess(outputs, w, h)
        except Exception as exc:  # noqa: BLE001
            log.warning("postprocessing failed: %s", exc)
            return InferenceResult(
                frame_id=frame_id,
                detections=[],
                inference_ms=inf_ms,
                preprocessing_ms=pre_ms,
                postprocessing_ms=(time.perf_counter() - post_start) * 1000.0,
                ok=False,
                provenance="model_inference",
                error=f"postprocessing error: {exc}",
                model_id=meta.id,
                backend=backend,
            )
        post_ms = (time.perf_counter() - post_start) * 1000.0
        self.metrics.record(inf_ms)
        self.metrics_by_backend.setdefault(backend or "cpu", InferenceMetrics()).record(inf_ms)
        del pre_start
        return InferenceResult(
            frame_id=frame_id,
            detections=detections,
            inference_ms=inf_ms,
            preprocessing_ms=pre_ms,
            postprocessing_ms=post_ms,
            ok=True,
            provenance="model_inference",
            model_id=meta.id,
            backend=backend,
        )

    # ---------------------------------------------------------------- benchmark
    def benchmark(self, iterations: int = 30, backend: Optional[str] = None) -> dict[str, Any]:
        """Synchronous micro-benchmark on a synthetic frame (cold vs warm)."""
        if backend and backend != self._backend:
            self.load(self.model_id(), backend)
        if not self.is_loaded:
            self.load(None, backend or "auto")
        meta = self._metadata
        assert meta is not None
        frame = np.random.randint(0, 255, (720, 1280, 3), dtype=np.uint8)
        cold = self.run(frame, frame_id=-1)
        latencies: list[float] = []
        for i in range(max(1, iterations)):
            r = self.run(frame, frame_id=i)
            if not r.ok:
                raise RuntimeError(r.error or "benchmark inference failed")
            latencies.append(r.inference_ms)
        ordered = sorted(latencies)
        p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
        return {
            "modelId": meta.id,
            "backend": self._backend,
            "iterations": len(latencies),
            "coldStartMs": round(cold.inference_ms, 3),
            "avgMs": round(sum(latencies) / len(latencies), 3),
            "minMs": round(ordered[0], 3),
            "p50Ms": round(ordered[len(ordered) // 2], 3),
            "p95Ms": round(p95, 3),
            "maxMs": round(ordered[-1], 3),
            "fpsEquivalent": round(1000.0 / (sum(latencies) / len(latencies)), 2),
            "generatedAt": now_iso(),
        }


def artifact_expected_size(path: Path) -> float:
    try:
        return path.stat().st_size / (1024 * 1024)
    except OSError:
        return 0.0

