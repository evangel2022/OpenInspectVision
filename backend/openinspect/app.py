"""FastAPI application factory and API surface for the edge service."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .backup import BackupManager, BackupError
from .business_runtime import create_business_runtime
from .health import overall_status, run_startup_checks
from .logsetup import setup_logging
from .model_runtime import create_model_registry
from .config import PROJECT_ROOT, settings
from .db.services.errors import BusinessError
from .db.database import DatabaseError, MigrationError
from .task_locks import TaskActionLocks
from .vision.loader import ModelLoadError
from .vision.sources import SourceError
from .routers.business import build_business_router
from .routers.vision import build_router as build_vision_router
from .routers.ws import attach_ws_routes
from .system_info import probe_backends, probe_device, probe_resources, runtime_fingerprint
from .vision.providers import ExecutionProviderManager
from .vision_runtime import VisionRuntime

log = logging.getLogger(__name__)

STARTED_AT = time.time()


class Envelope(BaseModel):
    """Transport contract shared with the frontend API client."""

    data: Any
    transport: str = "local-api"
    generatedAt: str


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "transport": "local-api", "generatedAt": _now()}


def _models_dir():
    """Model weights directory (``backend/models`` by default, ``OIV_MODELS_DIR`` override)."""
    import os
    from pathlib import Path

    override = os.environ.get("OIV_MODELS_DIR")
    return Path(override) if override else PROJECT_ROOT / "backend" / "models"


def create_app() -> FastAPI:
    # Phase 4: structured logging first, so every startup step is recorded.
    log_status = setup_logging(data_dir=settings.data_dir, level=settings.log_level)
    vision = VisionRuntime(
        models_dir=_models_dir(),
        data_dir=settings.data_dir,
        inference_threads=settings.inference_threads,
    )
    # Phase 3: SQLite persistence + business services. Initialised eagerly so a
    # broken database surfaces at startup instead of on the first request.
    business_runtime = None
    business_error: str | None = None
    database_health: dict | None = None
    try:
        business_runtime = create_business_runtime(
            database_path=settings.resolved_database_path(),
            vision_runtime=vision,
            min_confidence=settings.events_min_confidence,
            min_interval_sec=settings.events_min_interval_sec,
            max_per_frame=settings.events_max_per_frame,
            seed_demo=settings.seed_demo_data,
        )
        database_health = business_runtime.db.health()
    except (DatabaseError, MigrationError) as exc:  # type: ignore[name-defined]
        business_error = str(exc)
        log.exception("persistence layer failed to initialise; business endpoints will return 503")

    # Phase 4 (P0-3): persist + verify the model registry before anything loads.
    model_runtime = None
    if business_runtime is not None:
        try:
            model_runtime = create_model_registry(business_runtime.db, vision.models_dir)
        except Exception:  # noqa: BLE001 - registry failure must not stop the service
            log.exception("model registry verification failed")
    registry_status = model_runtime.status() if model_runtime else None

    startup_checks = run_startup_checks(
        data_dir=settings.data_dir,
        database_health=database_health,
        models_dir=_models_dir(),
        registry_status=registry_status,
        engine_state=vision.engine.state(),
    )
    backup_manager = BackupManager(settings.resolved_database_path())

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        # Load the default detector only if the registry verified it (P0-3).
        try:
            if model_runtime is not None and not model_runtime.usable_model_ids():
                log.warning("skipping vision auto-load: no verified model is available")
            else:
                vision.auto_load()
                if model_runtime is not None and vision.engine.model_id():
                    model_runtime.service.mark_loaded(vision.engine.model_id())
        except Exception:  # noqa: BLE001 - the service must still start without a model
            log.exception("vision auto-load failed")
        log.info("edge service ready on http://%s:%d", settings.host, settings.port)
        try:
            yield
        finally:
            log.info("shutting down: stopping tasks, pipeline, websocket clients")
            try:
                vision.shutdown()
            except Exception:  # noqa: BLE001
                log.exception("vision shutdown failed")
            try:
                vision.hub.close_all()
            except Exception:  # noqa: BLE001
                log.debug("websocket close failed", exc_info=True)
            if business_runtime is not None:
                business_runtime.close()
            log.info("shutdown complete")

    app = FastAPI(
        title="OpenInspect Vision — Edge Control Plane",
        version=settings.version,
        description=(
            "Loopback-only edge service. System surface, real vision engine (image/video import, bounded "
            "queue pipeline, ONNX Runtime inference, WebSocket frame stream, model management) and the "
            "persisted inspection workflow (tasks, events, runs, reports in local SQLite)."
        ),
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.vision = vision
    app.state.business = business_runtime.service if business_runtime else None
    app.state.business_runtime = business_runtime
    app.state.business_error = business_error
    # Phase 4: per-task action serialisation (idempotent stop, no state races).
    app.state.task_locks = TaskActionLocks()
    app.state.model_runtime = model_runtime
    app.state.startup_checks = startup_checks
    app.state.log_status = log_status
    app.state.backup_manager = backup_manager
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    def _error(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse(status_code=status, content={"detail": {"code": code, "message": message}})

    @app.exception_handler(BusinessError)
    def business_error_handler(request: Request, exc: BusinessError) -> JSONResponse:  # noqa: ARG001
        return _error(exc.status, exc.code, str(exc))

    @app.exception_handler(SourceError)
    def source_error_handler(request: Request, exc: SourceError) -> JSONResponse:  # noqa: ARG001
        # Invalid / unreadable input is a client error, never a server failure.
        return _error(422, exc.code, exc.message)

    @app.exception_handler(ModelLoadError)
    def model_error_handler(request: Request, exc: ModelLoadError) -> JSONResponse:  # noqa: ARG001
        return _error(409, "model_load_failed", str(exc))

    @app.exception_handler(DatabaseError)
    def database_error_handler(request: Request, exc: DatabaseError) -> JSONResponse:  # noqa: ARG001
        log.error("database error: %s", exc, extra={"error_code": exc.code})
        return _error(503, exc.code, f"database unavailable: {exc}")

    @app.exception_handler(Exception)
    def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:  # noqa: ARG001
        log.exception("unhandled error on %s %s", request.method, request.url.path,
                      extra={"error_code": "internal_error"})
        return _error(500, "internal_error", "an unexpected error occurred; see the service log")

    app.include_router(build_vision_router(settings.api_prefix))
    app.include_router(build_business_router(settings.api_prefix))
    attach_ws_routes(app, lambda: getattr(app.state, "vision", None))

    # ---------------------------------------------------------------- system
    @app.get(f"{settings.api_prefix}/system/health")
    def health() -> dict[str, Any]:
        import socket

        return envelope(
            {
                "status": "ok",
                "hostname": socket.gethostname(),
                "version": settings.version,
                "product": settings.product_name,
                "uptimeSec": int(time.time() - STARTED_AT),
                "offline": True,
            }
        )

    @app.get(f"{settings.api_prefix}/system/info")
    def system_info() -> dict[str, Any]:
        return envelope(
            {
                "product": settings.product_name,
                "version": settings.version,
                "apiVersion": "v1",
                "startedAt": datetime.fromtimestamp(STARTED_AT).astimezone().isoformat(timespec="seconds"),
                "uptimeSec": int(time.time() - STARTED_AT),
                "runtime": runtime_fingerprint(),
            }
        )

    @app.get(f"{settings.api_prefix}/system/device")
    def device() -> dict[str, Any]:
        return envelope(probe_device())

    @app.get(f"{settings.api_prefix}/system/resources")
    def resources() -> dict[str, Any]:
        return envelope(probe_resources())

    @app.get(f"{settings.api_prefix}/models/backends")
    def backends() -> dict[str, Any]:
        return envelope([p.to_dict() for p in ExecutionProviderManager().status()])

    @app.get(f"{settings.api_prefix}/system/overview")
    def overview() -> dict[str, Any]:
        """System portion of the Overview page (real probes + live engine state)."""
        dev = probe_device()
        be = probe_backends()
        res = probe_resources()
        model_state = vision.model_state()
        session = vision.session_state()
        stats = session.get("stats") or {}
        return envelope(
            {
                "runtime": {
                    "product": settings.product_name,
                    "version": settings.version,
                    "mode": "production",
                    "offline": True,
                    "apiVersion": "v1",
                    "startedAt": datetime.fromtimestamp(STARTED_AT).astimezone().isoformat(timespec="seconds"),
                    "uptimeSec": int(time.time() - STARTED_AT),
                },
                "device": dev,
                "system": {
                    "state": "operational" if any(b["available"] for b in be) else "degraded",
                    "activePipelines": 1 if session.get("state") in ("running", "paused") else 0,
                    "modelLoaded": model_state.get("modelId"),
                    "modelState": "loaded" if model_state.get("available") else "unloaded",
                    "backend": model_state.get("backend") or "cpu",
                    "providers": model_state.get("providers", []),
                },
                "vision": {
                    "state": session.get("state"),
                    "fps": stats.get("fps"),
                    "queueDepth": stats.get("queueDepth"),
                    "queueCapacity": stats.get("queueCapacity"),
                    "framesProcessed": stats.get("framesProcessed"),
                    "framesDropped": stats.get("framesDropped"),
                    "inferenceLatencyMs": stats.get("inferenceLatencyMs"),
                    "endToEndLatencyMs": stats.get("endToEndLatencyMs"),
                },
                "realtime": stats or None,
                "resources": [{**res, "t": _now(), "gpuPct": None, "gpuMemMb": None}],
            }
        )

    # ------------------------------------------------------------ capabilities
    @app.get(f"{settings.api_prefix}/capabilities")
    def capabilities() -> dict[str, Any]:
        """Machine-readable declaration of what THIS build actually implements."""
        model_state = vision.model_state()
        return envelope(
            {
                "visionEngine": True,
                "imageInput": True,
                "videoInput": True,
                "inference": bool(model_state.get("available")),
                "websocket": True,
                "gpuInference": "cuda" in (model_state.get("providers") or []),
                "inspectionStore": False,
                "eventStore": False,
                "reportExport": False,
                "notes": "Phase 2: vision engine (image/video, ONNX Runtime CPU inference, WS stream).",
            }
        )

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    # ------------------------------------------------------------- static UI
    # WebSocket routes must be registered AFTER the routers (done above) and are
    # matched first by Starlette's router ordering, but the SPA catch-all below
    # would otherwise swallow /ws/* if it were registered earlier.
    dist = settings.static_dir
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str, request: Request):  # noqa: ANN202
            """Serve the built SPA with history-API fallback."""
            if full_path.startswith(("api/", "ws/")):
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            candidate = (dist / full_path).resolve()
            try:
                inside = dist.resolve() in candidate.parents or candidate == dist.resolve()
            except OSError:
                inside = False
            if inside and candidate.is_file():
                return FileResponse(candidate)
            if full_path and "." in full_path.rsplit("/", 1)[-1]:
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            index = dist / "index.html"
            if index.is_file():
                return FileResponse(index)
            return JSONResponse({"detail": "UI build not found. Run `pnpm build` in frontend/."}, status_code=404)

    return app


app = create_app()


