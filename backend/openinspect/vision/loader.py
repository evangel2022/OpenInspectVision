"""Model loading and metadata extraction (pluggable preprocessing contract).

``ModelLoader`` validates an ONNX artifact (magic bytes, size, sha256, IO
signature) before ONNX Runtime is asked to open it, so a corrupt or unexpected
file produces a structured error instead of a crash.

Preprocessing is *declarative*: every model description carries a spec
(``layout``, ``scale``, ``mean``/``std``, ``chw``, ``resize``) applied by the
generic ``Preprocessor`` in ``engine.py``. Adding a model never requires editing
detector code.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

MAX_MODEL_BYTES = 1024 * 1024 * 1024  # 1 GiB guard
# Protobuf ModelProto always starts with a field tag from {0x08, 0x0a, 0x12}.
ONNX_MAGIC_HINTS = (b"\x08", b"\x0a", b"\x12")


class ModelLoadError(RuntimeError):
    """Raised with an actionable message when a model cannot be loaded."""


@dataclass(frozen=True)
class TensorSpec:
    name: str
    shape: list[Any]
    dtype: str

    def to_dict(self) -> dict[str, Any]:
        shape: list[Any] = []
        for s in self.shape:
            if isinstance(s, int):
                shape.append(s)
            elif s is None:
                shape.append(None)
            else:
                shape.append(str(s))
        return {"name": self.name, "shape": shape, "dtype": self.dtype}


@dataclass(frozen=True)
class PreprocessSpec:
    """Declarative image -> tensor transformation."""

    layout: str = "NCHW"  # NCHW | NHWC
    scale: float = 1.0  # pixel multiplier (1/255 for float models)
    mean: tuple[float, float, float] = (0.0, 0.0, 0.0)  # applied after scale
    std: tuple[float, float, float] = (1.0, 1.0, 1.0)
    resize: str = "stretch"  # stretch | letterbox
    pad_value: int = 0
    dtype: str = "float32"  # model input dtype: float32 | uint8 | int8

    def to_dict(self) -> dict[str, Any]:
        return {
            "layout": self.layout,
            "scale": self.scale,
            "mean": list(self.mean),
            "std": list(self.std),
            "resize": self.resize,
            "dtype": self.dtype,
        }


@dataclass(frozen=True)
class ModelMetadata:
    id: str
    name: str
    path: str
    size_bytes: int
    sha256: str
    inputs: list[TensorSpec]
    outputs: list[TensorSpec]
    producer: str
    input_width: int
    input_height: int
    preprocessing: PreprocessSpec
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "sizeBytes": self.size_bytes,
            "sha256": self.sha256,
            "inputs": [i.to_dict() for i in self.inputs],
            "outputs": [o.to_dict() for o in self.outputs],
            "producer": self.producer,
            "inputWidth": self.input_width,
            "inputHeight": self.input_height,
            "layout": self.preprocessing.layout,
            "preprocessing": self.preprocessing.to_dict(),
            "description": self.description,
        }


@dataclass(frozen=True)
class ModelArtifact:
    """A model as registered by the catalog (file + declarative description)."""

    id: str
    name: str
    file_name: str
    preprocessing: PreprocessSpec
    description: str = ""
    license_name: str = ""
    license_url: str = ""
    source_url: str = ""
    expected_sha256: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def sha256_of(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def _static_int(value: Any) -> Optional[int]:
    return int(value) if isinstance(value, int) and value > 0 else None


class ModelLoader:
    """Validates and opens ONNX artifacts; produces :class:`ModelMetadata`."""

    def __init__(self) -> None:
        self._ort_version: Optional[str] = None

    def validate_file(self, path: Path) -> None:
        if not path.is_file():
            raise ModelLoadError(f"model file not found: {path}")
        size = path.stat().st_size
        if size == 0:
            raise ModelLoadError("model file is empty")
        if size > MAX_MODEL_BYTES:
            raise ModelLoadError(f"model file too large ({size} bytes > {MAX_MODEL_BYTES})")
        with path.open("rb") as fh:
            head = fh.read(1)
        if head not in ONNX_MAGIC_HINTS:
            raise ModelLoadError("file does not look like an ONNX model (magic byte check failed)")

    def inspect(self, artifact: ModelArtifact, models_dir: Path) -> ModelMetadata:
        """Read the graph signature and binding metadata.

        The signature is read from the ONNX graph itself (``onnx.load``-free:
        the protobuf is parsed through onnxruntime's C API only when needed).
        With ``skip_signature=True`` in ``artifact.extra`` the output list is
        inferred from the schema instead of instantiating a second session.
        """
        path = models_dir / artifact.file_name
        self.validate_file(path)
        size = path.stat().st_size
        digest = sha256_of(path)
        if artifact.expected_sha256 and digest.lower() != artifact.expected_sha256.lower():
            raise ModelLoadError(
                f"sha256 mismatch for {artifact.file_name}: expected {artifact.expected_sha256}, got {digest}"
            )

        try:
            import onnxruntime as ort  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            raise ModelLoadError("onnxruntime is not installed in this environment") from exc

        try:
            # Sessions are expensive to build (~1 min for the graph optimizer), so the
            # signature probe reuses one only when the catalog has not declared the
            # signature already.
            if artifact.extra.get("signature"):
                signature = artifact.extra["signature"]
                inputs = [TensorSpec(**i) for i in signature["inputs"]]
                outputs = [TensorSpec(**o) for o in signature["outputs"]]
                producer = signature.get("producer", "onnx")
            else:
                sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
                inputs = [TensorSpec(i.name, list(i.shape or []), i.type) for i in sess.get_inputs()]
                outputs = [TensorSpec(o.name, list(o.shape or []), o.type) for o in sess.get_outputs()]
                meta = getattr(sess, "get_modelmeta", lambda: None)()
                producer = (getattr(meta, "producer_name", "") or "unknown") if meta else "unknown"
                del sess
        except Exception as exc:  # noqa: BLE001 - ORT raises native exceptions
            raise ModelLoadError(f"ONNX Runtime could not read the model signature: {exc}") from exc
        if len(inputs) != 1:
            raise ModelLoadError(f"expected exactly one model input, found {len(inputs)}")
        shape = inputs[0].shape
        if len(shape) != 4:
            raise ModelLoadError(f"expected a 4-D image tensor input (N,C,H,W), got shape {shape}")

        if _static_int(shape[1]) in (1, 3):
            layout, height, width = "NCHW", _static_int(shape[2]), _static_int(shape[3])
        elif _static_int(shape[3]) in (1, 3):
            layout, height, width = "NHWC", _static_int(shape[1]), _static_int(shape[2])
        else:
            raise ModelLoadError(f"cannot determine channel layout from input shape {shape}")
        if not width or not height:
            # Dynamic input dimensions: use the declared size from the catalog.
            declared = artifact.extra.get("input_size")
            if not declared:
                raise ModelLoadError(f"model input shape must declare H/W (static or catalog 'input_size'), got {shape}")
            width = height = int(declared)

        declared_dtype = inputs[0].dtype.lower()
        spec = artifact.preprocessing
        model_dtype = "uint8" if "uint8" in declared_dtype else ("int8" if "int8" in declared_dtype else "float32")
        if spec.dtype != model_dtype:
            spec = PreprocessSpec(
                layout=layout,
                scale=spec.scale if model_dtype == "float32" else 1.0,
                mean=spec.mean if model_dtype == "float32" else (0.0, 0.0, 0.0),
                std=spec.std if model_dtype == "float32" else (1.0, 1.0, 1.0),
                resize=spec.resize,
                pad_value=spec.pad_value,
                dtype=model_dtype,
            )
        elif spec.layout != layout:
            spec = PreprocessSpec(
                layout=layout,
                scale=spec.scale,
                mean=spec.mean,
                std=spec.std,
                resize=spec.resize,
                pad_value=spec.pad_value,
                dtype=spec.dtype,
            )

        return ModelMetadata(
            id=artifact.id,
            name=artifact.name,
            path=str(path),
            size_bytes=size,
            sha256=digest,
            inputs=inputs,
            outputs=outputs,
            producer=producer,
            input_width=int(width),
            input_height=int(height),
            preprocessing=spec,
            description=artifact.description,
        )
