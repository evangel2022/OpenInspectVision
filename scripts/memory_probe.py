"""Measure 10-minute RSS trend of the running edge service (no session needed)."""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend"))

from benchmark import find_service_process  # noqa: E402


def session_state() -> str:
    with urllib.request.urlopen("http://127.0.0.1:8000/api/v1/vision/session", timeout=10) as resp:
        return json.loads(resp.read())["data"]["state"]


def upload_video() -> dict:
    boundary = "----mem"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"mem.mp4\"\r\n"
        f"Content-Type: video/mp4\r\n\r\n"
    ).encode() + (ROOT / "assets" / "generated" / "demo-synthetic.mp4").read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        "http://127.0.0.1:8000/api/v1/vision/sources",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["data"]


def post(path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else b""
    req = urllib.request.Request(
        "http://127.0.0.1:8000" + path, data=data, method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["data"]


def main() -> int:
    proc = find_service_process()
    if proc is None:
        print("service process not found")
        return 1
    src = upload_video()
    post("/api/v1/vision/session/stop")
    samples = []
    start = time.time()
    restarted = False
    while time.time() - start < 600:
        time.sleep(15)
        try:
            state = session_state()
            # Keep the pipeline running for the whole window (loop at EOF).
            if state != "running" and not restarted:
                post("/api/v1/vision/session/start", {"sourceId": src["id"], "queueCapacity": 3, "loop": True})
                restarted = True
            stats = None
            with urllib.request.urlopen("http://127.0.0.1:8000/api/v1/vision/session", timeout=10) as resp:
                stats = json.loads(resp.read())["data"].get("stats") or {}
            samples.append(
                {
                    "t": round(time.time() - start),
                    "rssMb": round(proc.memory_info().rss / (1024 * 1024), 1),
                    "cpuPct": proc.cpu_percent(interval=None),
                    "state": state,
                    "processed": stats.get("framesProcessed"),
                    "loops": stats.get("loops"),
                }
            )
        except Exception as exc:  # noqa: BLE001
            samples.append({"t": round(time.time() - start), "error": str(exc)})
    post("/api/v1/vision/session/stop")
    running = [s for s in samples if s.get("state") == "running" and "rssMb" in s]
    rss = [s["rssMb"] for s in running] or [s["rssMb"] for s in samples if "rssMb" in s]
    processed = [s["processed"] for s in running if s.get("processed")]
    out = {
        "servicePid": proc.pid,
        "durationSec": samples[-1]["t"] if samples else 0,
        "runningSamples": len(running),
        "framesProcessedInWindow": (max(processed) - min(processed)) if processed else None,
        "rssStartMb": rss[0] if rss else None,
        "rssEndMb": rss[-1] if rss else None,
        "rssMaxMb": max(rss) if rss else None,
        "rssDeltaMb": round(rss[-1] - rss[0], 1) if rss else None,
        "samples": samples,
    }
    target = ROOT / "artifacts" / "perf" / "memory-10min.json"
    target.write_text(json.dumps(out, indent=1), encoding="utf-8")
    summary = {k: v for k, v in out.items() if k != "samples"}
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
