"""Model registry + evidence repositories."""

from __future__ import annotations

import json
from typing import Optional

from ..database import Database
from ..models import EventEvidence, ModelRecord, evidence_from_row, model_from_row


class ModelRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, model_id: str) -> Optional[ModelRecord]:
        row = self.db.query_one("SELECT * FROM model_records WHERE id = ?", (model_id,))
        return model_from_row(row) if row else None

    def list(self) -> list[ModelRecord]:
        return [model_from_row(r) for r in self.db.query("SELECT * FROM model_records ORDER BY created_at DESC")]

    def upsert(
        self,
        *,
        model_id: str,
        name: str,
        version: str,
        fmt: str,
        model_path: str,
        sha256: str,
        license_name: str,
        metadata: dict,
        created_at: str,
        source_url: str = "",
        status: str = "unverified",
        integrity_ok: bool = False,
        license_ok: bool = False,
        size_bytes: Optional[int] = None,
        verification: Optional[dict] = None,
        last_verified_at: Optional[str] = None,
        last_error: Optional[str] = None,
    ) -> ModelRecord:
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO model_records (
                    id, name, version, format, model_path, sha256, license, metadata, created_at,
                    source_url, status, integrity_ok, license_ok, size_bytes, verification,
                    last_verified_at, last_error
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    version = excluded.version,
                    format = excluded.format,
                    model_path = excluded.model_path,
                    sha256 = excluded.sha256,
                    license = excluded.license,
                    metadata = excluded.metadata,
                    source_url = excluded.source_url,
                    status = excluded.status,
                    integrity_ok = excluded.integrity_ok,
                    license_ok = excluded.license_ok,
                    size_bytes = excluded.size_bytes,
                    verification = excluded.verification,
                    last_verified_at = excluded.last_verified_at,
                    last_error = excluded.last_error
                """,
                (
                    model_id,
                    name,
                    version,
                    fmt,
                    model_path,
                    sha256,
                    license_name,
                    json.dumps(metadata),
                    created_at,
                    source_url,
                    status,
                    1 if integrity_ok else 0,
                    1 if license_ok else 0,
                    size_bytes,
                    json.dumps(verification or {}),
                    last_verified_at,
                    last_error,
                ),
            )
        record = self.get(model_id)
        assert record is not None
        return record

    def upsert_loaded(self, model_id: str, *, loaded_at: Optional[str]) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE model_records SET last_loaded_at = ? WHERE id = ?", (loaded_at, model_id)
            )
            return cur.rowcount > 0

    def set_error(self, model_id: str, message: str) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute("UPDATE model_records SET last_error = ? WHERE id = ?", (message, model_id))
            return cur.rowcount > 0


class EvidenceRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def list_for_event(self, event_id: str) -> list[EventEvidence]:
        rows = self.db.query(
            "SELECT * FROM event_evidence WHERE event_id = ? ORDER BY created_at", (event_id,)
        )
        return [evidence_from_row(r) for r in rows]

    def get(self, evidence_id: str) -> Optional[EventEvidence]:
        row = self.db.query_one("SELECT * FROM event_evidence WHERE id = ?", (evidence_id,))
        return evidence_from_row(row) if row else None

    def insert(self, item: EventEvidence) -> EventEvidence:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO event_evidence (id, event_id, kind, mime, path, width, height, size_bytes, caption, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    item.id,
                    item.event_id,
                    item.kind,
                    item.mime,
                    item.path,
                    item.width,
                    item.height,
                    item.size_bytes,
                    item.caption,
                    item.created_at,
                ),
            )
        return item

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM event_evidence") or 0)
