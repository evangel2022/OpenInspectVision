"""Bridge between the vision engine (Phase 2) and the persistence layer (Phase 3).

The engine is not modified: :class:`VisionRuntime` notifies this listener at
well-defined points (run started / frame processed / error / finished), and the
listener translates real inference output into persisted runs and events.

Threading: ``on_frame`` is called from the pipeline's inference worker thread.
Database writes are short (SQLite WAL, prepared statements), errors are caught
and logged so a persistence problem can never take the vision pipeline down.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Optional

import psutil

from .db.models import InspectionEvent, InspectionRun
from .db.services import BusinessService, DetectionEventPolicy
from .db.services.errors import BusinessError

logger = logging.getLogger(__name__)

CHECKPOINT_EVERY = 50  # frames between periodic run checkpoints


class BusinessListener:
    """Receives engine callbacks and persists runs + events."""

    def __init__(self, service: BusinessService) -> None:
        self.service = service
        self.policy = service.policy
        self._lock = threading.Lock()
        self._run_id: Optional[str] = None
        self._last_run_id: Optional[str] = None
        self._task_id: Optional[str] = None
        self._frames = 0
        self._last_error: Optional[str] = None
        self._model_load_ms: Optional[float] = None
        self._events_written = 0
        self._persist_errors = 0

    # ---------------------------------------------------------------- queries
    @property
    def run_id(self) -> Optional[str]:
        return self._run_id

    @property
    def task_id(self) -> Optional[str]:
        return self._task_id

    def state(self) -> dict[str, Any]:
        return {
            "runId": self._run_id,
            "taskId": self._task_id,
            "eventsWritten": self._events_written,
            "persistErrors": self._persist_errors,
            "lastError": self._last_error,
        }

    def begin(
        self,
        *,
        task_id: str,
        session_id: str,
        source_id: Optional[str],
        source_name: Optional[str],
        model_id: Optional[str],
        backend: Optional[str],
        model_load_ms: Optional[float] = None,
    ) -> InspectionRun:
        """Open a run for a task that was just started on the engine."""
        with self._lock:
            run = self.service.runs.start_run(
                task_id=task_id,
                session_id=session_id,
                source_id=source_id,
                source_name=source_name,
                model_id=model_id,
                backend=backend,
                provenance="model_inference",
            )
            self._run_id = run.id
            self._last_run_id = run.id
            self._task_id = task_id
            self._frames = 0
            self._events_written = 0
            self._model_load_ms = model_load_ms
            self._last_error = None
            self.policy.forget_run(run.id)
        logger.info("run %s opened for task %s", run.id, task_id)
        return run

    # ------------------------------------------------------------- callbacks
    def on_frame(self, frame) -> None:  # noqa: ANN001 - FrameResult from the pipeline
        run_id = self._run_id
        if run_id is None:
            return
        self._frames += 1
        try:
            if frame.provenance == "model_inference" and frame.detections:
                detections = [d.to_dict() for d in frame.detections]
                eligible = self.policy.eligible(run_id, detections)
                for item in eligible:
                    stored = self.service.events.record_detection(
                        event_type="object_detected",
                        severity=item.severity,
                        category=item.category,
                        description=item.description,
                        confidence=item.score,
                        source_id=frame.source_id,
                        source_name=None,
                        frame_id=frame.frame_id,
                        task_id=self._task_id,
                        run_id=run_id,
                        provenance="model_inference",
                        dedupe_key=item.dedupe_key,
                        detections=[
                            d for d in detections if d.get("label") == item.label and float(d.get("score", 0)) >= item.score
                        ][:3],
                    )
                    if stored is not None:
                        self._events_written += 1
                        self.policy.mark_emitted(run_id, item.dedupe_key)
            if self._frames % CHECKPOINT_EVERY == 0:
                self.service.runs.progress(
                    run_id,
                    processed_frames=frame.frame_id if frame.frame_id > 0 else self._frames,
                    dropped_frames=frame.dropped_frames,
                    fps=frame.fps,
                )
        except BusinessError as exc:
            self._persist_errors += 1
            logger.warning("event persistence rejected: %s", exc)
        except Exception:  # noqa: BLE001 - never break the vision pipeline
            self._persist_errors += 1
            logger.exception("event persistence failed")

    def on_error(self, code: str, message: str) -> None:
        self._last_error = f"{code}: {message}"
        logger.warning("engine error during run %s: %s", self._run_id, self._last_error)

    def on_paused(self) -> None:
        if self._run_id:
            try:
                self.service.runs.set_status(self._run_id, "paused")
            except Exception:  # noqa: BLE001
                logger.exception("could not persist pause")

    def on_resumed(self) -> None:
        if self._run_id:
            try:
                self.service.runs.set_status(self._run_id, "running")
            except Exception:  # noqa: BLE001
                logger.exception("could not persist resume")

    def finish(self, *, stats: dict[str, Any], status: str = "completed", reason: Optional[str] = None) -> Optional[InspectionRun]:
        """Close the open run with measured values and move the task to its final state."""
        with self._lock:
            run_id, task_id = self._run_id, self._task_id
            self._run_id = None
            self._task_id = None
        if run_id is None:
            # The run was already finalised (e.g. the pipeline completed at EOF).
            # Re-finishing with an empty stats dict would wipe the measured summary,
            # so return the stored record untouched.
            latest_id = self._last_run_id
            if latest_id:
                try:
                    return self.service.runs.get(latest_id)
                except BusinessError:
                    return None
            return None
        error_summary = reason or self._last_error
        try:
            run = self.service.runs.finish_run(
                run_id,
                status=status,
                stats=stats,
                model_load_ms=self._model_load_ms,
                error_summary=error_summary,
            )
        except Exception:  # noqa: BLE001
            logger.exception("could not finalise run %s", run_id)
            return None
        if task_id:
            final = "completed" if status == "completed" else ("failed" if status == "failed" else "interrupted")
            try:
                task = self.service.tasks.get(task_id)
                if task.status in ("running", "paused"):
                    self.service.tasks.finish(task_id, final)
            except BusinessError:
                pass
            except Exception:  # noqa: BLE001
                logger.exception("could not finalise task %s", task_id)
        self.policy.forget_run(run_id)
        return run

    def attach_task(self, task_id: str) -> None:
        """Link the current (already running) engine session to a task (adopt flow)."""
        self._task_id = task_id
        if self._run_id:
            self.service.db.execute_safe("UPDATE inspection_runs SET task_id = ? WHERE id = ?", (task_id, self._run_id))
            self.service.db.execute_safe(
                "UPDATE inspection_events SET task_id = ? WHERE run_id = ?", (task_id, self._run_id)
            )
            logger.info("run %s adopted by task %s", self._run_id, task_id)


def psutil_rss_mb() -> float:
    return round(psutil.Process().memory_info().rss / (1024 * 1024), 1)
