"""Model registry runtime: verification at startup + engine load/unload hooks.

Phase 4 (OIV-004 P0-3) design:
* On every startup the models declared in the catalog are re-verified: file
  presence, size, SHA-256 against the reviewed hash, ONNX decodability and
  license review. Results are persisted in ``model_records``.
* Only a model that passes **all** checks is reported as usable; the engine
  auto-load uses that gate, so a missing/corrupt/unlicensed weight file can
  never be presented as an available model.
* Loading state is recorded (``last_loaded_at``) but is never used to "restore"
  a model as loaded: a restart always starts from a verified, unloaded engine.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .db.database import Database
from .db.repositories.models import ModelRepository
from .db.services.model_registry import ModelRegistryService
from .vision.catalog import ModelCatalog

logger = logging.getLogger(__name__)


@dataclass
class ModelRegistryRuntime:
    service: ModelRegistryService
    verification: list[dict[str, Any]] = field(default_factory=list)

    def verify_all(self) -> list[dict[str, Any]]:
        self.verification = self.service.verify_all()
        problems = [v for v in self.verification if v["verification"]["status"] != "present"]
        for problem in problems:
            logger.warning(
                "model %s is not usable: %s (%s)",
                problem["record"].id,
                problem["verification"]["status"],
                problem["verification"].get("error", ""),
                extra={"component": "model_registry", "model_id": problem["record"].id},
            )
        return self.verification

    def usable_model_ids(self) -> list[str]:
        return sorted(
            v["record"].id for v in self.verification if v["verification"]["status"] == "present"
        )

    def is_usable(self, model_id: Optional[str]) -> bool:
        if model_id is None:
            return bool(self.usable_model_ids())
        return model_id in self.usable_model_ids()

    def status(self) -> dict[str, Any]:
        return {
            "models": [v["record"].to_dict() for v in self.verification],
            "usable": self.usable_model_ids(),
            "problems": [
                {
                    "id": v["record"].id,
                    "status": v["verification"]["status"],
                    "error": v["verification"].get("error"),
                    "license": v["record"].license,
                    "licenseOk": v["record"].license_ok,
                }
                for v in self.verification
                if v["verification"]["status"] != "present"
            ],
        }


def create_model_registry(db: Database, models_dir) -> ModelRegistryRuntime:  # noqa: ANN001
    # Always use an absolute path: the catalog appends file names to it.
    catalog = ModelCatalog(Path(models_dir).resolve())
    service = ModelRegistryService(db, catalog, ModelRepository(db))
    runtime = ModelRegistryRuntime(service=service)
    runtime.verify_all()
    return runtime
