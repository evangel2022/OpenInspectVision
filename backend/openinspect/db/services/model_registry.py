"""Persisted model registry + integrity verification (Phase 4, OIV-004 P0-3).

Phase 2 kept the registry in code (`vision/catalog.py`) and only checked the
directory at listing time. This service unifies both:

* the catalog remains the *declaration* (id, name, expected hash, license),
* every verification result is **persisted** in ``model_records`` (status,
  integrity, license, size, timings, errors),
* a model is only reported as usable when its file exists **and** its SHA-256
  matches the reviewed hash **and** its license is known,
* on startup nothing is "restored as loaded": files are re-verified and the
  engine starts unloaded until it passes verification and is explicitly loaded.

States persisted in ``model_records.status``:

    present   file exists, hash matches, license known        (usable)
    missing   file absent                                     (not usable)
    mismatch  file present but SHA-256 differs                (not usable)
    invalid   file present but not a decodable ONNX model     (not usable)
    unlicensed license unknown / not reviewed                 (not usable)
    error     verification crashed                            (not usable)

``integrity_ok`` and ``license_ok`` are stored separately so the UI can explain
*why* a model is unavailable.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ...vision.catalog import ModelCatalog
from ...vision.loader import MAX_MODEL_BYTES, ModelArtifact, ModelLoadError, ModelLoader, sha256_of
from ..database import Database
from ..models import utcnow_iso
from ..repositories.models import ModelRepository

logger = logging.getLogger(__name__)

#: Licenses considered reviewed and safe to ship (see MODEL_LICENSES.md).
APPROVED_LICENSES = {
    "apache-2.0": "Apache-2.0",
    "mit": "MIT",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd-2-clause": "BSD-2-Clause",
}
UNREVIEWED_LICENSE = "user-supplied"


def _license_ok(license_name: str) -> tuple[bool, str]:
    if not license_name:
        return False, "no license recorded for this model"
    normalised = license_name.strip().lower()
    if normalised in APPROVED_LICENSES:
        return True, APPROVED_LICENSES[normalised]
    if normalised == UNREVIEWED_LICENSE:
        return False, "user-supplied weights: license not reviewed by this project"
    return False, f"license '{license_name}' has not been reviewed for redistribution"


class ModelRegistryService:
    """Declares, verifies and records models in SQLite."""

    def __init__(self, db: Database, catalog: ModelCatalog, repo: ModelRepository) -> None:
        self.db = db
        self.catalog = catalog
        self.repo = repo
        self.loader = ModelLoader()

    # ------------------------------------------------------------- verification
    def verify(self, artifact: ModelArtifact) -> dict[str, Any]:
        """Check one model artifact and persist the result. Never raises."""
        path = self.catalog.models_dir / artifact.file_name
        license_ok, license_detail = _license_ok(artifact.license_name)
        verification: dict[str, Any] = {
            "path": str(path),
            "exists": path.is_file(),
            "expectedSha256": artifact.expected_sha256 or None,
            "actualSha256": None,
            "sizeBytes": None,
            "expectedSize": artifact.extra.get("expected_size"),
            "license": artifact.license_name,
            "licenseDetail": license_detail,
        }
        status = "present"
        error: Optional[str] = None
        integrity_ok = False
        sha = ""

        if not path.is_file():
            status = "missing"
            error = f"model file not found: {path}"
        else:
            try:
                stat = path.stat()
                verification["sizeBytes"] = stat.st_size
                if stat.st_size == 0:
                    raise ModelLoadError("model file is empty")
                if stat.st_size > MAX_MODEL_BYTES:
                    raise ModelLoadError(f"model file too large ({stat.st_size} bytes)")
                sha = sha256_of(path)
                verification["actualSha256"] = sha
                if artifact.expected_sha256:
                    if sha.lower() != artifact.expected_sha256.lower():
                        status = "mismatch"
                        error = (
                            f"sha256 mismatch for {artifact.file_name}: "
                            f"expected {artifact.expected_sha256}, got {sha}"
                        )
                    else:
                        integrity_ok = True
                else:
                    # No reviewed hash on record: integrity cannot be proven.
                    integrity_ok = False
                    verification["warning"] = "no expected SHA-256 recorded; integrity unverified"
                if status == "present":
                    # Confirm the file really is a loadable ONNX graph.
                    try:
                        meta = self.loader.inspect(artifact, self.catalog.models_dir)
                        verification["inputWidth"] = meta.input_width
                        verification["inputHeight"] = meta.input_height
                        verification["producer"] = meta.producer
                    except ModelLoadError as exc:
                        status = "invalid"
                        integrity_ok = False
                        error = str(exc)
            except (OSError, ModelLoadError) as exc:
                status = "invalid"
                error = str(exc)

        if status == "present" and not license_ok:
            status = "unlicensed"

        verification["status"] = status
        if error:
            verification["error"] = error

        now = utcnow_iso()
        record = self.repo.upsert(
            model_id=artifact.id,
            name=artifact.name,
            version=str(artifact.extra.get("version", "1.0")),
            fmt="onnx",
            model_path=str(path),
            sha256=sha or (artifact.expected_sha256 or ""),
            license_name=artifact.license_name or "unknown",
            source_url=artifact.source_url or "",
            metadata={
                "description": artifact.description,
                "licenseUrl": artifact.license_url,
                "fileName": artifact.file_name,
                "classes": artifact.extra.get("classes"),
                "expectedSize": artifact.extra.get("expected_size"),
                "task": "object-detection",
            },
            status=status,
            integrity_ok=integrity_ok,
            license_ok=license_ok,
            size_bytes=verification.get("sizeBytes"),
            verification=verification,
            last_verified_at=now,
            last_error=error,
            created_at=now,
        )
        logger.info(
            "model %s verified: status=%s integrity=%s license=%s",
            artifact.id,
            status,
            integrity_ok,
            license_ok,
            extra={"component": "model_registry", "error_code": None if status == "present" else status},
        )
        return {"record": record, "verification": verification}

    def verify_all(self) -> list[dict[str, Any]]:
        results = []
        for entry in self.catalog.entries():
            results.append(self.verify(entry.artifact))
        return results

    # ------------------------------------------------------------------- status
    def usable(self, model_id: str) -> bool:
        record = self.repo.get(model_id)
        return bool(record and record.status == "present" and record.integrity_ok and record.license_ok)

    def summary(self) -> dict[str, Any]:
        records = self.repo.list()
        return {
            "models": [r.to_dict() for r in records],
            "usable": [r.id for r in records if r.status == "present" and r.integrity_ok and r.license_ok],
            "problems": [
                {"id": r.id, "status": r.status, "error": r.last_error}
                for r in records
                if r.status != "present"
            ],
            "schemaVersion": int(self.db.scalar("PRAGMA user_version") or 0),
        }

    # --------------------------------------------------------------- lifecycle
    def mark_loaded(self, model_id: str) -> None:
        now = utcnow_iso()
        self.repo.upsert_loaded(model_id, loaded_at=now)
        logger.info("model %s loaded", model_id, extra={"component": "model_registry", "model_id": model_id})

    def mark_unloaded(self, model_id: str) -> None:
        self.repo.upsert_loaded(model_id, loaded_at=None)

    def mark_error(self, model_id: str, message: str) -> None:
        self.repo.set_error(model_id, message)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
