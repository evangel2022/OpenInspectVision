"""REST API for the persisted inspection workflow (Phase 3).

Routes (under ``/api/v1``):
    tasks      list/create/get/patch/delete + start/pause/resume/stop/cancel
    events     list (filters + pagination)/get/acknowledge/resolve/false-positive/reopen + manual create
    runs       list/get
    reports    summary, run report, CSV/JSON export
    db         health/migrations (diagnostics)

Error handling: business errors are raised as :class:`BusinessError` subclasses
with a stable ``code`` and mapped to ``{"detail": {"code", "message"}}``.
"""

from __future__ import annotations

import csv
import io
import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from ..backup import BackupError
from ..config import settings
from ..db.services.errors import BusinessError, ConflictError, EngineError, NotFoundError
from ..health import overall_status, recheck_engine
from ..logsetup import log_rotation_status
from ..schemas.business import BackupRestoreRequest
from pathlib import Path
from ..schemas.business import (
    EventAcknowledge,
    EventManualCreate,
    EventPage,
    EventResolve,
    RunOut,
    RunPage,
    TaskCreate,
    TaskOut,
    TaskPage,
    TaskStartRequest,
    TaskStopRequest,
    TaskUpdate,
)
from ..task_locks import TaskActionLocks, run_once
from ..vision.sources import SourceError

logger = logging.getLogger(__name__)


def envelope(data: Any) -> dict[str, Any]:
    from ..app import envelope as _env  # noqa: PLC0415 - avoid circular import

    return _env(data)


