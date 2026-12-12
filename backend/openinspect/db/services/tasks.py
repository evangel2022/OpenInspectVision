"""InspectionTask business rules.

Responsibilities:
* creation with validation and a unique human-readable code;
* the explicit state machine (scheduled → running → paused → … ) with atomic
  compare-and-set transitions so two concurrent requests cannot both "start";
* duplicate-run prevention: a task can only have one open run, and only one
  task can own the single local vision engine at a time;
* restart recovery: tasks that were running/paused when the process died are
  marked ``interrupted`` — never left looking active.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

from ..database import Database
from ..models import TASK_TRANSITIONS, InspectionTask, utcnow_iso
from ..repositories.tasks import TaskRepository
from .errors import ConflictError, NotFoundError, ValidationError

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = ("running", "paused")


class TaskService:
    #: Fields an operator may change through PATCH (status is transition-only).
    _UPDATABLE = ("name", "description", "source_id", "model_id", "configuration")

    def __init__(self, db: Database, tasks: TaskRepository) -> None:
        self.db = db
        self.tasks = tasks

    # ----------------------------------------------------------------- reads
    def get(self, task_id: str) -> InspectionTask:
        task = self.tasks.get(task_id)
        if task is None:
            raise NotFoundError(f"inspection task '{task_id}' does not exist", code="task_not_found")
        return task

    def list(self, **filters: Any) -> tuple[list[InspectionTask], int]:
        return self.tasks.list(**filters)

    def active(self) -> Optional[InspectionTask]:
        return self.tasks.active_task()

    # ---------------------------------------------------------------- create
    def create(
        self,
        *,
        name: str,
        description: str = "",
        source_id: Optional[str] = None,
        model_id: Optional[str] = None,
        configuration: Optional[dict[str, Any]] = None,
        operator: str = "local",
        provenance: str = "manual",
    ) -> InspectionTask:
        name = (name or "").strip()
        if not name:
            raise ValidationError("task name is required", code="invalid_name")
        if len(name) > 120:
            raise ValidationError("task name must be at most 120 characters", code="invalid_name")
        if provenance not in ("manual", "simulation", "model_inference"):
            raise ValidationError(f"invalid provenance '{provenance}'", code="invalid_provenance")
        config = configuration or {}
        if source_id is None:
            source_id = config.get("sourceId")
        if model_id is None:
            model_id = config.get("modelId")

        now = utcnow_iso()
        # Duplicate-name protection: an identical active task name is rejected.
        existing_active, _ = self.tasks.list(status="running", limit=100)
        existing_paused, _ = self.tasks.list(status="paused", limit=100)
        for other in (*existing_active, *existing_paused):
            if other.name.strip().lower() == name.lower():
                raise ConflictError(
                    f"an active task with the name '{name}' already exists ({other.code})",
                    code="duplicate_task",
                )

        for attempt in range(5):
            code = ""  # allocated atomically inside the insert transaction
            task = InspectionTask(
                id=f"task-{uuid.uuid4().hex[:10]}",
                code=code,
                name=name,
                description=description.strip(),
                source_id=source_id,
                model_id=model_id,
                status="scheduled",
                configuration=config,
                created_at=now,
                updated_at=now,
                operator=operator,
                provenance=provenance,
            )
            try:
                return self.tasks.insert(task)
            except Exception as exc:  # noqa: BLE001 - unique code race
                if "UNIQUE" not in str(exc).upper() or attempt == 4:
                    raise
                now = utcnow_iso()
        raise AssertionError("unreachable")

    # ---------------------------------------------------------------- update

    def update(self, task_id: str, changes: dict[str, Any], *, operator: str = "local") -> InspectionTask:
        task = self.get(task_id)
        if task.status in ("completed", "cancelled"):
            raise ConflictError(
                f"task {task.code} is {task.status} and can no longer be modified", code="task_frozen"
            )
        clean: dict[str, Any] = {}
        for key in self._UPDATABLE:
            if key not in changes:
                continue
            value = changes[key]
            if key == "name":
                value = (value or "").strip()
                if not value:
                    raise ValidationError("task name must not be empty", code="invalid_name")
                if len(value) > 120:
                    raise ValidationError("task name must be at most 120 characters", code="invalid_name")
            if key == "description":
                value = (value or "").strip()
            clean[key] = value
        if not clean:
            raise ValidationError("no updatable fields were provided", code="nothing_to_update")
        if "name" in clean:
            others, _ = self.tasks.list(limit=200)
            for other in others:
                if other.id != task.id and other.status in ACTIVE_STATUSES and other.name.lower() == clean["name"].lower():
                    raise ConflictError("another active task uses that name", code="duplicate_task")
        updated = self.tasks.update(task_id, clean, updated_at=utcnow_iso())
        if updated is None:
            raise NotFoundError(f"inspection task '{task_id}' does not exist", code="task_not_found")
        logger.info("task %s updated by %s: %s", updated.code, operator, sorted(clean))
        return updated

    # ------------------------------------------------------------ transitions
    def _transition(
        self,
        task_id: str,
        new_status: str,
        *,
        expected: tuple[str, ...],
        extra: dict[str, Any] | None = None,
        error_code: str,
    ) -> InspectionTask:
        task = self.get(task_id)
        if task.status not in expected:
            allowed = TASK_TRANSITIONS.get(task.status, ())
            raise ConflictError(
                f"cannot move task {task.code} from '{task.status}' to '{new_status}'"
                + (f" (allowed: {', '.join(allowed)})" if allowed else " (terminal state)"),
                code=error_code,
            )
        ok = self.tasks.compare_and_set_status(
            task_id, expected=expected, new_status=new_status, updated_at=utcnow_iso(), extra=extra
        )
        if not ok:
            current = self.get(task_id)
            raise ConflictError(
                f"task {current.code} changed concurrently (now '{current.status}')", code="state_race"
            )
        return self.get(task_id)

    def mark_running(self, task_id: str, *, run_id: str, started_at: Optional[str] = None) -> InspectionTask:
        task = self.get(task_id)
        extra: dict[str, Any] = {"current_run_id": run_id}
        if task.started_at is None:
            extra["started_at"] = started_at or utcnow_iso()
        return self._transition(
            task_id, "running", expected=("scheduled", "paused", "interrupted"), extra=extra, error_code="invalid_transition"
        )

    def mark_paused(self, task_id: str) -> InspectionTask:
        return self._transition(task_id, "paused", expected=("running",), error_code="invalid_transition")

    def mark_resumed(self, task_id: str) -> InspectionTask:
        return self._transition(task_id, "running", expected=("paused",), error_code="invalid_transition")

    def finish(self, task_id: str, status: str) -> InspectionTask:
        if status not in ("completed", "interrupted", "failed", "cancelled"):
            raise ValidationError(f"invalid terminal status '{status}'", code="invalid_status")
        expected = {
            "completed": ("running", "paused", "interrupted", "scheduled"),
            "interrupted": ("running", "paused"),
            "failed": ("running", "paused", "scheduled"),
            "cancelled": ("scheduled", "running", "paused", "interrupted"),
        }[status]
        now = utcnow_iso()
        extra = {"completed_at": now, "current_run_id": None}
        return self._transition(task_id, status, expected=expected, extra=extra, error_code="invalid_transition")

    def cancel(self, task_id: str) -> InspectionTask:
        return self.finish(task_id, "cancelled")

    def delete(self, task_id: str) -> None:
        task = self.get(task_id)
        if task.status in ACTIVE_STATUSES:
            raise ConflictError(f"task {task.code} is {task.status}; stop it before deleting", code="task_active")
        if not self.tasks.delete(task_id):
            raise NotFoundError(f"inspection task '{task_id}' does not exist", code="task_not_found")

    # --------------------------------------------------------------- recovery
    def recover_after_restart(self) -> list[InspectionTask]:
        """Mark orphaned active tasks as interrupted (never pretend they still run)."""
        now = utcnow_iso()
        rows = self.db.query(
            "SELECT id, code FROM inspection_tasks WHERE status IN ('running','paused')"
        )
        if not rows:
            return []
        self.tasks.bulk_status(from_statuses=ACTIVE_STATUSES, to_status="interrupted", updated_at=now, completed_at=now)
        recovered = []
        for row in rows:
            task = self.tasks.get(row["id"])
            if task:
                recovered.append(task)
                logger.warning("task %s was %s at shutdown -> marked interrupted", task.code, "active")
        return recovered
