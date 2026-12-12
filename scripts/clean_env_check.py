"""Clean-environment functional verification (OIV-004 §六, steps 5–11).

Runs against an isolated instance (separate data dir + database + port) started
by ``scripts/verify_clean_env.ps1``. Uses only the standard library so it works
with any Python that the isolated venv provides.

Checks
  5  real ONNX model loaded on CPU
  6  image import + measured inference latency
  7  video import + continuous inference
  8  WebSocket frame stream
  9  inspection task + persisted real detection events
 10  restart persistence (tasks / events / run summaries survive)
 11  CSV / JSON export content matches the database
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS: dict[str, object] = {}
FAILURES: list[str] = []


def ok(message: str, **data: object) -> None:
    print(f"  OK   {message}")
    RESULTS.update(data)


def fail(message: str) -> None:
    print(f"  FAIL {message}")
    FAILURES.append(message)


def call(base: str, method: str, path: str, body: dict | None = None, timeout: float = 180) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read()).get("data", {})


def raw(base: str, path: str) -> bytes:
    with urllib.request.urlopen(base + path, timeout=120) as resp:
        return resp.read()


def upload(base: str, path: Path, mime: str) -> dict:
    boundary = f"----clean{uuid.uuid4().hex[:8]}"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
        f"Content-Type: {mime}\r\n\r\n"
    ).encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        base + "/vision/sources",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read())["data"]


def ws_check(base_ws: str) -> int:
    """Minimal RFC6455 client: count binary/text frame messages."""
    import base64
    import os
    import socket
    import struct

    host, port = base_ws.replace("ws://", "").split("/")[0].split(":")
    sock = socket.create_connection((host, int(port)), timeout=15)
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall(
        (
            f"GET /ws/vision HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode()
    )
    header = b""
    while b"\r\n\r\n" not in header:
        header += sock.recv(4096)
    if b"101" not in header.split(b"\r\n")[0]:
        sock.close()
        return -1

    count = 0
    deadline = time.time() + 25
    buffer = b""

    def need(n: int) -> bytes:
        nonlocal buffer
        while len(buffer) < n:
            chunk = sock.recv(65536)
            if not chunk:
                raise ConnectionError("closed")
            buffer += chunk
        out, buffer = buffer[:n], buffer[n:]
        return out

    try:
        while time.time() < deadline:
            head = need(2)
            opcode = head[0] & 0x0F
            length = head[1] & 0x7F
            if length == 126:
                length = struct.unpack(">H", need(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", need(8))[0]
            payload = need(length) if length else b""
            if opcode == 0x1:  # text
                try:
                    message = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if message.get("type") == "frame":
                    count += 1
                    if count >= 10:
                        break
            elif opcode == 0x8:
                break
    except (ConnectionError, TimeoutError):
        pass
    finally:
        sock.close()
    return count


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8100)
    ap.add_argument("--phase", choices=["functional", "post-restart"], default="functional")
    ap.add_argument("--results", default="")
    args = ap.parse_args()
    base = f"http://127.0.0.1:{args.port}/api/v1"
    ws_base = f"ws://127.0.0.1:{args.port}"

    if args.phase == "functional":
        return functional(base, ws_base, args.results)
    return post_restart(base, args.results)


def functional(base: str, ws_base: str, results_path: str) -> int:
    # ---------------------------------------------------------------- 5. model
    print("\n[clean-env] 5. real ONNX model loaded on CPU")
    state = call(base, "GET", "/models/state")
    if state.get("state") == "loaded" and state.get("backend") == "cpu":
        ok(f"model {state['modelId']} loaded on {state['backend']} in {state.get('loadMs', 0):.0f} ms",
           model=state["modelId"])
    else:
        fail(f"model not loaded: {state.get('state')}")

    registry = call(base, "GET", "/models/registry")
    if registry.get("usable"):
        ok(f"model registry verified: {', '.join(registry['usable'])}")
    else:
        fail("model registry reports no usable model")

    # ---------------------------------------------------------------- 6. image
    print("\n[clean-env] 6. image import + CPU inference")
    image = ROOT / "assets" / "vision" / "samples_synthetic" / "demo-scene-wide.png"
    src = upload(base, image, "image/png")
    ok(f"image imported: {src['name']} {src['width']}x{src['height']}")
    bench = call(base, "POST", "/models/benchmark", {"iterations": 10})
    ok(f"measured inference: avg {bench['avgMs']:.2f} ms, p95 {bench['p95Ms']:.2f} ms",
       imageInferenceAvgMs=round(bench["avgMs"], 2))

    # ------------------------------------------------------------- 7/9. video
    print("\n[clean-env] 7. video import + continuous inference")
    video = ROOT / "assets" / "generated" / "demo-synthetic.mp4"
    if not video.is_file():
        # assets/generated is git-ignored, so a source checkout must render the clip.
        print("  ..   demo clip absent; rendering it from the synthetic scene")
        import subprocess

        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "make_synthetic_assets.py"), "--video"],
            check=True,
            capture_output=True,
        )
    if not video.is_file():
        fail("could not render the demo clip (scripts/make_synthetic_assets.py)")
        return finish(results_path)
    vsrc = upload(base, video, "video/mp4")
    ok(f"video imported: {vsrc['frameCount']} frames @ {vsrc['fps']:.0f} fps {vsrc['width']}x{vsrc['height']}")

    print("\n[clean-env] 9. inspection task + persisted detection events")
    task = call(base, "POST", "/tasks", {"name": f"clean-env {datetime.now():%H%M%S}", "sourceId": vsrc["id"]})
    started = call(base, "POST", f"/tasks/{task['id']}/start", {"sourceId": vsrc["id"]})
    run_id = started["run"]["id"]
    ok(f"task {task['code']} started (run {run_id})")

    frames = 0
    deadline = time.time() + 60
    while time.time() < deadline:
        session = call(base, "GET", "/vision/session")
        frames = (session.get("stats") or {}).get("framesProcessed") or 0
        if frames >= 40:
            break
        time.sleep(1)
    if frames >= 40:
        ok(f"continuous inference: {frames} frames processed", videoFrames=frames)
    else:
        fail(f"only {frames} frames processed")

    print("\n[clean-env] 8. websocket frame stream")
    ws_frames = ws_check(ws_base)
    if ws_frames >= 5:
        ok(f"websocket streamed {ws_frames} frame messages", wsFrames=ws_frames)
    else:
        fail(f"websocket delivered {ws_frames} frames")

    events = call(base, "GET", f"/events?runId={run_id}&limit=100")
    if events["meta"]["total"] >= 1 and events["items"][0]["provenance"] == "model_inference":
        ok(f"{events['meta']['total']} real detection events persisted (model_inference)", events=events["meta"]["total"])
    else:
        fail("no real detection events persisted")

    stopped = call(base, "POST", f"/tasks/{task['id']}/stop", {"status": "completed"})
    run = stopped["run"]
    if run["processedFrames"] > 0 and run["p95LatencyMs"] is not None:
        ok(f"run finalised: {run['processedFrames']} frames, {run['averageFps']} fps, "
           f"p95 {run['p95LatencyMs']} ms", runFrames=run["processedFrames"])
    else:
        fail("run summary has no measurements")

    # -------------------------------------------------------------- 11. export
    print("\n[clean-env] 11. CSV / JSON export")
    csv_bytes = raw(base, f"/reports/runs/{run_id}/export?format=csv")
    json_bytes = raw(base, f"/reports/runs/{run_id}/export?format=json")
    csv_text = csv_bytes.decode("utf-8")
    exported = json.loads(json_bytes)
    if "event code" in csv_text and f"run,id,{run_id}" in csv_text.replace(" ", ""):
        ok(f"CSV export OK ({len(csv_bytes)} bytes, {len(exported['events']['items'])} event rows)")
    else:
        fail("CSV export does not match the run")
    if exported["run"]["processedFrames"] == run["processedFrames"] and exported["run"]["p95LatencyMs"] == run["p95LatencyMs"]:
        ok(f"JSON export matches the database ({len(json_bytes)} bytes)")
    else:
        fail("JSON export differs from the database record")

    RESULTS.update(
        {
            "taskId": task["id"],
            "taskCode": task["code"],
            "runId": run_id,
            "sourceId": vsrc["id"],
            "events": events["meta"]["total"],
            "runFrames": run["processedFrames"],
        }
    )
    return finish(results_path)


def post_restart(base: str, results_path: str) -> int:
    print("\n[clean-env] 10. restart persistence (after service restart)")
    saved = json.loads(Path(results_path).read_text(encoding="utf-8")) if results_path and Path(results_path).is_file() else {}
    task_id = saved.get("taskId")
    run_id = saved.get("runId")
    if not task_id or not run_id:
        fail("no previous run recorded")
        return finish(results_path)
    task = call(base, "GET", f"/tasks/{task_id}")
    run = call(base, "GET", f"/runs/{run_id}")
    events = call(base, "GET", f"/events?runId={run_id}&limit=100")
    if task["id"] == task_id and task["status"] == "completed":
        ok(f"task {task['code']} survived the restart (status {task['status']})")
    else:
        fail("task did not survive the restart")
    if run["processedFrames"] == saved.get("runFrames") and run["status"] == "completed":
        ok(f"run summary survived: {run['processedFrames']} frames, p95 {run['p95LatencyMs']} ms")
    else:
        fail(f"run summary changed across restart ({run['processedFrames']} frames)")
    if events["meta"]["total"] >= 1:
        ok(f"{events['meta']['total']} events survived the restart")
    else:
        fail("events lost across restart")
    session = call(base, "GET", "/vision/session")
    if session["state"] == "idle":
        ok("no phantom running session after restart")
    else:
        fail(f"session state after restart: {session['state']}")
    return finish(results_path)


def finish(results_path: str) -> int:
    if results_path:
        target = Path(results_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Merge with anything already recorded (functional + post-restart phases).
        merged: dict[str, object] = {}
        if target.is_file():
            try:
                merged.update(json.loads(target.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                pass
        merged.update(RESULTS)
        merged["phaseComplete"] = merged.get("phaseComplete", 0) + 1
        target.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    if FAILURES:
        print(f"\n[clean-env] {len(FAILURES)} failure(s)")
        return 1
    print("\n[clean-env] functional checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
