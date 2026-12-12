"""InspectionRun lifecycle and measured summaries.

A run is created when the engine session starts and finalised when it stops,
completes or fails. Every numeric field is either measured by the pipeline or
``NULL`` — nothing is estimated or back-filled with plausible-looking numbers.

On restart, runs that were still ``running``/``paused`` are marked
``interrupted`` with an explicit error summary.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

from ..database import Database
from ..models import InspectionRun, utcnow_iso
from ..repositories.events import EventRepository
from ..repositories.runs import RunRepository
from .errors import ConflictError, NotFoundError

logger = logging.getLogger(__name__)


def _percentile(values: list[float], p: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 3)


class RunService:
    def __init__(self, db: Database, runs: RunRepository, events: EventRepository) -> None:
        self.db = db
        self.runs = runs
        self.events = events

    # ----------------------------------------------------------------- reads
    def get(self, run_id: str) -> InspectionRun:
        run = self.runs.get(run_id)
        if run is None:
            raise NotFoundError(f"inspection run '{run_id}' does not exist", code="run_not_found")
        return run

    def list(self, **filters: Any) -> tuple[list[InspectionRun], int]:
        return self.runs.list(**filters)

    def open_runs(self) -> list[InspectionRun]:
        return self.runs.open_runs()

    # ---------------------------------------------------------------- create
    def start_run(
        self,
        *,
        task_id: str,
        session_id: str,
        source_id: Optional[str],
        source_name: Optional[str],
        model_id: Optional[str],
        backend: Optional[str],
        provenance: str = "model_inference",
    ) -> InspectionRun:
        active = self.runs.open_runs()
        if active:
            raise ConflictError(
                f"run {active[0].id} for task {active[0].task_id} is still open; stop it first", code="run_active"
            )
        run = InspectionRun(
            id=f"run-{uuid.uuid4().hex[:10]}",
            task_id=task_id,
            session_id=session_id,
            source_id=source_id,
            source_name=source_name,
            model_id=model_id,
            backend=backend,
            status="running",
            start_time=utcnow_iso(),
            provenance=provenance,
        )
        return self.runs.insert(run)

    def progress(
        self,
        run_id: str,
        *,
        processed_frames: int,
        dropped_frames: int,
        failed_frames: int = 0,
        fps: Optional[float] = None,
    ) -> None:
        """Cheap periodic checkpoint so a crash still leaves partial measurements."""
        self.runs.update_summary(
            run_id,
            {
                "processed_frames": int(processed_frames),
                "dropped_frames": int(dropped_frames),
                "failed_frames": int(failed_frames),
                "average_fps": round(fps, 2) if fps else None,
            },
        )

    def set_status(self, run_id: str, status: str) -> None:
        self.runs.update_summary(run_id, {"status": status})

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        stats: dict[str, Any],
        model_load_ms: Optional[float] = None,
        error_summary: Optional[str] = None,
        source_name: Optional[str] = None,
        model_id: Optional[str] = None,
        backend: Optional[str] = None,
    ) -> InspectionRun:
        if status not in ("completed", "stopped", "interrupted", "failed"):
            raise ConflictError(f"cannot finish a run with status '{status}'", code="invalid_status")
        run = self.get(run_id)
        if run.status in ("completed", "stopped", "interrupted", "failed"):
            # A closed run is final: a late/duplicate finalisation must never
            # overwrite the measured summary (e.g. a Stop pressed after the clip
            # reached EOF and the listener already closed the run).
            return run
        end = utcnow_iso()
        start_ms = _iso_to_ms(run.start_time)
        end_ms = _iso_to_ms(end)
        elapsed = round((end_ms - start_ms) / 1000.0, 2) if start_ms and end_ms and end_ms >= start_ms else None

        inference = [float(v) for v in (stats.get("inference_ms_window") or [])]
        e2e = [float(v) for v in (stats.get("e2e_ms_window") or [])]
        queue_age = [float(v) for v in (stats.get("queue_age_ms_window") or [])]
        processed = int(stats.get("frames_processed") or 0)
        dropped = int(stats.get("frames_dropped") or 0)
        measured_fps = None
        if processed and elapsed and elapsed >= 1.0:
            # Rate over the measured run window (only meaningful for >= 1 s).
            measured_fps = round(processed / elapsed, 2)
        elif processed and stats.get("fps"):
            # Short run or no clock window: use the pipeline's own measured FPS,
            # never a placeholder value.
            measured_fps = round(float(stats["fps"]), 2)

        severity_counts = self.events.count_by_severity(run_id)
        total_events = sum(severity_counts.values())
        open_events = int(
            self.db.scalar(
                "SELECT COUNT(*) FROM inspection_events WHERE run_id = ? AND status = 'open'", (run_id,)
            )
            or 0
        )
        summary = {
            "status": status,
            "end_time": end,
            "elapsed_seconds": elapsed,
            "processed_frames": processed,
            "dropped_frames": dropped,
            "failed_frames": int(stats.get("frames_failed") or 0),
            "average_fps": measured_fps,
            "p50_latency_ms": _percentile(inference, 0.5),
            "p95_latency_ms": _percentile(inference, 0.95),
            "p95_e2e_ms": _percentile(e2e, 0.95),
            "model_load_ms": model_load_ms,
            "events_total": total_events,
            "events_open": open_events,
            "events_by_severity": severity_counts,
            "result_summary": {
                "sourceName": source_name or run.source_name,
                "modelId": model_id or run.model_id,
                "backend": backend or run.backend,
                "loops": int(stats.get("loops") or 0),
                "queueCapacity": stats.get("queue_capacity"),
                "queueMaxDepth": stats.get("queue_max_depth"),
                "inferenceSamples": len(inference),
                "endToEndSamples": len(e2e),
                "inferenceAvgMs": _percentile(inference, 0.5),
                "endToEndAvgMs": round(sum(e2e) / len(e2e), 3) if e2e else None,
                "queueAgeAvgMs": round(sum(queue_age) / len(queue_age), 3) if queue_age else None,
                "lastFrameId": int(stats.get("last_frame_id") or 0),
                "measured": {
                    "frames": True,
                    "fps": measured_fps is not None,
                    "p95Latency": bool(inference),
                    "p95EndToEnd": bool(e2e),
                },
                "unavailable": [
                    k
                    for k, ok in (
                        ("average_fps", measured_fps is not None),
                        ("p95_latency_ms", bool(inference)),
                        ("p95_e2e_ms", bool(e2e)),
                    )
                    if not ok
                ],
            },
            "error_summary": error_summary,
        }
        self.runs.update_summary(run_id, summary)
        logger.info(
            "run %s finished: status=%s frames=%d dropped=%d fps=%s p95=%s",
            run_id,
            status,
            processed,
            dropped,
            measured_fps,
            summary["p95_latency_ms"],
        )
        return self.get(run_id)

    def recovery(self) -> list[InspectionRun]:
        """Mark runs left open by a previous process as interrupted."""
        open_runs = self.runs.open_runs()
        now = utcnow_iso()
        for run in open_runs:
            self.runs.mark_interrupted(
                run.id,
                end_time=now,
                reason="service restarted before the run finished; measurements are partial",
            )
            logger.warning("run %s was %s at shutdown -> interrupted", run.id, run.status)
        return [self.get(r.id) for r in open_runs]

    def stats(self) -> dict[str, Any]:
        return {
            "total": self.runs.count(),
            "byStatus": self.runs.count_by_status(),
            "aggregate": self.runs.aggregate_since(),
        }


def _iso_to_ms(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    from datetime import datetime

    try:
        return datetime.fromisoformat(value).timestamp() * 1000.0
    except ValueError:
        return None
