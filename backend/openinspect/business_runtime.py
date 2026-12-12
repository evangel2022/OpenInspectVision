"""Business runtime: one persistence service + vision listener per application."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .business_listener import BusinessListener
from .db.database import Database
from .db.services import BusinessService, DetectionEventPolicy

logger = logging.getLogger(__name__)


@dataclass
class BusinessRuntime:
    db: Database
    service: BusinessService
    listener: BusinessListener
    recovered_tasks: list[str]
    recovered_runs: list[str]

    def close(self) -> None:
        self.db.close()


def create_business_runtime(
    *,
    database_path: Path,
    vision_runtime,  # noqa: ANN001 - VisionRuntime (kept loose to avoid a cycle)
    min_confidence: float = 0.60,
    min_interval_sec: float = 30.0,
    max_per_frame: int = 2,
    seed_demo: bool = False,
) -> BusinessRuntime:
    db = Database(database_path)
    db.initialise()
    health = db.health()
    logger.info("database ready at %s (schema v%s, WAL=%s)", database_path, health.get("schemaVersion"), health.get("journalMode"))

    service = BusinessService(
        db,
        event_policy=DetectionEventPolicy(
            min_confidence=min_confidence,
            min_interval_sec=min_interval_sec,
            max_per_frame=max_per_frame,
        ),
    )
    recovery = service.recover()
    if recovery.interrupted_tasks or recovery.interrupted_runs:
        logger.warning(
            "recovered after restart: %d task(s) interrupted %s, %d run(s) interrupted %s",
            len(recovery.interrupted_tasks),
            recovery.interrupted_tasks,
            len(recovery.interrupted_runs),
            recovery.interrupted_runs,
        )

    listener = BusinessListener(service)
    vision_runtime.attach_listener(listener)
    service.listener = listener  # the API layer uses this to begin runs
    # Keep a strong reference: the runtime otherwise garbage-collects the service.
    vision_runtime.business = service

    if seed_demo:
        from .db.seed import seed_if_empty  # noqa: PLC0415

        seeded = seed_if_empty(service)
        if seeded:
            logger.info("seeded demo inspection data (provenance=simulation)")

    return BusinessRuntime(
        db=db,
        service=service,
        listener=listener,
        recovered_tasks=recovery.interrupted_tasks,
        recovered_runs=recovery.interrupted_runs,
    )
