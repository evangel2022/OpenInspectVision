#!/usr/bin/env python
"""Fetch the license-reviewed model weights for OpenInspect Vision.

Only models with a verified permissive license are fetched. This script is the
ONLY supported way to install weights; nothing is downloaded at runtime.

Bundled model: SSD MobileNetV1 COCO (TensorFlow Object Detection API export)
  * weights  : Apache-2.0  (onnxmodelzoo/ssd_mobilenet_v1_12 on Hugging Face)
  * code     : Apache-2.0  (TensorFlow Object Detection API, tensorflow/models)
  * training : COCO 2017 (annotations CC BY 4.0)
  * sha256   : b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058

YOLO / Ultralytics weights are AGPL-3.0 and are deliberately NOT fetched or
shipped (see MODEL_LICENSES.md).

Usage:
    python scripts/fetch_models.py            # download if missing
    python scripts/fetch_models.py --check    # verify only
    python scripts/fetch_models.py --force    # re-download
    python scripts/fetch_models.py --url <mirror-url>   # override the HF endpoint
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "backend" / "models"

MODEL_FILE = "ssd_mobilenet_v1.onnx"
MODEL_SHA256 = "b8fba5e404077d4048d27fcd1667e85e27e192eb9bf51e696c46a3acd7d21058"
MODEL_SIZE = 29_461_455

DEFAULT_URLS = [
    # Official Hugging Face endpoint (may be unreachable on some networks)
    "https://huggingface.co/onnxmodelzoo/ssd_mobilenet_v1_12/resolve/main/ssd_mobilenet_v1_12.onnx",
    # Public HF mirror (used on networks where huggingface.co is unavailable)
    "https://hf-mirror.com/onnxmodelzoo/ssd_mobilenet_v1_12/resolve/main/ssd_mobilenet_v1_12.onnx",
]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(path: Path) -> bool:
    if not path.is_file():
        print(f"[fetch_models] missing: {path}")
        return False
    size = path.stat().st_size
    if size != MODEL_SIZE:
        print(f"[fetch_models] size mismatch: {size} != {MODEL_SIZE}")
        return False
    digest = sha256_of(path)
    if digest.lower() != MODEL_SHA256:
        print(f"[fetch_models] sha256 mismatch: {digest}")
        return False
    print(f"[fetch_models] OK  {path}  sha256={digest}")
    return True


def download(urls: list[str], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for url in urls:
        tmp = target.with_suffix(".part")
        print(f"[fetch_models] downloading {url}")
        try:
            with urllib.request.urlopen(url, timeout=120) as resp, tmp.open("wb") as out:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = done * 100 // total
                        print(f"\r[fetch_models]   {pct:3d}%  {done / 1e6:.1f}/{total / 1e6:.1f} MB", end="")
            print()
            tmp.replace(target)
            if verify(target):
                return
            target.unlink(missing_ok=True)
            raise RuntimeError("downloaded file failed verification")
        except Exception as exc:  # noqa: BLE001 - try the next mirror
            last_error = exc
            print(f"\n[fetch_models] failed: {exc}")
            tmp.unlink(missing_ok=True)
    raise SystemExit(f"[fetch_models] could not download the model: {last_error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--url", action="append", default=None)
    args = parser.parse_args(argv)

    target = MODELS_DIR / MODEL_FILE
    if args.check:
        return 0 if verify(target) else 1
    if target.is_file() and not args.force:
        if verify(target):
            return 0
        print("[fetch_models] existing file is invalid, re-downloading")
    download(args.url or DEFAULT_URLS, target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
