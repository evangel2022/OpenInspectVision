"""Phase 3 evidence: real visual inference → persisted inspection events → report.

Runs against the live edge service and the real ONNX Runtime model:
  1. upload the demo clip and create a task,
  2. start the task (real inference on decoded frames),
  3. wait until the listener has persisted events,
  4. stop, then verify through the REST API *and* by reading the SQLite file
     directly that the persisted events carry provenance=model_inference and
     match what the report/export exposes,
  5. prove that no per-frame detections were persisted (only policy events).
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000/api/v1"
OUT = ROOT / "artifacts" / "phase3"
sys.path.insert(0, str(ROOT / "backend"))

from openinspect.db.database import Database  # noqa: E402


def call(method: str, path: str, body: dict | None = None, timeout: float = 120) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read()).get("data", {})


def upload_video() -> dict:
    video = ROOT / "assets" / "generated" / "demo-synthetic.mp4"
    boundary = "----evidence"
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


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    source = upload_video()
    task = call("POST", "/tasks", {"name": f"Inference evidence {stamp}", "sourceId": source["id"]})
    started = call("POST", f"/tasks/{task['id']}/start", {"sourceId": source["id"], "loop": True})
    run_id = started["run"]["id"]

    deadline = time.time() + 60
    events: list[dict] = []
    while time.time() < deadline:
        events = call("GET", f"/events?runId={run_id}&limit=200")["items"]
        if len(events) >= 3:
            break
        time.sleep(1.0)

    stopped = call("POST", f"/tasks/{task['id']}/stop", {"status": "completed"})
    run = call("GET", f"/runs/{run_id}")
    report = call("GET", f"/reports/runs/{run_id}")
    csv_text = urllib.request.urlopen(f"{BASE}/reports/runs/{run_id}/export?format=csv", timeout=60).read().decode()

    db = Database(Path(ROOT / "backend" / "data" / "openinspect.db"))
    db.initialise()
    db_events = db.query(
        "SELECT code, severity, confidence, frame_id, provenance, status, dedupe_key FROM inspection_events WHERE run_id = ? ORDER BY code",
        (run_id,),
    )
    db_run = db.query_one(
        "SELECT processed_frames, dropped_frames, average_fps, p95_latency_ms, events_total, provenance, result_summary "
        "FROM inspection_runs WHERE id = ?",
        (run_id,),
    )
    db.close()

    checks = {
        "eventsPersisted": len(db_events) >= 3,
        "allEventsRealInference": all(r["provenance"] == "model_inference" for r in db_events),
        "eventsBelongToRun": all(r["dedupe_key"] and run_id in r["dedupe_key"] for r in db_events),
        "eventsHaveFrameIds": all(r["frame_id"] is not None for r in db_events),
        "confidencesInRange": all(r["confidence"] is not None and 0.0 <= r["confidence"] <= 1.0 for r in db_events),
        "oneEventPerLabel": len({r["dedupe_key"] for r in db_events}) == len(db_events),
        "notPerFrame": len(db_events) < (db_run["processed_frames"] or 1),
        "runMeasured": bool(db_run["processed_frames"]) and db_run["p95_latency_ms"] is not None,
        "runProvenance": db_run["provenance"] == "model_inference",
        "reportMatchesDb": report["events"]["total"] == len(db_events),
        "csvMentionsEvents": "event code" in csv_text and len([line for line in csv_text.splitlines() if line.startswith("EVT-")]) == len(db_events),
        "apiEventsMatchDb": sorted(e["code"] for e in events) == sorted(r["code"] for r in db_events),
    }
    result = {
        "allPassed": all(checks.values()),
        "checks": checks,
        "source": {"id": source["id"], "name": source["name"], "frames": source["frameCount"]},
        "run": dict(db_run) if db_run else None,
        "events": [dict(r) for r in db_events],
        "report": {
            "eventsTotal": report["events"]["total"],
            "bySeverity": report["events"]["bySeverity"],
            "statistics": report["statistics"],
        },
        "csvPreview": "\n".join(csv_text.splitlines()[:6] + ["..."] + csv_text.splitlines()[-3:]),
    }
    target = OUT / f"inference-evidence-{stamp}.json"
    target.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({"checks": checks, "allPassed": result["allPassed"], "run": result["run"], "events": result["events"]}, indent=1))
    print(f"[evidence] written {target}")
    return 0 if result["allPassed"] else 1


if __name__ == "__main__":
    sys.exit(main())
