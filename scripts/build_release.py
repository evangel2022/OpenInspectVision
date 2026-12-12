"""Build the 0.1.0 source release-candidate tree (OIV-005 §三/§九).

Copies only what belongs in a public source release into

    artifacts/release/OpenInspectVision-0.1.0-rc/

and refuses to include:
  * runtime state (databases, WAL/SHM, logs, uploads, backups),
  * build output and caches (dist, node_modules, .venv, __pycache__, tsbuildinfo),
  * model weights (fetched at install time; hash documented),
  * the removed COCO stills,
  * any file that the security scanner flags.

The copy is then re-scanned; a blocker aborts the build.

Usage: python scripts/build_release.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "artifacts" / "release" / "OpenInspectVision-0.1.0-rc"

INCLUDE = [
    ".gitignore",
    ".npmrc",
    "LICENSE",
    "README.md",
    "README.zh-CN.md",
    "THIRD_PARTY_LICENSES.md",
    "MODEL_LICENSES.md",
    "CONTRIBUTING.md",
    "ROADMAP.md",
    "backend/requirements.txt",
    "backend/requirements.lock.txt",
    "backend/pyproject.toml",
    "backend/openinspect",
    "backend/tests",
    "backend/models/README.md",
    "frontend/package.json",
    "frontend/pnpm-lock.yaml",
    "frontend/tsconfig.json",
    "frontend/tsconfig.app.json",
    "frontend/tsconfig.node.json",
    "frontend/vite.config.ts",
    "frontend/index.html",
    "frontend/public",
    "frontend/src",
    "e2e/package.json",
    "e2e/pnpm-lock.yaml",
    "e2e/playwright.config.ts",
    "e2e/*.spec.ts",
    "scripts",
    "docs",
    "assets/vision/samples_synthetic",
    # NOTE: assets/generated is derived media and never shipped.
    ".github",
]

EXCLUDE_PATTERNS = [
    "*.db", "*.db-wal", "*.db-shm", "*.log", "*.pyc", "*.pyo", "*.tsbuildinfo",
    "*.onnx", "*.part", "*.bak", "*.tmp", "*.mp4",
]
EXCLUDE_DIRS = {
    "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules", "dist", ".venv",
    "test-results", "playwright-report", ".vite", "data", "backups", "uploads",
    "logs", "samples",  # 'samples' holds the README explaining the COCO removal only
}


def ignore(dirpath: str, names: list[str]) -> set[str]:
    d = Path(dirpath).name
    skipped: set[str] = set()
    for name in names:
        p = Path(dirpath) / name
        if name in EXCLUDE_DIRS and p.is_dir():
            skipped.add(name)
            continue
        for pattern in EXCLUDE_PATTERNS:
            if p.match(pattern):
                skipped.add(name)
                break
    return skipped


def copy_item(src: Path, dest: Path) -> int:
    count = 0
    if not src.exists():
        print(f"  skip (missing): {src.relative_to(ROOT)}")
        return 0
    if src.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return 1
    dest.mkdir(parents=True, exist_ok=True)
    for entry in sorted(src.iterdir()):
        if entry.name in EXCLUDE_DIRS:
            continue
        if any(entry.match(pat) for pat in EXCLUDE_PATTERNS):
            continue
        count += copy_item(entry, dest / entry.name)
    return count


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)

    if out.exists():
        if not args.force:
            print(f"refusing to overwrite existing {out} (pass --force)")
            return 1
        shutil.rmtree(out)
    out.mkdir(parents=True)

    print(f"building release candidate at {out}")
    total = 0
    for rel in INCLUDE:
        if "*" in rel:
            for match in sorted(ROOT.glob(rel)):
                total += copy_item(match, out / match.relative_to(ROOT))
        else:
            total += copy_item(ROOT / rel, out / rel)
    print(f"copied {total} files")

    # Keep the sample-removal notice, drop the empty directory otherwise.
    keep = out / "backend" / "models" / "README.md"
    if keep.is_file():
        print("  included backend/models/README.md")

    # --- cleanup: drop caches and empty directories ------------------------
    removed_caches = 0
    for cache in list(out.rglob("__pycache__")):
        if cache.is_dir():
            shutil.rmtree(cache)
            removed_caches += 1
    for stale in list(out.rglob("*.mp4")):
        stale.unlink()
        removed_caches += 1
    for empty in sorted((d for d in out.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts)):
        try:
            if not any(empty.iterdir()):
                empty.rmdir()
                removed_caches += 1
        except OSError:
            pass
    if removed_caches:
        print(f"cleanup removed {removed_caches} cache/media/empty entries")

    # --- verification of the produced tree ---------------------------------
    problems: list[str] = []
    for path in out.rglob("*"):
        if path.is_dir():
            try:
                if not any(path.iterdir()):
                    problems.append(f"empty directory: {path.relative_to(out)}")
            except OSError:
                pass
            continue
        rel = path.relative_to(out)
        if any(path.match(pat) for pat in EXCLUDE_PATTERNS):
            problems.append(f"excluded pattern present: {rel}")
        if path.suffix == ".onnx":
            problems.append(f"model weights present: {rel}")
        if "__pycache__" in path.parts:
            problems.append(f"bytecode cache present: {rel}")
        if "coco" in str(rel).lower():
            problems.append(f"COCO reference in path: {rel}")

    scan = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "release_scan.py"), "--root", str(out), "--json"],
        capture_output=True, text=True,
    )
    try:
        scan_report = json.loads(scan.stdout)
    except json.JSONDecodeError:
        scan_report = {"error": scan.stderr[-400:]}
    if scan.returncode != 0:
        problems.extend(
            [f"scan: {f['file']}:{f['line']} {f['rule']}" for f in scan_report.get("secretFindings", [])]
            + [f"scan: forbidden {f}" for f in scan_report.get("forbiddenFiles", [])]
        )

    manifest = {
        "name": "OpenInspect Vision",
        "version": "0.1.0",
        "channel": "source release candidate",
        "builtAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "files": total,
        "excludes": EXCLUDE_PATTERNS,
        "excludedDirs": sorted(EXCLUDE_DIRS),
        "problems": problems,
        "scan": {
            "filesScanned": scan_report.get("filesScanned"),
            "blocking": scan_report.get("blocking"),
        },
    }
    (ROOT / "artifacts" / "phase5").mkdir(parents=True, exist_ok=True)
    (ROOT / "artifacts" / "phase5" / "release-manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: manifest[k] for k in ("files", "problems", "scan")}, indent=2))
    if problems:
        print("RELEASE TREE HAS PROBLEMS")
        return 1
    print("release tree is clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
