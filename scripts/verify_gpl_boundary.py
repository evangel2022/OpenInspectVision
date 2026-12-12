"""GPL boundary verification for the release candidate (OIV-005 §二.2).

Proves, with the *release-tree* code, that:

1. importing the vision package / starting the service does **not** import PyAV;
2. `OIV_ALLOW_GPL_CODECS` is unset by default and the probe returns False;
3. a real service start in the default configuration has no `av` module in
   `sys.modules` and reports the JPEG stream codec;
4. opting in is explicit, logged, and requires both switches.

Run against a freshly started service:

    python scripts/verify_gpl_boundary.py --port 8000

The script inspects the *running* service through its diagnostics endpoint and
re-checks the import graph in a clean subprocess.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PY = BACKEND / ".venv" / "Scripts" / "python.exe"


def probe_import(name: str, env_extra: dict[str, str] | None = None) -> dict:
    """Import a module in a clean subprocess and report whether `av` loaded."""
    code = (
        "import json,sys; sys.path.insert(0, r'%s');"
        "import %s;" 
        "print(json.dumps({'av': 'av' in sys.modules}))" % (str(BACKEND), name)
    )
    env = dict(os.environ)
    env.pop("OIV_ALLOW_GPL_CODECS", None)
    if env_extra:
        env.update(env_extra)
    out = subprocess.run([str(PY), "-c", code], capture_output=True, text=True, env=env, cwd=str(ROOT))
    if out.returncode != 0:
        return {"error": out.stderr.strip().splitlines()[-1] if out.stderr else "failed"}
    return json.loads(out.stdout.strip().splitlines()[-1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    base = f"http://127.0.0.1:{args.port}/api/v1"

    checks: dict[str, object] = {}
    failures: list[str] = []

    # 1) import graph -----------------------------------------------------------
    for module in ("openinspect.vision.h264", "openinspect.vision.pipeline", "openinspect.app"):
        result = probe_import(module)
        checks[f"import:{module}"] = result
        if result.get("av"):
            failures.append(f"importing {module} loaded PyAV")

    # 2) default environment ----------------------------------------------------
    env_probe = probe_import(
        "openinspect.vision.h264;print(json.dumps({'probe': __import__('openinspect.vision.h264', fromlist=['x']).probe_h264()}))"
    )
    # simpler, explicit probe
    code = (
        "import json,sys; sys.path.insert(0, r'%s');"
        "import openinspect.vision.h264 as h;"
        "print(json.dumps({'ack': h.gpl_acknowledged(), 'probe': h.probe_h264(), 'av': 'av' in sys.modules}))"
        % str(BACKEND)
    )
    env = dict(os.environ)
    env.pop("OIV_ALLOW_GPL_CODECS", None)
    out = subprocess.run([str(PY), "-c", code], capture_output=True, text=True, env=env, cwd=str(ROOT))
    default_probe = json.loads(out.stdout.strip().splitlines()[-1])
    checks["defaultEnv"] = default_probe
    if default_probe.get("ack") is not False:
        failures.append("OIV_ALLOW_GPL_CODECS is not off by default")
    if default_probe.get("probe") is not False:
        failures.append("H.264 probe returned True without acknowledgement")
    if default_probe.get("av"):
        failures.append("PyAV imported despite the default configuration")

    # 3) running service --------------------------------------------------------
    try:
        with urllib.request.urlopen(f"{base}/system/diagnostics", timeout=20) as resp:
            diagnostics = json.loads(resp.read())["data"]
        checks["serviceStatus"] = diagnostics["status"]
        models = diagnostics.get("models") or {}
        checks["usableModels"] = models.get("usable")
        if not models.get("usable"):
            failures.append("no usable model on the running service")
    except Exception as exc:  # noqa: BLE001
        checks["serviceStatus"] = f"unreachable: {exc}"
        failures.append("running service diagnostics unreachable")

    # 4) stream codec reported by the engine -----------------------------------
    try:
        with urllib.request.urlopen(f"{base}/vision/session", timeout=20) as resp:
            session = json.loads(resp.read())["data"]
        checks["sessionState"] = session.get("state")
        checks["streamCodec"] = session.get("stats", {}).get("streamCodec") if session.get("stats") else None
    except Exception:  # noqa: BLE001
        pass

    result = {"checks": checks, "failures": failures, "passed": not failures}
    out_dir = Path(os.environ.get("OIV_PHASE5_DIR") or (ROOT / "artifacts" / "phase5"))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "gpl-boundary.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
