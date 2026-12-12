"""Vision sources: imported images and videos (validated, stored locally).

Only local files are accepted (no camera / RTSP / cloud). Every import is
validated for extension, size, decodability and dimensions before it becomes a
usable source. Failures return a structured :class:`SourceError` with an
actionable message instead of a stack trace.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .types import SourceDescriptor
from .media_metadata import resolve_media_metadata

log = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm"}
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_VIDEO_BYTES = 2 * 1024 * 1024 * 1024
MAX_DIMENSION = 8192


class SourceError(RuntimeError):
    """Raised for invalid inputs; ``code`` is stable for the UI."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ImportedSource:
    descriptor: SourceDescriptor
    path: Path


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class SourceStore:
    """Owns the on-disk sources and their descriptors (in-memory index)."""

    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir / "uploads"
        self.root.mkdir(parents=True, exist_ok=True)
        self._sources: dict[str, ImportedSource] = {}

    # ------------------------------------------------------------------ import
    def import_file(self, filename: str, payload: bytes) -> SourceDescriptor:
        name = Path(filename or "").name
        if not name:
            raise SourceError("no_filename", "upload has no file name")
        ext = Path(name).suffix.lower()
        if ext in IMAGE_EXTS:
            return self._import_image(name, ext, payload)
        if ext in VIDEO_EXTS:
            return self._import_video(name, ext, payload)
        raise SourceError(
            "unsupported_format",
            f"unsupported file type '{ext or 'unknown'}'. Supported images: {sorted(IMAGE_EXTS)}; videos: {sorted(VIDEO_EXTS)}",
        )

    def _write(self, name: str, payload: bytes) -> Path:
        sid = f"src-{uuid.uuid4().hex[:10]}"
        target_dir = self.root / sid
        target_dir.mkdir(parents=True, exist_ok=True)
        safe = f"input{Path(name).suffix.lower()}"
        path = target_dir / safe
        path.write_bytes(payload)
        return path

    def _import_image(self, name: str, ext: str, payload: bytes) -> SourceDescriptor:
        if not payload:
            raise SourceError("empty_file", "the uploaded image is empty")
        if len(payload) > MAX_IMAGE_BYTES:
            raise SourceError("too_large", f"image exceeds the {MAX_IMAGE_BYTES // (1024 * 1024)} MB limit")
        img = cv2.imdecode(_to_numpy(payload), cv2.IMREAD_COLOR)
        if img is None:
            raise SourceError("decode_failed", "the file could not be decoded as an image (corrupt or unsupported)")
        h, w = img.shape[:2]
        if w > MAX_DIMENSION or h > MAX_DIMENSION:
            raise SourceError("dimensions", f"image {w}x{h} exceeds the {MAX_DIMENSION}px dimension limit")
        path = self._write(name, payload)
        sid = path.parent.name
        desc = SourceDescriptor(
            id=sid,
            name=name,
            kind="image",
            width=int(w),
            height=int(h),
            fps=0.0,
            duration_sec=0.0,
            frame_count=1,
            file_name=name,
            size_bytes=len(payload),
            imported_at=_now(),
            # a still image has exactly one frame and no time base
            container_frame_count=None,
            decoded_frame_count=1,
            fps_source="unavailable",
            frame_count_source="decoded",
            duration_source="unavailable",
            metadata_confidence="verified",
            metadata_warnings=[],
        )
        self._sources[sid] = ImportedSource(desc, path)
        log.info("imported image %s (%dx%d, %d bytes)", name, w, h, len(payload))
        return desc

    def _import_video(self, name: str, ext: str, payload: bytes) -> SourceDescriptor:
        if not payload:
            raise SourceError("empty_file", "the uploaded video is empty")
        if len(payload) > MAX_VIDEO_BYTES:
            raise SourceError("too_large", f"video exceeds the {MAX_VIDEO_BYTES // (1024 * 1024)} MB limit")
        path = self._write(name, payload)
        cap = cv2.VideoCapture(str(path))
        try:
            if not cap.isOpened():
                raise SourceError("decode_failed", "OpenCV could not open the video container (corrupt or unsupported codec)")
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            ok, frame = cap.read()
            if not ok or frame is None:
                raise SourceError("decode_failed", "the video contains no decodable frames")
            h, w = frame.shape[:2]
            if w > MAX_DIMENSION or h > MAX_DIMENSION:
                raise SourceError("dimensions", f"video {w}x{h} exceeds the {MAX_DIMENSION}px dimension limit")
            # Container FPS / frame count are frequently wrong (e.g. a WebM muxer
            # exposing a millisecond time base as 1000 fps / 15125 frames). Resolve
            # them against presentation timestamps and keep the provenance.
            meta = resolve_media_metadata(cap)
            if meta.warnings:
                log.warning(
                    "video %s metadata issues: %s (confidence=%s)",
                    name,
                    "; ".join(meta.warnings),
                    meta.metadata_confidence,
                    extra={"component": "sources", "error_code": "metadata_suspicious"},
                )
        finally:
            cap.release()
        sid = path.parent.name
        desc = SourceDescriptor(
            id=sid,
            name=name,
            kind="video",
            width=int(w),
            height=int(h),
            file_name=name,
            size_bytes=len(payload),
            imported_at=_now(),
            **meta.as_kwargs(),
        )
        self._sources[sid] = ImportedSource(desc, path)
        log.info(
            "imported video %s (%dx%d, fps=%s/%s, frames=%s/%s, duration=%ss/%s, confidence=%s)",
            name,
            w,
            h,
            desc.fps,
            desc.fps_source,
            desc.frame_count,
            desc.frame_count_source,
            desc.duration_sec,
            desc.duration_source,
            desc.metadata_confidence,
            extra={"component": "sources"},
        )
        return desc

    # ------------------------------------------------------------------ access
    def list(self) -> list[SourceDescriptor]:
        return sorted((s.descriptor for s in self._sources.values()), key=lambda d: d.imported_at, reverse=True)

    def get(self, source_id: str) -> Optional[ImportedSource]:
        return self._sources.get(source_id)

    # ------------------------------------------------------------ pre-flight
    def preflight(self, source_id: str) -> dict[str, Any]:
        """Verify a source is usable *before* a task enters a long-running state.

        Checks (OIV-004 P0-2), all raising a structured :class:`SourceError`:

        * the source exists in the store                       -> ``source_unknown``
        * the backing file still exists                        -> ``source_missing``
        * the file is a regular file with non-zero size        -> ``source_unreadable``
        * the process can actually read it (permissions/locks) -> ``source_unreadable``
        * the extension is still supported                     -> ``unsupported_format``
        * OpenCV can decode the first frame                    -> ``decode_failed``

        The check does not mutate the source and is cheap for images (header +
        first frame probe). Files can still disappear afterwards; the pipeline
        handles that case at runtime with a ``capture_error``.
        """
        item = self._sources.get(source_id)
        if item is None:
            raise SourceError("source_unknown", f"source '{source_id}' is not imported on this service")
        path = item.path
        descriptor = item.descriptor
        suffix = path.suffix.lower()
        if suffix not in IMAGE_EXTS | VIDEO_EXTS:
            raise SourceError(
                "unsupported_format",
                f"source '{descriptor.file_name}' has unsupported type '{suffix or 'none'}'",
            )
        if not path.exists():
            raise SourceError(
                "source_missing",
                f"the file for '{descriptor.file_name}' no longer exists on disk; re-import it",
            )
        try:
            stat = path.stat()
        except OSError as exc:
            raise SourceError("source_unreadable", f"cannot read '{descriptor.file_name}': {exc.strerror or exc}") from exc
        if not path.is_file():
            raise SourceError("source_unreadable", f"'{descriptor.file_name}' is not a regular file")
        if stat.st_size == 0:
            raise SourceError("source_unreadable", f"'{descriptor.file_name}' is empty")
        try:
            with path.open("rb") as fh:
                head = fh.read(1)
        except OSError as exc:
            raise SourceError(
                "source_unreadable",
                f"'{descriptor.file_name}' cannot be opened ({exc.strerror or exc}); check file permissions",
            ) from exc
        if not head:
            raise SourceError("source_unreadable", f"'{descriptor.file_name}' is empty")
        if descriptor.kind == "image":
            frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if frame is None:
                raise SourceError("decode_failed", f"'{descriptor.file_name}' could not be decoded as an image")
            height, width = frame.shape[:2]
        else:
            cap = cv2.VideoCapture(str(path))
            try:
                if not cap.isOpened():
                    raise SourceError("decode_failed", f"'{descriptor.file_name}' could not be opened as a video")
                ok, frame = cap.read()
                if not ok or frame is None:
                    raise SourceError(
                        "decode_failed",
                        f"'{descriptor.file_name}' has no decodable frames",
                    )
                height, width = frame.shape[:2]
            finally:
                cap.release()
        return {
            "sourceId": descriptor.id,
            "fileName": descriptor.file_name,
            "kind": descriptor.kind,
            "width": int(width),
            "height": int(height),
            "sizeBytes": stat.st_size,
        }

    def remove(self, source_id: str) -> bool:
        item = self._sources.pop(source_id, None)
        if item is None:
            return False
        try:
            item.path.unlink(missing_ok=True)
            item.path.parent.rmdir()
        except OSError as exc:
            log.warning("could not remove source files: %s", exc)
        return True

    def open_capture(self, source_id: str) -> tuple[cv2.VideoCapture, ImportedSource]:
        item = self._sources.get(source_id)
        if item is None:
            raise SourceError("not_found", f"source '{source_id}' does not exist")
        cap = cv2.VideoCapture(str(item.path))
        if not cap.isOpened():
            raise SourceError("decode_failed", f"could not open '{item.descriptor.file_name}'")
        return cap, item

    def read_image(self, source_id: str) -> np.ndarray:
        item = self._sources.get(source_id)
        if item is None:
            raise SourceError("not_found", f"source '{source_id}' does not exist")
        if item.descriptor.kind != "image":
            raise SourceError("wrong_kind", "read_image() was called for a non-image source")
        data = cv2.imread(str(item.path), cv2.IMREAD_COLOR)
        if data is None:
            raise SourceError("decode_failed", "could not decode the image")
        return data


def validate_extension(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in IMAGE_EXTS | VIDEO_EXTS:
        raise SourceError("unsupported_format", f"unsupported file type '{ext or 'unknown'}'")
    return ext


def _to_numpy(payload: bytes) -> np.ndarray:
    return np.frombuffer(payload, dtype=np.uint8)



