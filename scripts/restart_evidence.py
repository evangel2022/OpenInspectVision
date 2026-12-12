"""Phase 3 restart-persistence evidence (two-phase, driven by restart_evidence.ps1).

Phase A (`--before`) creates a task, a completed run and a resolved event through
the live API, records the service PIDs so the caller can restart it, and writes
the snapshot to disk.

Phase B (`--after`) re-reads everything after the restart and asserts:
  * all records survived with identical measured values,
  * the task that was *active* at shutdown is now `interrupted` (never `running`),
  * the engine session is idle (no phantom pipeline),
  * the database schema version and record counts are unchanged.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000/api/v1"
OUT = ROOT / "artifacts" / "phase3"
SNAPSHOT = OUT / "restart-snapshot.json"


def call(method: str, path: str, body: dict | None = None, timeout: float = 120) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read()).get("data", {})


def upload_sample() -> dict:
    sample = ROOT / "assets" / "vision" / "samples_synthetic" / "demo-scene-wide.png"
    boundary = "----restart"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"restart-sample.png\"\r\n"
        f"Content-Type: image/png\r\n\r\n"
    ).encode() + sample.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        BASE + "/vision/sources",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["data"]


def phase_before() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    health = call("GET", "/db/health")

    source = upload_sample()
    task = call(
        "POST", "/tasks", {"name": f"Restart proof {stamp}", "description": "phase 3 restart evidence", "sourceId": source["id"]}
    )
    started = call("POST", f"/tasks/{task['id']}/start", {"sourceId": source["id"], "loop": True})
    run_id = started["run"]["id"]
    deadline = time.time() + 30
    while time.time() < deadline:
        stats = call("GET", "/vision/session").get("stats") or {}
        if (stats.get("framesProcessed") or 0) >= 60:
            break
        time.sleep(0.5)
    finished = call("POST", f"/tasks/{task['id']}/stop", {"status": "completed"})

    manual = call("POST", "/events", {"severity": "major", "category": "safety", "description": f"manual {stamp}"})
    call("POST", f"/events/{manual['id']}/acknowledge", {"operator": "evidence-bot"})
    resolved = call(
        "POST", f"/events/{manual['id']}/resolve", {"operator": "evidence-bot", "note": "closed before restart"}
    )

    # A task that is still ACTIVE at shutdown: it must NOT come back as running.
    active = call("POST", "/tasks", {"name": f"Active at shutdown {stamp}", "sourceId": source["id"]})
    call("POST", f"/tasks/{active['id']}/start", {"sourceId": source["id"], "loop": True})
    time.sleep(3)

    snapshot = {
        "stamp": stamp,
        "schemaVersion": health["database"]["schemaVersion"],
        "journalMode": health["database"]["journalMode"],
        "counts": call("GET", "/db/health")["counts"],
        "task": finished["task"],
        "run": call("GET", f"/runs/{run_id}"),
        "manualEvent": resolved,
        "activeTaskId": active["id"],
        "activeTaskStatusAtShutdown": call("GET", f"/tasks/{active['id']}")["status"],
    }
    SNAPSHOT.write_text(json.dumps(snapshot, indent=1), encoding="utf-8")
    print(json.dumps({"phase": "before", "snapshot": str(SNAPSHOT), "run": snapshot["run"]["id"]}, indent=1))
    return 0


def phase_after() -> int:
    snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    health = call("GET", "/db/health")
    task = call("GET", f"/tasks/{snap['task']['id']}")
    run = call("GET", f"/runs/{snap['run']['id']}")
    event = call("GET", f"/events/{snap['manualEvent']['id']}")
    active = call("GET", f"/tasks/{snap['activeTaskId']}")
    session = call("GET", "/vision/session")

    checks = {
        "schemaVersionUnchanged": health["database"]["schemaVersion"] == snap["schemaVersion"],
        "walStillEnabled": health["database"]["journalMode"] == "wal",
        "taskPersisted": task["id"] == snap["task"]["id"] and task["name"] == snap["task"]["name"],
        "taskCompletedStatus": task["status"] == "completed",
        "runPersisted": run["id"] == snap["run"]["id"],
        "runStatusCompleted": run["status"] == "completed",
        "runFramesPreserved": run["processedFrames"] == snap["run"]["processedFrames"],
        "runP95Preserved": run["p95LatencyMs"] == snap["run"]["p95LatencyMs"],
        "runEventsPreserved": run["eventsTotal"] == snap["run"]["eventsTotal"],
        "eventResolvedStatus": event["status"] == "resolved",
        "eventNotePreserved": event["resolutionNote"] == snap["manualEvent"]["resolutionNote"],
        "eventOperatorPreserved": event["resolvedBy"] == "evidence-bot",
        "activeTaskNowInterrupted": active["status"] == "interrupted",
        "noTaskFalselyRunning": active["status"] != "running",
        "engineSessionIdle": session["state"] == "idle",
        "countsPreserved": health["counts"] == snap["counts"],
    }
    result = {
        "allPassed": all(checks.values()),
        "checks": checks,
        "run": {k: run[k] for k in ("id", "status", "processedFrames", "averageFps", "p95LatencyMs", "eventsTotal")},
        "activeTask": {"id": active["id"], "statusAtShutdown": snap["activeTaskStatusAtShutdown"], "statusNow": active["status"]},
        "event": {k: event[k] for k in ("code", "status", "resolvedBy", "resolutionNote", "provenance")},
        "session": session["state"],
    }
    target = OUT / f"restart-evidence-{snap['stamp']}.json"
    target.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
    print(f"[restart] written {target}")
    return 0 if result["allPassed"] else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["before", "after"])
    args = ap.parse_args()
    sys.exit(phase_before() if args.phase == "before" else phase_after())
