"""Facade wiring the repositories and services over one database."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from ..database import Database
from ..models import ModelRecord, utcnow_iso
from ..repositories import EventRepository, ModelRepository, RunRepository, TaskRepository
from ..repositories.models import EvidenceRepository
from .detection_events import DetectionEventPolicy
from .events import EventService
from .runs import RunService
from .tasks import TaskService

logger = logging.getLogger(__name__)


@dataclass
class RecoveryReport:
    interrupted_tasks: list[str]
    interrupted_runs: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {"interruptedTasks": self.interrupted_tasks, "interruptedRuns": self.interrupted_runs}


class BusinessService:
    """Single entry point used by the API router and the vision listener."""

    def __init__(
        self,
        db: Database,
        *,
        event_policy: Optional[DetectionEventPolicy] = None,
    ) -> None:
        self.db = db
        self.tasks_repo = TaskRepository(db)
        self.events_repo = EventRepository(db)
        self.runs_repo = RunRepository(db)
        self.models_repo = ModelRepository(db)
        self.evidence_repo = EvidenceRepository(db)

        self.policy = event_policy or DetectionEventPolicy()

        self.tasks = TaskService(db, self.tasks_repo)
        self.events = EventService(db, self.events_repo, self.policy)
        self.runs = RunService(db, self.runs_repo, self.events_repo)
        self.models = self.models_repo

    # --------------------------------------------------------------- recovery
    def recover(self) -> RecoveryReport:
        runs = self.runs.recovery()
        tasks = self.tasks.recover_after_restart()
        return RecoveryReport(
            interrupted_tasks=[t.code for t in tasks],
            interrupted_runs=[r.id for r in runs],
        )

    # ----------------------------------------------------------------- models
    def register_model(
        self,
        *,
        model_id: str,
        name: str,
        version: str,
        fmt: str,
        model_path: str,
        sha256: str,
        license_name: str,
        metadata: dict[str, Any],
    ) -> ModelRecord:
        return self.models.upsert(
            model_id=model_id,
            name=name,
            version=version,
            fmt=fmt,
            model_path=model_path,
            sha256=sha256,
            license_name=license_name,
            metadata=metadata,
            created_at=utcnow_iso(),
        )

    # -------------------------------------------------------------- reporting
    def summary(self, *, days: int = 7) -> dict[str, Any]:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).astimezone().isoformat(timespec="seconds")
        task_counts = self.tasks_repo.count_by_status()
        event_counts = self.events_repo.count_by_status()
        severity_counts = self.events_repo.count_by_severity()
        run_counts = self.runs_repo.count_by_status()
        recent_runs, _ = self.runs_repo.list(limit=10)
        recent_events, _ = self.events_repo.list(limit=10)
        return {
            "generatedAt": utcnow_iso(),
            "windowDays": days,
            "tasks": {
                "total": self.tasks_repo.count(),
                "byStatus": task_counts,
                "completionRatePct": _rate(task_counts.get("completed", 0), self.tasks_repo.count()),
            },
            "events": {
                "total": self.events_repo.count(),
                "byStatus": event_counts,
                "bySeverity": severity_counts,
                "last24h": self.events_repo.count_since(
                    (datetime.now(timezone.utc) - timedelta(hours=24)).astimezone().isoformat(timespec="seconds")
                ),
                "windowCount": self.events_repo.count_since(since),
            },
            "runs": {
                "total": self.runs_repo.count(),
                "byStatus": run_counts,
                "window": self.runs_repo.aggregate_since(since),
                "overall": self.runs_repo.aggregate_since(),
            },
            "recentRuns": [r.to_dict() for r in recent_runs],
            "recentEvents": [e.to_dict() for e in recent_events],
            "categories": self.events_repo.categories(),
            "provenance": {
                "modelInference": _provenance_count(self.db, "model_inference"),
                "manual": _provenance_count(self.db, "manual"),
                "simulation": _provenance_count(self.db, "simulation"),
            },
        }

    # --------------------------------------------------------------- overview
    def overview(self) -> dict[str, Any]:
        task_counts = self.tasks_repo.count_by_status()
        event_counts = self.events_repo.count_by_status()
        severity_counts = self.events_repo.count_by_severity()
        active = self.tasks_repo.active_task()
        latest_runs, _ = self.runs_repo.list(limit=5)
        return {
            "tasks": {
                "total": self.tasks_repo.count(),
                "byStatus": task_counts,
                "activeTaskId": active.id if active else None,
                "activeTaskCode": active.code if active else None,
            },
            "events": {
                "total": self.events_repo.count(),
                "byStatus": event_counts,
                "bySeverity": severity_counts,
                "open": event_counts.get("open", 0),
                "critical": severity_counts.get("critical", 0),
            },
            "runs": {
                "total": self.runs_repo.count(),
                "latest": [r.to_dict() for r in latest_runs],
                "aggregate": self.runs_repo.aggregate_since(),
            },
            "generatedAt": utcnow_iso(),
        }


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator * 100, 1) if denominator else 0.0


def _provenance_count(db: Database, provenance: str) -> int:
    return int(db.scalar("SELECT COUNT(*) FROM inspection_events WHERE provenance = ?", (provenance,)) or 0)
