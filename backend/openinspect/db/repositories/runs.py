"""Inspection run repository (per-run aggregates)."""

from __future__ import annotations

import json
from typing import Any, Optional

from ..database import Database
from ..models import InspectionRun, run_from_row

_COLUMNS = (
    "id, task_id, session_id, source_id, source_name, model_id, backend, status, start_time, end_time, "
    "elapsed_seconds, processed_frames, dropped_frames, failed_frames, average_fps, p50_latency_ms, "
    "p95_latency_ms, p95_e2e_ms, model_load_ms, events_total, events_open, events_by_severity, "
    "result_summary, error_summary, provenance"
)


class RunRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, run_id: str) -> Optional[InspectionRun]:
        row = self.db.query_one(f"SELECT {_COLUMNS} FROM inspection_runs WHERE id = ?", (run_id,))
        return run_from_row(row) if row else None

    def list(
        self,
        *,
        task_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[InspectionRun], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if task_id:
            clauses.append("task_id = ?")
            params.append(task_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = int(self.db.scalar(f"SELECT COUNT(*) FROM inspection_runs {where}", tuple(params)) or 0)
        rows = self.db.query(
            f"SELECT {_COLUMNS} FROM inspection_runs {where} ORDER BY start_time DESC LIMIT ? OFFSET ?",
            (*params, limit, offset),
        )
        return [run_from_row(r) for r in rows], total

    def latest_for_task(self, task_id: str) -> Optional[InspectionRun]:
        row = self.db.query_one(
            f"SELECT {_COLUMNS} FROM inspection_runs WHERE task_id = ? ORDER BY start_time DESC LIMIT 1", (task_id,)
        )
        return run_from_row(row) if row else None

    def open_runs(self) -> list[InspectionRun]:
        rows = self.db.query(f"SELECT {_COLUMNS} FROM inspection_runs WHERE status IN ('running','paused')")
        return [run_from_row(r) for r in rows]

    def count_by_status(self) -> dict[str, int]:
        rows = self.db.query("SELECT status, COUNT(*) AS n FROM inspection_runs GROUP BY status")
        return {r["status"]: int(r["n"]) for r in rows}

    def aggregate_since(self, since_iso: str | None = None) -> dict[str, Any]:
        where, params = "", ()
        if since_iso:
            where, params = "WHERE start_time >= ?", (since_iso,)
        row = self.db.query_one(
            f"""
            SELECT COUNT(*) AS runs,
                   COALESCE(SUM(processed_frames), 0) AS frames,
                   COALESCE(SUM(dropped_frames), 0) AS dropped,
                   COALESCE(SUM(events_total), 0) AS events,
                   COALESCE(SUM(elapsed_seconds), 0) AS seconds,
                   AVG(average_fps) AS avg_fps
            FROM inspection_runs {where}
            """,
            params,
        )
        return {
            "runs": int(row["runs"] or 0) if row else 0,
            "frames": int(row["frames"] or 0) if row else 0,
            "dropped": int(row["dropped"] or 0) if row else 0,
            "events": int(row["events"] or 0) if row else 0,
            "seconds": round(float(row["seconds"] or 0), 1) if row else 0.0,
            "avgFps": round(float(row["avg_fps"]), 2) if row and row["avg_fps"] is not None else None,
        }

    def insert(self, run: InspectionRun) -> InspectionRun:
        with self.db.transaction() as conn:
            conn.execute(
                f"INSERT INTO inspection_runs ({_COLUMNS}) VALUES ({','.join('?' for _ in range(25))})",
                (
                    run.id,
                    run.task_id,
                    run.session_id,
                    run.source_id,
                    run.source_name,
                    run.model_id,
                    run.backend,
                    run.status,
                    run.start_time,
                    run.end_time,
                    run.elapsed_seconds,
                    run.processed_frames,
                    run.dropped_frames,
                    run.failed_frames,
                    run.average_fps,
                    run.p50_latency_ms,
                    run.p95_latency_ms,
                    run.p95_e2e_ms,
                    run.model_load_ms,
                    run.events_total,
                    run.events_open,
                    json.dumps(run.events_by_severity),
                    json.dumps(run.result_summary),
                    run.error_summary,
                    run.provenance,
                ),
            )
        return run

    def update_summary(self, run_id: str, summary: dict[str, Any]) -> bool:
        """Update the measured fields of a live run (progress) or its final summary."""
        allowed = {
            "status",
            "end_time",
            "elapsed_seconds",
            "processed_frames",
            "dropped_frames",
            "failed_frames",
            "average_fps",
            "p50_latency_ms",
            "p95_latency_ms",
            "p95_e2e_ms",
            "model_load_ms",
            "events_total",
            "events_open",
            "events_by_severity",
            "result_summary",
            "error_summary",
        }
        fields = {k: v for k, v in summary.items() if k in allowed}
        if "events_by_severity" in fields and not isinstance(fields["events_by_severity"], str):
            fields["events_by_severity"] = json.dumps(fields["events_by_severity"])
        if "result_summary" in fields and not isinstance(fields["result_summary"], str):
            fields["result_summary"] = json.dumps(fields["result_summary"])
        if not fields:
            return False
        assignments = ", ".join(f"{k} = ?" for k in fields)
        with self.db.transaction() as conn:
            cur = conn.execute(f"UPDATE inspection_runs SET {assignments} WHERE id = ?", (*fields.values(), run_id))
            return cur.rowcount > 0

    def mark_interrupted(self, run_id: str, *, end_time: str, reason: str) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE inspection_runs SET status = 'interrupted', end_time = ?, "
                "error_summary = COALESCE(error_summary, ?) WHERE id = ? AND status IN ('running','paused')",
                (end_time, reason, run_id),
            )
            return cur.rowcount > 0

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM inspection_runs") or 0)