def _page_meta(total: int, limit: int, offset: int) -> dict[str, int]:
    pages = (total + limit - 1) // limit if limit else 0
    return {"total": total, "limit": limit, "offset": offset, "page": (offset // limit) + 1 if limit else 1, "pages": pages}


def build_business_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=api_prefix)

    # ------------------------------------------------------------ helpers
    def svc(request: Request):  # noqa: ANN201
        service = getattr(request.app.state, "business", None)
        if service is None:
            raise EngineError("the persistence service is not initialised", code="business_unavailable")
        return service

    def vision(request: Request):  # noqa: ANN201
        runtime = getattr(request.app.state, "vision", None)
        if runtime is None:
            raise EngineError("the vision runtime is not initialised", code="vision_unavailable")
        return runtime

    def listener(request: Request):  # noqa: ANN201
        business = svc(request)
        return business.listener

    # ------------------------------------------------------------ database
    @router.get("/db/health")
    def db_health(request: Request) -> dict[str, Any]:
        business = svc(request)
        return envelope({"database": business.db.health(), "counts": {
            "tasks": business.tasks_repo.count(),
            "events": business.events_repo.count(),
            "runs": business.runs_repo.count(),
            "models": len(business.models_repo.list()),
        }})

    # ------------------------------------------------- Phase 4: operations
    @router.get("/system/diagnostics")
    def diagnostics(request: Request) -> dict[str, Any]:
        """Operational picture: startup checks, logs, model registry, backups."""
        app = request.app
        checks = recheck_engine(list(app.state.startup_checks), vision(request).engine.state())
        registry = app.state.model_runtime
        backups = app.state.backup_manager
        return envelope(
            {
                "status": overall_status(checks),
                "checks": [c.to_dict() for c in checks],
                "logs": log_rotation_status(app.state.log_status and Path(app.state.log_status.get("file") or ".").parent or Path(settings.data_dir) / "logs"),
                "models": registry.status() if registry else None,
                "backups": [b.to_dict() for b in backups.list_backups()][:10],
                "version": settings.version,
            }
        )

    @router.get("/models/registry")
    def model_registry_status(request: Request) -> dict[str, Any]:
        registry = request.app.state.model_runtime
        if registry is None:
            raise EngineError("the model registry is not initialised", code="registry_unavailable")
        return envelope({**registry.status(), "engine": vision(request).engine.state()})

    @router.post("/models/registry/verify")
    def model_registry_verify(request: Request) -> dict[str, Any]:
        """Re-verify model files on demand (hash, size, decodability, license)."""
        registry = request.app.state.model_runtime
        if registry is None:
            raise EngineError("the model registry is not initialised", code="registry_unavailable")
        registry.verify_all()
        return envelope(registry.status())

    @router.get("/backups")
    def list_backups(request: Request) -> dict[str, Any]:
        manager = request.app.state.backup_manager
        return envelope({"backups": [b.to_dict() for b in manager.list_backups()],
                         "directory": str(manager.backup_dir)})

    @router.post("/backups")
    def create_backup(request: Request) -> dict[str, Any]:
        manager = request.app.state.backup_manager
        try:
            info = manager.create_backup(online=True)
        except BackupError as exc:
            raise BusinessError(str(exc), code=exc.code, status=409) from exc
        logger.info("backup created", extra={"module_name": "backup"})
        return envelope(info.to_dict())

    @router.post("/backups/restore")
    def restore_backup(request: Request, body: BackupRestoreRequest) -> dict[str, Any]:
        manager = request.app.state.backup_manager
        try:
            result = manager.restore_backup(body.fileName, confirm=body.confirm)
        except BackupError as exc:
            raise BusinessError(str(exc), code=exc.code, status=409) from exc
        return envelope(result)

    # --------------------------------------------------------------- tasks
    @router.get("/tasks")
    def list_tasks(
        request: Request,
        status: Optional[str] = Query(default=None),
        sourceId: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        tasks, total = svc(request).tasks.list(status=status, source_id=sourceId, query=q, limit=limit, offset=offset)
        return envelope({"items": [t.to_dict() for t in tasks], "meta": _page_meta(total, limit, offset)})

    @router.post("/tasks", status_code=201)
    def create_task(body: TaskCreate, request: Request) -> dict[str, Any]:
        task = svc(request).tasks.create(
            name=body.name,
            description=body.description,
            source_id=body.sourceId,
            model_id=body.modelId,
            configuration=body.configuration,
            operator=body.operator,
            provenance=body.provenance,
        )
        return envelope(task.to_dict())

    @router.get("/tasks/{task_id}")
    def get_task(task_id: str, request: Request) -> dict[str, Any]:
        business = svc(request)
        task = business.tasks.get(task_id)
        latest_run = business.runs_repo.latest_for_task(task_id)
        events, event_total = business.events.list(task_id=task_id, limit=1)
        return envelope(
            {
                **task.to_dict(),
                "latestRun": latest_run.to_dict() if latest_run else None,
                "eventCount": event_total,
            }
        )

    @router.patch("/tasks/{task_id}")
    def update_task(task_id: str, body: TaskUpdate, request: Request) -> dict[str, Any]:
        task = svc(request).tasks.update(task_id, body.model_dump(exclude_none=True))
        return envelope(task.to_dict())

    @router.delete("/tasks/{task_id}")
    def delete_task(task_id: str, request: Request) -> dict[str, Any]:
        svc(request).tasks.delete(task_id)
        return envelope({"id": task_id, "deleted": True})

    # --------------------------------------------------------- task actions
    def require_task(request: Request, task_id: str):  # noqa: ANN201
        """Look the task up *before* touching the engine so a missing task is a 404."""
        return svc(request).tasks.get(task_id)

    @router.post("/tasks/{task_id}/start")
    def start_task(task_id: str, body: TaskStartRequest, request: Request) -> dict[str, Any]:
        business = svc(request)
        engine = vision(request)
        task = require_task(request, task_id)
        if engine.session_state().get("state") in ("running", "paused"):
            raise ConflictError(
                "the vision engine is busy with another session; stop it first", code="engine_busy"
            )
        source_id = body.sourceId or task.source_id or (task.configuration or {}).get("sourceId")
        if not source_id:
            raise BusinessError(
                "task has no source; import a source and set sourceId", code="source_required", status=422
            )
        # Pre-flight (OIV-004 P0-2): refuse to enter a long-running state with an
        # unusable input, returning a structured error before the engine starts.
        preflight = engine.sources.preflight(source_id)
        model_id = body.modelId or task.model_id or (task.configuration or {}).get("modelId")
        try:
            state = engine.start(
                source_id,
                model_id=model_id,
                backend=body.backend,
                target_fps=body.targetFps,
                queue_capacity=body.queueCapacity,
                loop=body.loop,
            )
        except SourceError as exc:
            raise BusinessError(exc.message, code=exc.code, status=422) from exc
        except Exception as exc:  # noqa: BLE001 - model load errors etc.
            raise EngineError(f"could not start the vision engine: {exc}", code="engine_start_failed") from exc

        info = engine.session_info()
        listener_obj = listener(request)
        try:
            if listener_obj is not None:
                run = listener_obj.begin(
                    task_id=task_id,
                    session_id=state.get("sessionId") or "",
                    source_id=info.get("sourceId") or source_id,
                    source_name=info.get("sourceName"),
                    model_id=info.get("modelId") or model_id,
                    backend=info.get("backend") or state.get("backend"),
                    model_load_ms=engine.model_load_ms(),
                )
            else:
                run = business.runs.start_run(
                    task_id=task_id,
                    session_id=state.get("sessionId") or "",
                    source_id=info.get("sourceId") or source_id,
                    source_name=info.get("sourceName"),
                    model_id=info.get("modelId") or model_id,
                    backend=info.get("backend") or state.get("backend"),
                )
        except BusinessError:
            engine.stop(run_status="stopped")
            raise
        task = business.tasks.mark_running(task_id, run_id=run.id)
        logger.info("task %s started run %s", task.code, run.id)
        return envelope({"task": task.to_dict(), "run": run.to_dict(), "engine": state, "source": preflight})

    @router.post("/tasks/{task_id}/pause")
    def pause_task(task_id: str, request: Request) -> dict[str, Any]:
        business = svc(request)
        engine = vision(request)
        require_task(request, task_id)
        if engine.session_state().get("state") != "running":
            raise ConflictError("no running engine session to pause", code="engine_not_running")
        engine.pause()
        task = business.tasks.mark_paused(task_id)
        return envelope({"task": task.to_dict(), "engine": engine.session_state()})

    @router.post("/tasks/{task_id}/resume")
    def resume_task(task_id: str, request: Request) -> dict[str, Any]:
        business = svc(request)
        engine = vision(request)
        require_task(request, task_id)
        if engine.session_state().get("state") != "paused":
            raise ConflictError("no paused engine session to resume", code="engine_not_paused")
        engine.resume()
        task = business.tasks.mark_resumed(task_id)
        return envelope({"task": task.to_dict(), "engine": engine.session_state()})

    @router.post("/tasks/{task_id}/stop")
    def stop_task(task_id: str, request: Request, body: TaskStopRequest | None = None) -> dict[str, Any]:
        """Stop a running task.

        Idempotent and concurrency-safe (OIV-004 P0-1):
        * the whole sequence is serialised per task;
        * a run that is already terminal is never re-finalised (measured values stay);
        * a repeat call returns the same final state with ``alreadyFinished: true``;
        * an already-cancelled task is never moved back to another status.
        """
        business = svc(request)
        engine = vision(request)
        require_task(request, task_id)
        requested = body.status if body else "completed"
        run_status = {"completed": "completed", "cancelled": "interrupted", "interrupted": "interrupted"}[requested]
        locks: TaskActionLocks = request.app.state.task_locks

        with locks(f"task:{task_id}"):
            task = business.tasks.get(task_id)
            latest_before = business.runs_repo.latest_for_task(task_id)
            engine_active = engine.session_state().get("state") in ("running", "paused")

            if task.status in ("completed", "cancelled", "failed") and not engine_active:
                # Nothing left to stop: report the stored outcome, mutate nothing.
                if engine_active:  # pragma: no cover - defence in depth
                    engine.stop(run_status="stopped")
                return envelope(
                    {
                        "task": task.to_dict(),
                        "run": latest_before.to_dict() if latest_before else None,
                        "alreadyFinished": True,
                        "outcome": "no-op",
                        "reason": f"task is already {task.status}",
                    }
                )

            listener_obj = listener(request)
            stats = engine.finish_stats()
            # 1) finalise the persisted run *before* the pipeline is torn down
            if engine_active:
                if listener_obj is not None and listener_obj.run_id:
                    run_once(lambda: listener_obj.finish(stats=stats, status=run_status))
                engine.stop(run_status=run_status)
            elif listener_obj is not None and listener_obj.run_id:
                run_once(lambda: listener_obj.finish(stats=stats, status=run_status))

            # 2) close any run still open for this task (crash / external shutdown)
            for open_run in business.runs.open_runs():
                if open_run.task_id == task_id:
                    run_once(
                        lambda r=open_run: business.runs.finish_run(
                            r.id,
                            status="completed" if run_status == "completed" else "interrupted",
                            stats=stats,
                            error_summary=None
                            if stats
                            else "engine session ended without a measured finalisation",
                        )
                    )

            # 3) move the task to its terminal status (compare-and-set inside the service)
            task = business.tasks.get(task_id)
            if task.status in ("running", "paused", "scheduled"):
                final = {"completed": "completed", "cancelled": "cancelled", "interrupted": "interrupted"}[requested]
                expected = (
                    ("running", "paused")
                    if final != "cancelled"
                    else ("scheduled", "running", "paused", "interrupted")
                )
                if task.status not in expected and final == "completed":
                    final = "cancelled"
                task = business.tasks.finish(task_id, final)

            latest_run = business.runs_repo.latest_for_task(task_id)
            return envelope(
                {
                    "task": task.to_dict(),
                    "run": latest_run.to_dict() if latest_run else None,
                    "alreadyFinished": False,
                    "outcome": "stopped" if engine_active else "finalised",
                    "reason": None,
                }
            )

    @router.post("/tasks/{task_id}/cancel")
    def cancel_task(task_id: str, request: Request) -> dict[str, Any]:
        business = svc(request)
        engine = vision(request)
        require_task(request, task_id)
        if engine.session_state().get("state") in ("running", "paused"):
            engine.stop(run_status="interrupted")
        task = business.tasks.cancel(task_id)
        return envelope({"task": task.to_dict()})

    # -------------------------------------------------------------- events
    @router.get("/events")
    def list_events(
        request: Request,
        status: Optional[str] = None,
        severity: Optional[str] = None,
        category: Optional[str] = None,
        taskId: Optional[str] = None,
        runId: Optional[str] = None,
        provenance: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        q: Optional[str] = None,
        sort: str = Query(default="desc", pattern="^(asc|desc)$"),
        limit: int = Query(default=25, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        events, total = svc(request).events.list(
            status=status,
            severity=severity,
            category=category,
            task_id=taskId,
            run_id=runId,
            provenance=provenance,
            since=since,
            until=until,
            query=q,
            sort=sort,
            limit=limit,
            offset=offset,
        )
        return envelope({"items": [e.to_dict() for e in events], "meta": _page_meta(total, limit, offset)})

    @router.post("/events", status_code=201)
    def create_manual_event(body: EventManualCreate, request: Request) -> dict[str, Any]:
        event = svc(request).events.create_manual(
            event_type=body.eventType,
            severity=body.severity,
            category=body.category,
            description=body.description,
            task_id=body.taskId,
            source_id=body.sourceId,
            operator=body.operator,
        )
        return envelope(event.to_dict())

    @router.get("/events/{event_id}")
    def get_event(event_id: str, request: Request) -> dict[str, Any]:
        business = svc(request)
        event = business.events.get(event_id)
        evidence = business.evidence_repo.list_for_event(event_id)
        return envelope({**event.to_dict(), "evidence": [e.to_dict() for e in evidence]})

    def _dispose(request: Request, event_id: str, action: str, operator: str, note: Optional[str]) -> dict[str, Any]:
        event = svc(request).events.dispose(event_id, action, operator=operator, note=note)
        return envelope(event.to_dict())

    @router.post("/events/{event_id}/acknowledge")
    def acknowledge_event(event_id: str, request: Request, body: EventAcknowledge | None = None) -> dict[str, Any]:
        b = body or EventAcknowledge()
        return _dispose(request, event_id, "acknowledge", b.operator, b.note)

    @router.post("/events/{event_id}/resolve")
    def resolve_event(event_id: str, request: Request, body: EventResolve) -> dict[str, Any]:
        return _dispose(request, event_id, "resolve", body.operator, body.note)

    @router.post("/events/{event_id}/false-positive")
    def false_positive_event(event_id: str, request: Request, body: EventResolve) -> dict[str, Any]:
        return _dispose(request, event_id, "false_positive", body.operator, body.note)

    @router.post("/events/{event_id}/reopen")
    def reopen_event(event_id: str, request: Request, body: EventAcknowledge | None = None) -> dict[str, Any]:
        b = body or EventAcknowledge()
        return _dispose(request, event_id, "reopen", b.operator, b.note)

    # ---------------------------------------------------------------- runs
    @router.get("/runs")
    def list_runs(
        request: Request,
        taskId: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = Query(default=25, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        runs, total = svc(request).runs.list(task_id=taskId, status=status, limit=limit, offset=offset)
        return envelope({"items": [r.to_dict() for r in runs], "meta": _page_meta(total, limit, offset)})

    @router.get("/runs/{run_id}")
    def get_run(run_id: str, request: Request) -> dict[str, Any]:
        business = svc(request)
        run = business.runs.get(run_id)
        events, total = business.events.list(run_id=run_id, limit=200)
        task = business.tasks_repo.get(run.task_id)
        return envelope(
            {
                **run.to_dict(),
                "task": task.to_dict() if task else None,
                "events": [e.to_dict() for e in events],
                "eventTotal": total,
            }
        )

    # ------------------------------------------------------------- reports
    @router.get("/reports/summary")
    def report_summary(request: Request, days: int = Query(default=7, ge=1, le=365)) -> dict[str, Any]:
        return envelope(svc(request).summary(days=days))

    @router.get("/reports/overview")
    def report_overview(request: Request) -> dict[str, Any]:
        """Aggregates for the Overview page (real persisted records only)."""
        return envelope(svc(request).overview())

    @router.get("/reports/runs/{run_id}")
    def run_report(run_id: str, request: Request) -> dict[str, Any]:
        business = svc(request)
        report = build_run_report(business, run_id)
        return envelope(report)

    @router.get("/reports/runs/{run_id}/export")
    def export_run_report(
        run_id: str,
        request: Request,
        format: str = Query(default="json", pattern="^(json|csv)$"),
    ) -> Response:
        business = svc(request)
        report = build_run_report(business, run_id)
        stamp = report["run"]["startTime"][:19].replace(":", "").replace("-", "")
        base = f"openinspect-run-{report['run']['id']}-{stamp}"
        if format == "json":
            payload = json.dumps(report, indent=2, ensure_ascii=False)
            return Response(
                content=payload,
                media_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{base}.json"'},
            )
        csv_text = report_to_csv(report)
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{base}.csv"'},
        )

    @router.get("/reports/summary/export")
    def export_summary_report(
        request: Request,
        format: str = Query(default="json", pattern="^(json|csv)$"),
        days: int = Query(default=7, ge=1, le=365),
    ) -> Response:
        business = svc(request)
        summary = business.summary(days=days)
        if format == "json":
            return Response(
                content=json.dumps(summary, indent=2, ensure_ascii=False),
                media_type="application/json",
                headers={"Content-Disposition": 'attachment; filename="openinspect-summary.json"'},
            )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["section", "metric", "value"])
        writer.writerow(["summary", "generatedAt", summary["generatedAt"]])
        writer.writerow(["summary", "windowDays", summary["windowDays"]])
        for key, value in summary["tasks"]["byStatus"].items():
            writer.writerow(["tasks", f"status:{key}", value])
        for key, value in summary["events"]["byStatus"].items():
            writer.writerow(["events", f"status:{key}", value])
        for key, value in summary["events"]["bySeverity"].items():
            writer.writerow(["events", f"severity:{key}", value])
        for key, value in summary["runs"]["overall"].items():
            writer.writerow(["runs", key, value])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="openinspect-summary.csv"'},
        )

    return router


# ---------------------------------------------------------------- report body
def build_run_report(business, run_id: str) -> dict[str, Any]:  # noqa: ANN001
    run = business.runs.get(run_id)
    task = business.tasks_repo.get(run.task_id)
    events, total = business.events.list(run_id=run_id, limit=500)
    severity = business.events_repo.count_by_severity(run_id)
    status_counts = business.events_repo.count_by_status()
    return {
        "reportType": "inspection-run",
        "generatedAt": business.db.scalar("SELECT strftime('%Y-%m-%dT%H:%M:%fZ','now')"),
        "provenance": {
            "events": run.provenance,
            "metrics": "measured" if run.result_summary.get("measured", {}).get("frames") else "unavailable",
            "note": "All latency and throughput values are measured by the vision pipeline; missing values are null.",
        },
        "task": task.to_dict() if task else None,
        "run": run.to_dict(),
        "statistics": {
            "processedFrames": run.processed_frames,
            "droppedFrames": run.dropped_frames,
            "failedFrames": run.failed_frames,
            "averageFps": run.average_fps,
            "p50LatencyMs": run.p50_latency_ms,
            "p95LatencyMs": run.p95_latency_ms,
            "p95EndToEndMs": run.p95_e2e_ms,
            "elapsedSeconds": run.elapsed_seconds,
            "modelLoadMs": run.model_load_ms,
            "unavailable": run.result_summary.get("unavailable", []),
        },
        "events": {
            "total": total,
            "bySeverity": severity,
            "byStatus": status_counts,
            "items": [e.to_dict() for e in events],
        },
        "source": run.result_summary.get("sourceName") or run.source_name,
        "model": run.model_id,
        "backend": run.backend,
    }


def report_to_csv(report: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    run = report["run"]
    writer.writerow(["section", "field", "value"])
    writer.writerow(["run", "id", run["id"]])
    writer.writerow(["run", "taskId", run["taskId"]])
    writer.writerow(["run", "taskCode", (report.get("task") or {}).get("code")])
    writer.writerow(["run", "status", run["status"]])
    writer.writerow(["run", "startTime", run["startTime"]])
    writer.writerow(["run", "endTime", run["endTime"]])
    writer.writerow(["run", "source", report.get("source")])
    writer.writerow(["run", "model", report.get("model")])
    writer.writerow(["run", "backend", report.get("backend")])
    for key, value in report["statistics"].items():
        writer.writerow(["statistics", key, "" if value is None else value])
    writer.writerow(["events", "total", report["events"]["total"]])
    for key, value in report["events"]["bySeverity"].items():
        writer.writerow(["events", f"severity:{key}", value])
    writer.writerow([])
    writer.writerow(["event code", "timestamp", "severity", "status", "category", "confidence", "provenance", "description", "frameId"])
    for item in report["events"]["items"]:
        writer.writerow(
            [
                item["code"],
                item["timestamp"],
                item["severity"],
                item["status"],
                item["category"],
                "" if item["confidence"] is None else f"{item['confidence']:.4f}",
                item["provenance"],
                item["description"],
                "" if item["frameId"] is None else item["frameId"],
            ]
        )
    return buf.getvalue()
