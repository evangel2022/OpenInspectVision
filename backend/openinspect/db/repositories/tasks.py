"""Inspection task repository."""

from __future__ import annotations

import json
from typing import Any, Optional

from ..database import Database
from ..models import InspectionTask, task_from_row

_TASK_COLUMNS = (
    "id, code, name, description, source_id, model_id, status, configuration, created_at, updated_at, "
    "started_at, completed_at, current_run_id, operator, provenance"
)


class TaskRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ reads
    def get(self, task_id: str) -> Optional[InspectionTask]:
        row = self.db.query_one(f"SELECT {_TASK_COLUMNS} FROM inspection_tasks WHERE id = ?", (task_id,))
        return task_from_row(row) if row else None

    def get_by_code(self, code: str) -> Optional[InspectionTask]:
        row = self.db.query_one(f"SELECT {_TASK_COLUMNS} FROM inspection_tasks WHERE code = ?", (code,))
        return task_from_row(row) if row else None

    def list(
        self,
        *,
        status: Optional[str] = None,
        source_id: Optional[str] = None,
        query: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[InspectionTask], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if source_id:
            clauses.append("source_id = ?")
            params.append(source_id)
        if query:
            clauses.append("(name LIKE ? OR code LIKE ? OR description LIKE ?)")
            pattern = f"%{query}%"
            params.extend([pattern, pattern, pattern])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = int(self.db.scalar(f"SELECT COUNT(*) FROM inspection_tasks {where}", tuple(params)) or 0)
        rows = self.db.query(
            f"SELECT {_TASK_COLUMNS} FROM inspection_tasks {where} "
            f"ORDER BY created_at DESC, code DESC LIMIT ? OFFSET ?",
            (*params, limit, offset),
        )
        return [task_from_row(r) for r in rows], total

    def active_task(self) -> Optional[InspectionTask]:
        """The task that currently owns the live engine (running or paused), if any."""
        row = self.db.query_one(
            f"SELECT {_TASK_COLUMNS} FROM inspection_tasks WHERE status IN ('running','paused') "
            "ORDER BY updated_at DESC LIMIT 1"
        )
        return task_from_row(row) if row else None

    def count_by_status(self) -> dict[str, int]:
        rows = self.db.query("SELECT status, COUNT(*) AS n FROM inspection_tasks GROUP BY status")
        return {r["status"]: int(r["n"]) for r in rows}

    def next_code(self) -> str:
        """Sequential human-readable code (INS-0001…); retried on uniqueness conflict by the service."""
        row = self.db.query_one(
            "SELECT MAX(CAST(SUBSTR(code, 5) AS INTEGER)) AS n FROM inspection_tasks WHERE code LIKE 'INS-%'"
        )
        n = int(row["n"] or 0) if row else 0
        return f"INS-{n + 1:04d}"

    # ----------------------------------------------------------------- writes
    def insert(self, task: InspectionTask) -> InspectionTask:
        with self.db.transaction() as conn:
            if not task.code:
                task.code = self.db.next_sequence("inspection_tasks", "INS")
            conn.execute(
                f"INSERT INTO inspection_tasks ({_TASK_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    task.id,
                    task.code,
                    task.name,
                    task.description,
                    task.source_id,
                    task.model_id,
                    task.status,
                    json.dumps(task.configuration),
                    task.created_at,
                    task.updated_at,
                    task.started_at,
                    task.completed_at,
                    task.current_run_id,
                    task.operator,
                    task.provenance,
                ),
            )
        return task

    _MUTABLE = {
        "name",
        "description",
        "source_id",
        "model_id",
        "status",
        "configuration",
        "started_at",
        "completed_at",
        "current_run_id",
    }

    def update(self, task_id: str, updates: dict[str, Any], *, updated_at: str) -> Optional[InspectionTask]:
        fields = {k: v for k, v in updates.items() if k in self._MUTABLE}
        fields["updated_at"] = updated_at
        if "configuration" in fields and not isinstance(fields["configuration"], str):
            fields["configuration"] = json.dumps(fields["configuration"])
        assignments = ", ".join(f"{k} = ?" for k in fields)
        with self.db.transaction() as conn:
            cur = conn.execute(
                f"UPDATE inspection_tasks SET {assignments} WHERE id = ?",
                (*fields.values(), task_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get(task_id)

    def compare_and_set_status(
        self, task_id: str, *, expected: tuple[str, ...], new_status: str, updated_at: str, extra: dict[str, Any] | None = None
    ) -> bool:
        """Atomic state transition: only succeeds if the current status is in ``expected``."""
        fields = {"status": new_status, "updated_at": updated_at}
        fields.update(extra or {})
        assignments = ", ".join(f"{k} = ?" for k in fields)
        placeholders = ",".join("?" for _ in expected)
        with self.db.transaction() as conn:
            cur = conn.execute(
                f"UPDATE inspection_tasks SET {assignments} WHERE id = ? AND status IN ({placeholders})",
                (*fields.values(), task_id, *expected),
            )
            return cur.rowcount > 0

    def bulk_status(self, *, from_statuses: tuple[str, ...], to_status: str, updated_at: str, completed_at: Optional[str] = None) -> int:
        """Used by restart recovery (running/paused -> interrupted)."""
        placeholders = ",".join("?" for _ in from_statuses)
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE inspection_tasks SET status = ?, updated_at = ?, completed_at = COALESCE(?, completed_at) "
                f"WHERE status IN ({placeholders})",
                (to_status, updated_at, completed_at, *from_statuses),
            )
            return cur.rowcount

    def delete(self, task_id: str) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM inspection_tasks WHERE id = ?", (task_id,))
            return cur.rowcount > 0

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM inspection_tasks") or 0)
