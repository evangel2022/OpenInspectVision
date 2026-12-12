"""Phase 3 performance impact: vision pipeline with vs. without event persistence.

Method (no code changes to the engine):
  * run a real video session through the measurement harness (scripts/benchmark.py
    style sampling) while the Phase 3 listener persists runs + events;
  * record the same metrics as Phase 2, plus the event write rate and the
    per-event database cost;
  * compare against the Phase 2 baseline stored in artifacts/perf/.

The Phase 3 listener runs on the inference worker thread, so its cost shows up
in the end-to-end latency and frame rate.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000/api/v1"
OUT = ROOT / "artifacts" / "phase3"

sys.path.insert(0, str(ROOT / "backend"))
import psutil  # noqa: E402


def call(method: str, path: str, body: dict | None = None, timeout: float = 120) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read()).get("data", {})


def upload_video() -> dict:
    video = ROOT / "assets" / "generated" / "demo-synthetic.mp4"
    boundary = "----perf3"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{video.name}\"\r\n"
        f"Content-Type: video/mp4\r\n\r\n"
    ).encode() + video.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        BASE + "/vision/sources",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read())["data"]


def service_process() -> psutil.Process | None:
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmd = " ".join(proc.info.get("cmdline") or [])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if "openinspect" in cmd and "--port" in cmd and proc.info["pid"] != __import__("os").getpid():
            try:
                p = psutil.Process(proc.info["pid"])
                if p.memory_info().rss > 50 * 1024 * 1024:  # the real server, not the shim
                    return p
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    return None


def measure(seconds: float = 60.0) -> dict:
    source = upload_video()
    task = call("POST", "/tasks", {"name": f"Perf probe {datetime.now():%H%M%S}", "sourceId": source["id"]})
    # loop=True keeps the producer running for the whole window, so the
    # measurement observes steady state instead of the clip's EOF.
    call("POST", f"/tasks/{task['id']}/start", {"sourceId": source["id"], "loop": True})
    proc = service_process()
    samples: list[dict] = []
    events_before = call("GET", "/events?limit=1")["meta"]["total"]
    runs_before = call("GET", "/runs?limit=1")["meta"]["total"]
    rss_before = proc.memory_info().rss / (1024 * 1024) if proc else None
    psutil.cpu_percent(interval=None)
    started = time.time()
    active_seconds = 0.0
    while time.time() - started < seconds:
        time.sleep(1.0)
        session = call("GET", "/vision/session")
        stats = session.get("stats") or {}
        if session.get("state") in ("running", "paused"):
            active_seconds += 1.0
        else:
            break  # the clip reached EOF: the run completed on its own
        samples.append(
            {
                "t": round(time.time() - started, 1),
                "fps": stats.get("fps"),
                "processed": stats.get("framesProcessed"),
                "dropped": stats.get("framesDropped"),
                "queueDepth": stats.get("queueDepth"),
                "queueMax": stats.get("queueMaxDepth"),
                "infAvg": (stats.get("inferenceLatencyMs") or {}).get("avg"),
                "e2eP95": (stats.get("endToEndLatencyMs") or {}).get("p95"),
                "e2eAvg": (stats.get("endToEndLatencyMs") or {}).get("avg"),
                "cpu": psutil.cpu_percent(interval=None),
                "rss": round(proc.memory_info().rss / (1024 * 1024), 1) if proc else None,
            }
        )
    call("POST", f"/tasks/{task['id']}/stop", {"status": "completed"})
    # Fetch the run that belongs to THIS task (the global "latest" may be another one).
    task_runs = call("GET", f"/runs?taskId={task['id']}&limit=1")["items"]
    run = task_runs[0] if task_runs else {}
    events_after = call("GET", "/events?limit=1")["meta"]["total"]

    def col(key: str) -> list[float]:
        return [s[key] for s in samples if isinstance(s.get(key), (int, float))]

    elapsed = time.time() - started
    measured_seconds = max(active_seconds, 1.0)
    return {
        "elapsedSec": round(elapsed, 2),
        "activeSeconds": round(measured_seconds, 2),
        "framesProcessed": max([s["processed"] or 0 for s in samples] or [0]),
        "framesDropped": max([s["dropped"] or 0 for s in samples] or [0]),
        "queueMaxDepth": max([s["queueMax"] or 0 for s in samples] or [0]),
        "fpsAvg": round(statistics.mean(col("fps")), 2) if col("fps") else None,
        "fpsMin": round(min(col("fps")), 2) if col("fps") else None,
        "effectiveFps": round((max([s["processed"] or 0 for s in samples] or [0])) / measured_seconds, 2),
        "inferenceAvgMs": round(statistics.mean(col("infAvg")), 2) if col("infAvg") else None,
        "e2eAvgMs": round(statistics.mean(col("e2eAvg")), 2) if col("e2eAvg") else None,
        "e2eP95Ms": round(max(col("e2eP95")), 2) if col("e2eP95") else None,
        "cpuPctAvg": round(statistics.mean(col("cpu")), 1) if col("cpu") else None,
        "serviceRssStartMb": rss_before,
        "serviceRssEndMb": col("rss")[-1] if col("rss") else None,
        "eventsPersisted": events_after - events_before,
        "runsPersisted": call("GET", "/runs?limit=1")["meta"]["total"] - runs_before,
        "eventWriteRatePerSec": round((events_after - events_before) / measured_seconds, 3),
        "run": {k: run.get(k) for k in ("id", "status", "processedFrames", "averageFps", "p95LatencyMs", "eventsTotal")},
        "samples": samples,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    result = measure(60.0)
    payload = {"timestamp": stamp, "phase3": result}
    # Phase 2 baseline for comparison (same machine, same clip, same threads)
    baseline_files = sorted((ROOT / "artifacts" / "perf").glob("warm-60s-*.json"))
    if baseline_files:
        baseline = json.loads(baseline_files[-1].read_text(encoding="utf-8"))["summary"]
        payload["phase2Baseline"] = {
            "file": baseline_files[-1].name,
            "effectiveFps": baseline["effectiveFps"],
            "fpsAvg": baseline["fpsAvg"],
            "inferenceAvgMs": baseline["inferenceAvgMs"],
            "e2eAvgMs": baseline["e2eAvgMs"],
            "e2eP95Ms": baseline["e2eP95Ms"],
        }
    target = OUT / f"performance-impact-{stamp}.json"
    target.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "samples"}, indent=1))
    if "phase2Baseline" in payload:
        print("phase2 baseline:", json.dumps(payload["phase2Baseline"], indent=1))
    print(f"[perf3] written {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
