"""Optional demo seed data (all records are explicitly ``provenance=simulation``).

Seeding is opt-in (``OIV_SEED_DEMO_DATA=1``) and only runs on an *empty*
database. It exists so the console can be demonstrated without fabricating
anything silently: every seeded task/event is marked ``simulation`` and the UI
shows that provenance badge.
"""

from __future__ import annotations

import logging

from .models import InspectionEvent, InspectionRun, InspectionTask, utcnow_iso
from .services import BusinessService

logger = logging.getLogger(__name__)


def seed_if_empty(service: BusinessService) -> bool:
    if service.tasks_repo.count() > 0 or service.events_repo.count() > 0:
        return False
    now = utcnow_iso()
    task = InspectionTask(
        id="task-demo-0001",
        code=service.tasks_repo.next_code(),
        name="Demo walkthrough (simulation)",
        description="Seeded example task — recorded with provenance=simulation, not real inspection data.",
        source_id=None,
        model_id=None,
        status="completed",
        configuration={"seeded": True},
        created_at=now,
        updated_at=now,
        started_at=now,
        completed_at=now,
        operator="demo",
        provenance="simulation",
    )
    service.tasks_repo.insert(task)
    run = InspectionRun(
        id="run-demo-0001",
        task_id=task.id,
        session_id=None,
        source_id=None,
        source_name="demo-synthetic.mp4",
        model_id="ssd-mobilenet-v1-coco",
        backend="cpu",
        status="completed",
        start_time=now,
        end_time=now,
        elapsed_seconds=18.0,
        processed_frames=450,
        dropped_frames=0,
        average_fps=None,
        p95_latency_ms=None,
        p95_e2e_ms=None,
        result_summary={
            "measured": {"frames": False, "fps": False, "p95Latency": False, "p95EndToEnd": False},
            "unavailable": ["average_fps", "p95_latency_ms", "p95_e2e_ms"],
            "seeded": True,
        },
        provenance="simulation",
    )
    service.runs_repo.insert(run)
    rows = [
        ("open", "major", "safety", "Simulated: person without high-visibility vest near hazard zone"),
        ("resolved", "minor", "object-detection", "Simulated: pallet left outside the marked storage bay"),
        ("acknowledged", "info", "traffic", "Simulated: forklift approaching the pedestrian walkway"),
    ]
    for status, severity, category, description in rows:
        event = InspectionEvent(
            id=f"evt-demo-{len(description)}-{severity}",
            code=service.events_repo.next_code(),
            task_id=task.id,
            run_id=run.id,
            event_type="object_detected",
            severity=severity,
            category=category,
            confidence=0.75,
            description=description,
            source_id=None,
            source_name="demo-synthetic.mp4",
            frame_id=None,
            timestamp=now,
            provenance="simulation",
            status=status,
            created_at=now,
        )
        service.events_repo.insert(event)
    service.events_repo.refresh_run_counts(run.id)
    logger.info("seeded demo task %s, run %s, 3 events", task.code, run.id)
    return True
