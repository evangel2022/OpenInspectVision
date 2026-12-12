"""Release-candidate security scan (OIV-005 §二.3).

Checks the release payload for:
  * real credentials (ARN/API keys, private keys, JWTs, high-entropy strings),
  * machine-specific absolute paths and user names,
  * runtime state (databases, WAL/SHM files, logs, uploads, backups),
  * caches and build artefacts that must not ship.

Exit code 1 when a blocker is found.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Directories never part of the published source tree.
EXCLUDED_DIRS = {
    "node_modules", ".venv", "venv", "dist", "__pycache__", ".pytest_cache", ".ruff_cache",
    "artifacts", ".git", "test-results", "playwright-report", ".vite", "clean-env",
}

# File patterns that must not appear in the release payload.
FORBIDDEN_FILES = re.compile(
    r"(^\.env$|^\.env\.|\.pem$|\.key$|\.p12$|\.pfx$|id_rsa|id_ed25519|"
    r"\.db$|\.db-wal$|\.db-shm$|\.sqlite3?$|\.bak$|\.log$|\.pyc$|\.part$|\.onnx$|"
    r"credentials|secrets\.ya?ml)",
    re.IGNORECASE,
)

# High-confidence credential patterns (deliberately narrow to avoid noise).
SECRET_PATTERNS = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{24,}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("password_assignment", re.compile(r"""(?i)\b(password|passwd|pwd)\s*[:=]\s*["'][^"'\s]{6,}["']""")),
    ("generic_api_key", re.compile(r"""(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*["'][A-Za-z0-9/+_-]{16,}["']""")),
]

# Machine-specific path / identity leakage.
USERNAME = "evangel"
PATH_PATTERNS = [
    ("windows_user_path", re.compile(r"[A-Za-z]:\\\\?Users\\\\?[A-Za-z0-9._-]+")),
    ("windows_user_path_posix", re.compile(r"[A-Za-z]:/Users/[A-Za-z0-9._-]+")),
    ("username_mention", re.compile(rf"\b{USERNAME}\b")),
    ("home_dir", re.compile(r"%USERPROFILE%|/home/[a-z0-9_-]{3,}/")),
]

SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".mp4", ".woff2", ".woff", ".ttf"}
TEXT_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".md", ".txt", ".yaml", ".yml",
            ".toml", ".ini", ".cfg", ".css", ".html", ".ps1", ".cmd", ".sh", ".gitignore", ""}


#: Files that legitimately contain the scan patterns themselves.
SELF_EXEMPT = {"release_scan.py"}


def iter_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        parts = set(path.relative_to(root).parts)
        if parts & EXCLUDED_DIRS:
            continue
        if path.name in ("pnpm-lock.yaml", "requirements.lock.txt"):
            continue  # dependency traffic, not authored content
        if path.name in SELF_EXEMPT:
            continue  # the scanner holds the patterns it searches for
        out.append(path)
    return out


def entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    total = len(text)
    return -sum((n / total) * math.log2(n / total) for n in counts.values())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--include-docs", action="store_true", default=True)
    args = ap.parse_args()
    root = Path(args.root).resolve()

    findings: list[dict[str, str]] = []
    forbidden: list[str] = []
    entropy_hits: list[dict[str, str]] = []
    files = iter_files(root)

    for path in files:
        rel = str(path.relative_to(root))
        if FORBIDDEN_FILES.search(path.name):
            forbidden.append(rel)
            continue
        if path.suffix.lower() in SKIP_SUFFIXES or path.suffix.lower() not in TEXT_EXT:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for name, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                line = text[: match.start()].count("\n") + 1
                findings.append({"file": rel, "line": str(line), "rule": name,
                                 "match": match.group(0)[:60]})
        for name, pattern in PATH_PATTERNS:
            for match in pattern.finditer(text):
                line = text[: match.start()].count("\n") + 1
                findings.append({"file": rel, "line": str(line), "rule": name,
                                 "match": match.group(0)[:60]})
        # High-entropy token detection in code/config only.
        if path.suffix.lower() in {".py", ".ts", ".tsx", ".json", ".yaml", ".yml", ".env"}:
            for token in re.findall(r"[A-Za-z0-9+/=_-]{40,}", text):
                if entropy(token) > 4.2 and not token.startswith("sha256"):
                    line = text[: text.find(token)].count("\n") + 1
                    entropy_hits.append({"file": rel, "line": str(line), "rule": "high_entropy",
                                         "match": token[:40] + "…"})

    report = {
        "root": str(root),
        "filesScanned": len(files),
        "secretFindings": findings,
        "forbiddenFiles": forbidden,
        "highEntropyCandidates": entropy_hits,
        "blocking": bool(findings or forbidden),
    }
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print(f"scanned {len(files)} files under {root}")
        print(f"secret/path findings: {len(findings)}")
        for f in findings[:40]:
            print(f"  [{f['rule']}] {f['file']}:{f['line']}  {f['match']}")
        print(f"forbidden files: {len(forbidden)}")
        for f in forbidden[:40]:
            print(f"  {f}")
        print(f"high-entropy candidates (review manually): {len(entropy_hits)}")
        for f in entropy_hits[:10]:
            print(f"  {f['file']}:{f['line']}  {f['match']}")
        print("RESULT:", "BLOCKER" if report["blocking"] else "clean")
    return 1 if report["blocking"] else 0


if __name__ == "__main__":
    sys.exit(main())
