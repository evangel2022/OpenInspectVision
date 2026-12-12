"""Event business rules: creation, disposition, disposition audit.

Disposition state machine (per event):
    open           → acknowledged | resolved | false_positive
    acknowledged   → resolved | false_positive | open (reopen)
    resolved       → open (reopen)
    false_positive → open (reopen)
Every transition records who did it and when; resolve/false-positive require a
resolution note so the persisted record is auditable.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

from ..database import Database
from ..models import EVENT_STATUSES, InspectionEvent, utcnow_iso
from ..repositories.events import EventRepository
from .errors import ConflictError, NotFoundError, ValidationError

logger = logging.getLogger(__name__)

DISPOSITIONS: dict[str, dict[str, Any]] = {
    "acknowledge": {"status": "acknowledged", "allowed_from": ("open",)},
    "resolve": {"status": "resolved", "allowed_from": ("open", "acknowledged")},
    "false_positive": {"status": "false_positive", "allowed_from": ("open", "acknowledged")},
    "reopen": {"status": "open", "allowed_from": ("acknowledged", "resolved", "false_positive")},
}


class EventService:
    def __init__(self, db: Database, events: EventRepository, policy: DetectionEventPolicy | None = None) -> None:
        self.db = db
        self.events = events
        self.policy = policy or DetectionEventPolicy()

    # ----------------------------------------------------------------- reads
    def get(self, event_id: str) -> InspectionEvent:
        event = self.events.get(event_id)
        if event is None:
            raise NotFoundError(f"inspection event '{event_id}' does not exist", code="event_not_found")
        return event

    def list(self, **filters: Any) -> tuple[list[InspectionEvent], int]:
        return self.events.list(**filters)

    # ---------------------------------------------------------------- create
    def record_detection(
        self,
        *,
        event_type: str,
        severity: str,
        category: str,
        description: str,
        confidence: Optional[float],
        source_id: Optional[str],
        source_name: Optional[str],
        frame_id: Optional[int],
        task_id: Optional[str] = None,
        run_id: Optional[str] = None,
        provenance: str = "model_inference",
        dedupe_key: Optional[str] = None,
        detections: Optional[list[dict[str, Any]]] = None,
    ) -> Optional[InspectionEvent]:
        """Persist an engine-derived event; returns ``None`` when it duplicates an existing one."""
        if confidence is not None and not (0.0 <= confidence <= 1.0):
            raise ValidationError("confidence must be between 0 and 1", code="invalid_confidence")
        if dedupe_key and self.events.find_duplicate(dedupe_key, run_id) is not None:
            logger.debug("duplicate detection suppressed: %s", dedupe_key)
            return None
        now = utcnow_iso()
        event = InspectionEvent(
            id=f"evt-{uuid.uuid4().hex[:12]}",
            code="",  # allocated atomically inside the insert transaction
            task_id=task_id,
            run_id=run_id,
            event_type=event_type,
            severity=severity,
            category=category,
            confidence=confidence,
            description=description,
            source_id=source_id,
            source_name=source_name,
            frame_id=frame_id,
            timestamp=now,
            provenance=provenance,
            status="open",
            dedupe_key=dedupe_key,
            detections=detections or [],
            created_at=now,
        )
        try:
            stored = self.events.insert(event)
        except Exception as exc:  # noqa: BLE001 - unique code race or dedupe index
            if "UNIQUE" in str(exc).upper():
                logger.info("event insert collided (dedupe/code), dropping: %s", exc)
                return None
            raise
        if run_id:
            self.events.refresh_run_counts(run_id)
        return stored

    def create_manual(
        self,
        *,
        event_type: str = "manual_finding",
        severity: str,
        category: str = "manual",
        description: str,
        task_id: Optional[str] = None,
        source_id: Optional[str] = None,
        source_name: Optional[str] = None,
        operator: str = "local",
        confidence: Optional[float] = None,
    ) -> InspectionEvent:
        description = (description or "").strip()
        if not description:
            raise ValidationError("finding description is required", code="invalid_description")
        if severity not in ("critical", "major", "minor", "info"):
            raise ValidationError(f"invalid severity '{severity}'", code="invalid_severity")
        now = utcnow_iso()
        event = InspectionEvent(
            id=f"evt-{uuid.uuid4().hex[:12]}",
            code="",  # allocated atomically inside the insert transaction
            task_id=task_id,
            run_id=None,
            event_type=event_type or "manual_finding",
            severity=severity,
            category=category or "manual",
            confidence=confidence,
            description=description[:2000],
            source_id=source_id,
            source_name=source_name,
            frame_id=None,
            timestamp=now,
            provenance="manual",
            status="open",
            operator=operator,
            detections=[],
            created_at=now,
        )
        try:
            return self.events.insert(event)
        except Exception as exc:  # noqa: BLE001
            if "UNIQUE" in str(exc).upper():
                # A concurrent writer minted the same code before this insert;
                # retry a bounded number of times (the insert transaction is atomic).
                last = exc
                for _ in range(5):
                    event.id = f"evt-{uuid.uuid4().hex[:12]}"
                    event.code = ""
                    try:
                        return self.events.insert(event)
                    except Exception as retry_exc:  # noqa: BLE001
                        last = retry_exc
                        if "UNIQUE" not in str(retry_exc).upper():
                            raise
                raise ConflictError("event code collision, retry", code="code_conflict") from last
            raise

    def mark_emitted(self, run_id: str, dedupe_key: str) -> None:
        """Record that an event for this key was persisted (used by the listener)."""
        self.policy.mark_emitted(run_id, dedupe_key)

    # ------------------------------------------------------------- disposition
    def dispose(
        self,
        event_id: str,
        action: str,
        *,
        operator: str = "local",
        note: Optional[str] = None,
    ) -> InspectionEvent:
        if action not in DISPOSITIONS:
            raise ValidationError(f"unknown disposition '{action}'", code="invalid_disposition")
        rule = DISPOSITIONS[action]
        event = self.get(event_id)
        if event.status not in rule["allowed_from"]:
            raise ConflictError(
                f"cannot {action.replace('_', ' ')} event {event.code}: current status is '{event.status}'",
                code="invalid_transition",
            )
        note = (note or "").strip()
        if action in ("resolve", "false_positive") and not note:
            raise ValidationError(f"a resolution note is required to {action.replace('_', ' ')}", code="note_required")
        now = utcnow_iso()
        fields: dict[str, Any] = {"status": rule["status"]}
        if action == "acknowledge":
            fields.update({"acknowledged_at": now, "acknowledged_by": operator})
        elif action in ("resolve", "false_positive"):
            fields.update(
                {
                    "acknowledged_at": event.acknowledged_at or now,
                    "acknowledged_by": event.acknowledged_by or operator,
                    "resolved_at": now,
                    "resolved_by": operator,
                    "resolution_note": note[:1000],
                }
            )
        else:  # reopen
            fields.update({"resolved_at": None, "resolved_by": None, "resolution_note": None, "status": "open"})
        if not self.events.update_disposition(event_id, fields):
            raise NotFoundError(f"inspection event '{event_id}' does not exist", code="event_not_found")
        if event.run_id:
            self.events.refresh_run_counts(event.run_id)
        logger.info("event %s %s by %s", event.code, action, operator)
        return self.get(event_id)

    @staticmethod
    def validate_status_filter(status: Optional[str]) -> None:
        if status and status not in EVENT_STATUSES:
            raise ValidationError(f"invalid status filter '{status}'", code="invalid_filter")
