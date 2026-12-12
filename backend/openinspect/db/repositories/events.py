"""Inspection event repository (filters, pagination, disposition, dedupe)."""

from __future__ import annotations

import json
from typing import Any, Optional

from ..database import Database
from ..models import InspectionEvent, event_from_row

_COLUMNS = (
    "id, code, task_id, run_id, event_type, severity, category, confidence, description, source_id, "
    "source_name, frame_id, timestamp, provenance, status, dedupe_key, acknowledged_at, acknowledged_by, "
    "resolved_at, resolved_by, resolution_note, operator, detections, created_at"
)


class EventRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ reads
    def get(self, event_id: str) -> Optional[InspectionEvent]:
        row = self.db.query_one(f"SELECT {_COLUMNS} FROM inspection_events WHERE id = ?", (event_id,))
        return event_from_row(row) if row else None

    def next_code(self) -> str:
        row = self.db.query_one(
            "SELECT MAX(CAST(SUBSTR(code, 5) AS INTEGER)) AS n FROM inspection_events WHERE code LIKE 'EVT-%'"
        )
        n = int(row["n"] or 0) if row else 0
        return f"EVT-{n + 1:05d}"

    def list(
        self,
        *,
        status: Optional[str] = None,
        severity: Optional[str] = None,
        category: Optional[str] = None,
        task_id: Optional[str] = None,
        run_id: Optional[str] = None,
        provenance: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        query: Optional[str] = None,
        limit: int = 25,
        offset: int = 0,
        sort: str = "desc",
    ) -> tuple[list[InspectionEvent], int]:
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("status", status),
            ("severity", severity),
            ("category", category),
            ("task_id", task_id),
            ("run_id", run_id),
            ("provenance", provenance),
        ):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        if since:
            clauses.append("timestamp >= ?")
            params.append(since)
        if until:
            clauses.append("timestamp <= ?")
            params.append(until)
        if query:
            clauses.append("(description LIKE ? OR code LIKE ? OR category LIKE ? OR source_name LIKE ?)")
            pattern = f"%{query}%"
            params.extend([pattern, pattern, pattern, pattern])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = int(self.db.scalar(f"SELECT COUNT(*) FROM inspection_events {where}", tuple(params)) or 0)
        order = "ASC" if sort.lower() == "asc" else "DESC"
        rows = self.db.query(
            f"SELECT {_COLUMNS} FROM inspection_events {where} ORDER BY timestamp {order}, code {order} LIMIT ? OFFSET ?",
            (*params, limit, offset),
        )
        return [event_from_row(r) for r in rows], total

    def find_duplicate(self, dedupe_key: str, run_id: str | None) -> Optional[InspectionEvent]:
        if run_id is None:
            row = self.db.query_one(
                f"SELECT {_COLUMNS} FROM inspection_events WHERE dedupe_key = ? AND run_id IS NULL LIMIT 1", (dedupe_key,)
            )
        else:
            row = self.db.query_one(
                f"SELECT {_COLUMNS} FROM inspection_events WHERE dedupe_key = ? AND run_id = ? LIMIT 1",
                (dedupe_key, run_id),
            )
        return event_from_row(row) if row else None

    def last_timestamp(self, dedupe_key: str, run_id: str | None) -> Optional[str]:
        if run_id is None:
            return self.db.scalar(
                "SELECT MAX(timestamp) FROM inspection_events WHERE dedupe_key = ? AND run_id IS NULL", (dedupe_key,)
            )
        return self.db.scalar(
            "SELECT MAX(timestamp) FROM inspection_events WHERE dedupe_key = ? AND run_id = ?", (dedupe_key, run_id)
        )

    def count_by_status(self) -> dict[str, int]:
        rows = self.db.query("SELECT status, COUNT(*) AS n FROM inspection_events GROUP BY status")
        return {r["status"]: int(r["n"]) for r in rows}

    def count_by_severity(self, run_id: str | None = None) -> dict[str, int]:
        if run_id:
            rows = self.db.query(
                "SELECT severity, COUNT(*) AS n FROM inspection_events WHERE run_id = ? GROUP BY severity", (run_id,)
            )
        else:
            rows = self.db.query("SELECT severity, COUNT(*) AS n FROM inspection_events GROUP BY severity")
        return {r["severity"]: int(r["n"]) for r in rows}

    def count_since(self, since_iso: str) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM inspection_events WHERE timestamp >= ?", (since_iso,)) or 0)

    def categories(self) -> list[str]:
        rows = self.db.query("SELECT DISTINCT category FROM inspection_events ORDER BY category")
        return [r["category"] for r in rows]

    # ----------------------------------------------------------------- writes
    def insert(self, event: InspectionEvent) -> InspectionEvent:
        """Insert; the code is allocated inside the write transaction when absent."""
        with self.db.transaction() as conn:
            code = event.code or self.db.next_sequence("inspection_events", "EVT")
            conn.execute(
                f"INSERT INTO inspection_events ({_COLUMNS}) VALUES ({','.join('?' for _ in range(24))})",
                (
                    event.id,
                    code,
                    event.task_id,
                    event.run_id,
                    event.event_type,
                    event.severity,
                    event.category,
                    event.confidence,
                    event.description,
                    event.source_id,
                    event.source_name,
                    event.frame_id,
                    event.timestamp,
                    event.provenance,
                    event.status,
                    event.dedupe_key,
                    event.acknowledged_at,
                    event.acknowledged_by,
                    event.resolved_at,
                    event.resolved_by,
                    event.resolution_note,
                    event.operator,
                    json.dumps(event.detections),
                    event.created_at,
                ),
            )
            event.code = code
        return event

    def update_disposition(self, event_id: str, fields: dict[str, Any]) -> bool:
        allowed = {
            "status",
            "acknowledged_at",
            "acknowledged_by",
            "resolved_at",
            "resolved_by",
            "resolution_note",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return False
        assignments = ", ".join(f"{k} = ?" for k in updates)
        with self.db.transaction() as conn:
            cur = conn.execute(
                f"UPDATE inspection_events SET {assignments} WHERE id = ?", (*updates.values(), event_id)
            )
            return cur.rowcount > 0

    def refresh_run_counts(self, run_id: str) -> None:
        """Recompute the event counters stored on the run row (denormalised for fast reports)."""
        row = self.db.query_one(
            "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END), 0) AS open_n "
            "FROM inspection_events WHERE run_id = ?",
            (run_id,),
        )
        severity = self.count_by_severity(run_id)
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE inspection_runs SET events_total = ?, events_open = ?, events_by_severity = ? WHERE id = ?",
                (
                    int(row["total"] or 0) if row else 0,
                    int(row["open_n"] or 0) if row else 0,
                    json.dumps(severity),
                    run_id,
                ),
            )

    def delete(self, event_id: str) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM inspection_events WHERE id = ?", (event_id,))
            return cur.rowcount > 0

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM inspection_events") or 0)
