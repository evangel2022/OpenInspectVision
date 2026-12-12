"""REST API for the vision engine (OIV-002 P0-1 … P0-3)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from ..schemas.vision import (
    BenchmarkRequest,
    LoadModelRequest,
    StartRequest,
    SwitchModelRequest,
)
from ..vision.loader import ModelLoadError
from ..vision.sources import MAX_IMAGE_BYTES, MAX_VIDEO_BYTES, SourceError
from ..vision_runtime import VisionRuntime

log = logging.getLogger(__name__)


def envelope(data: Any) -> dict[str, Any]:
    from ..app import envelope as _env

    return _env(data)


def _runtime(request: Request) -> VisionRuntime:
    runtime = getattr(request.app.state, "vision", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="vision runtime is not initialised")
    return runtime


def build_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=api_prefix)

    # ---------------------------------------------------------------- sources
    @router.get("/vision/sources")
    def list_sources(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        return envelope([s.to_dict() for s in rt.sources.list()])

    @router.post("/vision/sources")
    async def upload_source(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        rt = _runtime(request)
        name = file.filename or "upload"
        payload = await file.read()
        limit = MAX_VIDEO_BYTES if name.lower().endswith((".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm")) else MAX_IMAGE_BYTES
        if len(payload) > limit:
            raise HTTPException(status_code=413, detail=f"file exceeds {limit // (1024 * 1024)} MB limit")
        try:
            descriptor = rt.sources.import_file(name, payload)
        except SourceError as exc:
            raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message}) from exc
        return envelope(descriptor.to_dict())

    @router.delete("/vision/sources/{source_id}")
    def delete_source(source_id: str, request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        active = rt.session_state().get("sourceId")
        if active == source_id:
            raise HTTPException(status_code=409, detail={"code": "in_use", "message": "stop the session before deleting its source"})
        removed = rt.sources.remove(source_id)
        if not removed:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "source does not exist"})
        return envelope({"id": source_id, "deleted": True})

    # ---------------------------------------------------------------- session
    @router.get("/vision/session")
    def session_state(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        state = rt.session_state()
        state["hub"] = rt.hub.stats()
        return envelope(state)

    @router.post("/vision/session/start")
    def start_session(body: StartRequest, request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        try:
            state = rt.start(
                body.sourceId,
                model_id=body.modelId,
                backend=body.backend or "auto",
                target_fps=body.targetFps,
                queue_capacity=body.queueCapacity,
                loop=body.loop,
            )
        except SourceError as exc:
            raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message}) from exc
        except ModelLoadError as exc:
            raise HTTPException(status_code=422, detail={"code": "model_error", "message": str(exc)}) from exc
        return envelope(state)

    @router.post("/vision/session/pause")
    def pause_session(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        try:
            return envelope(rt.pause())
        except SourceError as exc:
            raise HTTPException(status_code=409, detail={"code": exc.code, "message": exc.message}) from exc

    @router.post("/vision/session/resume")
    def resume_session(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        try:
            return envelope(rt.resume())
        except SourceError as exc:
            raise HTTPException(status_code=409, detail={"code": exc.code, "message": exc.message}) from exc

    @router.post("/vision/session/stop")
    def stop_session(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        return envelope(rt.stop())

    # ----------------------------------------------------------------- models
    @router.get("/models")
    def list_models(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        return envelope(rt.engine.list_models())

    @router.get("/models/state")
    def model_state(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        return envelope(rt.model_state())

    @router.get("/models/detectors")
    def detectors(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        det = rt.engine.detector()
        return envelope([det.info().to_dict()] if det else [])

    @router.post("/models/load")
    def load_model(body: LoadModelRequest, request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        busy = rt.session_state().get("state") in ("running", "paused")
        try:
            state = rt.engine.load(body.modelId, body.backend)
        except ModelLoadError as exc:
            raise HTTPException(status_code=422, detail={"code": "model_error", "message": str(exc)}) from exc
        if busy:
            state["warning"] = "model loaded while a session is running — restart the session to use it"
        rt.hub.snapshot(rt.session_state())
        return envelope(state)

    @router.post("/models/unload")
    def unload_model(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        busy = rt.session_state().get("state") in ("running", "paused")
        if busy:
            raise HTTPException(status_code=409, detail={"code": "in_use", "message": "stop the session before unloading the model"})
        state = rt.engine.unload()
        rt.hub.snapshot(rt.session_state())
        return envelope(state)

    @router.post("/models/switch")
    def switch_model(body: SwitchModelRequest, request: Request) -> dict[str, Any]:
        """Hot-swap: stops the active session (if any), loads the new model and reports."""
        rt = _runtime(request)
        previous = rt.engine.model_id()
        was_running = rt.session_state().get("state") in ("running", "paused")
        if was_running:
            rt.stop()
        try:
            state = rt.engine.load(body.modelId, body.backend)
        except ModelLoadError as exc:
            raise HTTPException(status_code=422, detail={"code": "model_error", "message": str(exc)}) from exc
        state["previousModelId"] = previous
        state["sessionStopped"] = was_running
        rt.hub.snapshot(rt.session_state())
        return envelope(state)

    @router.post("/models/benchmark")
    def benchmark(body: BenchmarkRequest, request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        if rt.session_state().get("state") in ("running", "paused"):
            raise HTTPException(status_code=409, detail={"code": "busy", "message": "stop the live session before benchmarking"})
        try:
            if body.modelId and body.modelId != rt.engine.model_id():
                rt.engine.load(body.modelId, body.backend or "auto")
            elif body.backend and body.backend != rt.engine.backend():
                rt.engine.load(rt.engine.model_id(), body.backend)
            result = rt.engine.benchmark(iterations=body.iterations, backend=body.backend)
        except (ModelLoadError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail={"code": "benchmark_error", "message": str(exc)}) from exc
        return envelope(result)

    # -------------------------------------------------------------- telemetry
    @router.get("/vision/metrics")
    def metrics(request: Request) -> dict[str, Any]:
        rt = _runtime(request)
        return envelope(
            {
                "inference": rt.engine.metrics_dict(),
                "session": rt.session_state(),
                "hub": rt.hub.stats(),
            }
        )

    return router
