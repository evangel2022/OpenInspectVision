"""Model catalog: the registered models of this installation.

A model entry is *metadata only*. Weights are stored under ``backend/models/``
and are never downloaded at runtime; ``scripts/fetch_models.py`` performs the
license-reviewed download. See ``MODEL_LICENSES.md`` for the audit record.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .loader import ModelArtifact, PreprocessSpec

# Verified license record for the bundled default detector.
SSD_MOBILENET_V1_SHA256 = "b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058"
SSD_MOBILENET_V1_SIZE = 29_461_455

SSD_MOBILENET_V1 = ModelArtifact(
    id="ssd-mobilenet-v1-coco",
    name="SSD MobileNet v1 (COCO)",
    file_name="ssd_mobilenet_v1.onnx",
    preprocessing=PreprocessSpec(
        layout="NHWC",
        scale=1 / 127.5,
        mean=(1.0, 1.0, 1.0),
        std=(1.0, 1.0, 1.0),
        resize="stretch",
    ),
    description=(
        "SSD MobileNetV1 object detector trained on COCO (post-processed export: detection_boxes / "
        "detection_scores / detection_classes / num_detections). Weights: Apache-2.0 "
        "(onnxmodelzoo/ssd_mobilenet_v1_12 on Hugging Face); original model from the TensorFlow "
        "Object Detection API (Apache-2.0)."
    ),
    license_name="Apache-2.0",
    license_url="https://www.apache.org/licenses/LICENSE-2.0",
    source_url="https://huggingface.co/onnxmodelzoo/ssd_mobilenet_v1_12",
    expected_sha256=SSD_MOBILENET_V1_SHA256,
    extra={"expected_size": SSD_MOBILENET_V1_SIZE, "classes": 90, "input_size": 300},
)

# Reserved implementation slot: a second, independent SSD/SSDLite export can be
# dropped in without code changes once its weights have passed the license review.
USER_SSD_SLOT = ModelArtifact(
    id="user-ssd-export",
    name="User-provided SSD/SSDLite ONNX export",
    file_name="user_ssd.onnx",
    preprocessing=PreprocessSpec(layout="NHWC", scale=1 / 127.5, mean=(-1.0, -1.0, -1.0)),
    description=(
        "Optional: place any SSD/SSDLite ONNX export from the TensorFlow Object Detection API in "
        "backend/models/user_ssd.onnx. Not distributed with the product; the operator is responsible "
        "for the license of imported weights."
    ),
    license_name="user-supplied",
    source_url="",
)


@dataclass(frozen=True)
class CatalogEntry:
    artifact: ModelArtifact
    present: bool


class ModelCatalog:
    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self._entries: list[ModelArtifact] = [SSD_MOBILENET_V1, USER_SSD_SLOT]

    def entries(self) -> list[CatalogEntry]:
        return [CatalogEntry(a, (self.models_dir / a.file_name).is_file()) for a in self._entries]

    def get(self, model_id: str) -> Optional[ModelArtifact]:
        for a in self._entries:
            if a.id == model_id:
                return a
        return None

    def default_artifact(self) -> Optional[ModelArtifact]:
        for a in self._entries:
            if (self.models_dir / a.file_name).is_file():
                return a
        return None
