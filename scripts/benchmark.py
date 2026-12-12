#!/usr/bin/env python
"""Benchmark + stability harness for the OpenInspect Vision engine.

Runs a real session on the edge service and records, at 1 Hz:
  processed / dropped / fps, per-stage latency (capture, preprocess, inference,
  postprocess, end-to-end, queue age), system CPU %, process RAM, GPU % (when
  NVML is available via nvidia-smi).

Outputs:
  artifacts/perf/benchmark-<ts>.json   full sample log + summary
  artifacts/perf/stability-<ts>.json   same, for long runs

Usage:
    python scripts/benchmark.py --label warm --seconds 60
    python scripts/benchmark.py --label cold --seconds 60 --cold-start
    python scripts/benchmark.py --label stability --seconds 1800 --loop
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("OIV_BASE_URL", "http://127.0.0.1:8000")
OUT = ROOT / "artifacts" / "perf"

sys.path.insert(0, str(ROOT / "backend"))
import psutil  # noqa: E402


def call(method: str, path: str, body: dict | None = None, timeout: float = 600) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read())
    return payload.get("data", payload)


def upload(video: Path, name: str = "bench.mp4") -> dict:
    boundary = "----bench"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
        f"Content-Type: video/mp4\r\n\r\n"
    ).encode() + video.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        BASE + "/api/v1/vision/sources",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=900) as resp:
        return json.loads(resp.read())["data"]


def gpu_util() -> float | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        line = out.stdout.strip().splitlines()[0]
        util, mem = [p.strip() for p in line.split(",")]
        return float(util)
    except Exception:  # noqa: BLE001
        return None


def build_long_video(src: Path, target_seconds: int, out: Path) -> Path:
    """Repeat the demo clip into a longer file so the pipeline runs continuously."""
    if out.is_file() and out.stat().st_size > 0:
        return out
    import cv2

    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if not frames:
        writer.release()
        return src
    needed = int(target_seconds * fps)
    wrote = 0
    while wrote < needed:
        for frame in frames:
            writer.write(frame)
            wrote += 1
            if wrote >= needed:
                break
    writer.release()
    return out


def find_service_process() -> psutil.Process | None:
    """Locate the interpreter actually serving /api/v1 (the venv shim re-execs Python)."""
    try:
        with urllib.request.urlopen(BASE + "/api/v1/system/resources", timeout=5) as resp:
            json.loads(resp.read())
    except Exception:  # noqa: BLE001 - service may be down; fall through to heuristics
        pass
    candidates: list[psutil.Process] = []
    listening_pids: set[int] = set()
    try:
        for conn in psutil.net_connections(kind="inet"):
            if conn.status == psutil.CONN_LISTEN and conn.laddr and conn.laddr.port in (8000, 8080):
                listening_pids.add(conn.pid)
    except (psutil.AccessDenied, OSError):
        pass
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmd = " ".join(proc.info.get("cmdline") or [])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if "openinspect" not in cmd:
            continue
        try:
            p = psutil.Process(proc.info["pid"])
            children = p.children(recursive=True) or []
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            children = []
        candidates.extend(children)
        candidates.append(p)
    # Prefer the listening process, then the largest RSS (the real server, not the shim).
    for p in candidates:
        if p.pid in listening_pids:
            return p
    live = [p for p in candidates if p.is_running()]
    if live:
        return max(live, key=lambda p: p.memory_info().rss)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--label", default="benchmark")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--video", default=str(ROOT / "assets" / "generated" / "demo-synthetic.mp4"))
    ap.add_argument("--loop", action="store_true", help="rewind the video source at EOF (long stability runs)")
    ap.add_argument("--queue", type=int, default=3)
    ap.add_argument("--target-fps", type=float, default=20.0)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    model = call("GET", "/api/v1/models/state")
    device = call("GET", "/api/v1/system/device")
    backends = call("GET", "/api/v1/models/backends")
    env = {
        "label": args.label,
        "startedAt": datetime.now().isoformat(timespec="seconds"),
        "host": platform.node(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "onnxruntime": model.get("providers"),
        "device": device,
        "backends": backends,
        "model": {"id": model.get("modelId"), "loadMs": model.get("loadMs"), "backend": model.get("backend")},
        "stream": "jpeg",
        "queueCapacity": args.queue,
        "targetFps": args.target_fps,
    }

    video = Path(args.video)
    src = upload(video, "bench.mp4")
    env["video"] = {"width": src["width"], "height": src["height"], "fps": src["fps"], "frames": src["frameCount"]}

    call("POST", "/api/v1/vision/session/stop")
    call("POST", "/api/v1/vision/sources/" + src["id"]) if False else None
    t_start = time.time()
    started = call(
        "POST",
        "/api/v1/vision/session/start",
        {"sourceId": src["id"], "queueCapacity": args.queue, "targetFps": args.target_fps, "loop": args.loop},
    )
    env["sessionStartedAt"] = datetime.now().isoformat(timespec="seconds")

    proc = find_service_process() or psutil.Process()
    proc_rss_start = round(proc.memory_info().rss / (1024 * 1024), 1)
    samples: list[dict] = []
    psutil.cpu_percent(interval=None)
    try:
        while time.time() - t_start < args.seconds:
            time.sleep(1.0)
            st = call("GET", "/api/v1/vision/session")
            stats = st.get("stats") or {}
            samples.append(
                {
                    "t": round(time.time() - t_start, 1),
                    "state": st.get("state"),
                    "fps": stats.get("fps"),
                    "processed": stats.get("framesProcessed"),
                    "dropped": stats.get("framesDropped"),
                    "queueDepth": stats.get("queueDepth"),
                    "queueMax": stats.get("queueMaxDepth"),
                    "inferenceAvgMs": (stats.get("inferenceLatencyMs") or {}).get("avg"),
                    "inferenceP95Ms": (stats.get("inferenceLatencyMs") or {}).get("p95"),
                    "e2eAvgMs": (stats.get("endToEndLatencyMs") or {}).get("avg"),
                    "e2eP95Ms": (stats.get("endToEndLatencyMs") or {}).get("p95"),
                    "queueAgeMs": (stats.get("queueAgeMs") or {}).get("avg"),
                    "cpuPct": psutil.cpu_percent(interval=None),
                    "procCpuPct": proc.cpu_percent(interval=None),
                    "procRssMb": round(proc.memory_info().rss / (1024 * 1024), 1),
                    "gpuPct": gpu_util(),
                }
            )
            if st.get("state") in ("completed", "error", "stopped"):
                break
    finally:
        final = call("POST", "/api/v1/vision/session/stop")

    def col(key: str) -> list[float]:
        return [s[key] for s in samples if isinstance(s.get(key), (int, float))]

    def pct(values: list[float], p: float) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        k = (len(ordered) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
        return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 3)

    elapsed = time.time() - t_start
    processed = max([s.get("processed") or 0 for s in samples] or [0])
    summary = {
        "elapsedSec": round(elapsed, 1),
        "samples": len(samples),
        "framesProcessed": processed,
        "framesDropped": max([s.get("dropped") or 0 for s in samples] or [0]),
        "queueMaxDepth": max([s.get("queueMax") or 0 for s in samples] or [0]),
        "queueCapacity": args.queue,
        "effectiveFps": round(processed / elapsed, 2) if elapsed else 0,
        "fpsAvg": round(statistics.mean(col("fps")), 2) if col("fps") else None,
        "fpsMin": round(min(col("fps")), 2) if col("fps") else None,
        "inferenceAvgMs": round(statistics.mean(col("inferenceAvgMs")), 2) if col("inferenceAvgMs") else None,
        "inferenceP95Ms": pct(col("inferenceP95Ms"), 0.95),
        "e2eAvgMs": round(statistics.mean(col("e2eAvgMs")), 2) if col("e2eAvgMs") else None,
        "e2eP95Ms": pct(col("e2eP95Ms"), 0.95),
        "queueAgeAvgMs": round(statistics.mean(col("queueAgeMs")), 2) if col("queueAgeMs") else None,
        "cpuPctAvg": round(statistics.mean(col("cpuPct")), 1) if col("cpuPct") else None,
        "procCpuPctAvg": round(statistics.mean(col("procCpuPct")), 1) if col("procCpuPct") else None,
        "procRssMbStart": proc_rss_start,
        "procRssMbEnd": round(proc.memory_info().rss / (1024 * 1024), 1),
        "procRssMbMax": max([proc_rss_start, *(col("procRssMb") or [proc_rss_start])]),
        "servicePid": proc.pid,
        "gpuPctAvg": round(statistics.mean(col("gpuPct")), 1) if col("gpuPct") else None,
    }
    payload = {"env": env, "summary": summary, "samples": samples}
    out = OUT / f"{args.label}-{stamp}.json"
    out.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print(f"[benchmark] written {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

