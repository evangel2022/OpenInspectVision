#!/usr/bin/env python
"""End-to-end smoke check of the live vision engine over HTTP + WebSocket.

Requires the edge service to be running (scripts/start.ps1) and network access
to Python's stdlib only (no extra dependencies). Exits non-zero on failure.

    python scripts/smoke_vision.py [--base http://127.0.0.1:8000] [--video]
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import struct
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class _WS:
    """Minimal WebSocket client (text frames only) for smoke checks."""

    def __init__(self, base: str, path: str) -> None:
        host_port = base.split("//", 1)[1]
        host, port = host_port.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            "GET /ws/vision HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        self.sock.sendall(req.encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("websocket handshake failed")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b"101" not in head.split(b"\r\n")[0]:
            raise RuntimeError(f"websocket upgrade failed: {head[:120]!r}")

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("socket closed")
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def recv(self) -> str:
        """Read one complete (possibly fragmented) text message."""
        fragments: list[bytes] = []
        while True:
            b1, b2 = self._read(2)
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read(8))[0]
            payload = self._read(length)
            if opcode == 0x8:  # close
                raise ConnectionError("websocket closed by peer")
            if opcode == 0x9:  # ping
                self.sock.sendall(b"\x8a" + bytes([len(payload)]) + payload)
                continue
            if opcode in (0x1, 0x0):
                fragments.append(payload)
            if fin:
                return b"".join(fragments).decode("utf-8", "replace")

    def close(self) -> None:
        try:
            self.sock.sendall(b"\x88\x00")
        finally:
            self.sock.close()


def _post(base: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else b""
    req = urllib.request.Request(
        base + path, data=data, method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def _get(base: str, path: str) -> dict:
    with urllib.request.urlopen(base + path, timeout=30) as resp:
        return json.loads(resp.read())


def _upload(base: str, file: Path) -> dict:
    boundary = "----oivsmoke"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{file.name}\"\r\n"
        f"Content-Type: {'video/mp4' if file.suffix == '.mp4' else 'image/png'}\r\n\r\n"
    ).encode() + file.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        base + "/api/v1/vision/sources",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["data"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--video", default=str(ROOT / "assets" / "generated" / "demo-synthetic.mp4"))
    args = parser.parse_args(argv)
    base = args.base.rstrip("/")

    state = _get(base, "/api/v1/models/state")["data"]
    print(f"[smoke] model: {state['modelId']} backend={state['backend']} available={state['available']}")
    if not state["available"]:
        print("[smoke] FAIL: no model loaded (run scripts/fetch_models.py)")
        return 2

    sample = sorted((ROOT / "assets" / "vision" / "samples_synthetic").glob("*.png"))[0]
    src = _upload(base, sample)
    print(f"[smoke] uploaded {src['name']} -> {src['width']}x{src['height']}")

    ws = _WS(base, "/ws/vision")
    hello = json.loads(ws.recv())
    assert hello["type"] == "hello", hello
    _post(base, "/api/v1/vision/session/start", {"sourceId": src["id"], "queueCapacity": 8})

    frame = None
    deadline = time.time() + 60
    while time.time() < deadline:
        msg = json.loads(ws.recv())
        if msg.get("type") == "frame":
            frame = msg
            break
    if not frame:
        print("[smoke] FAIL: no frame over WebSocket")
        return 1
    print(
        f"[smoke] frame #{frame['frameId']} provenance={frame['provenance']} detections={len(frame['detections'])} "
        f"inference={frame['inferenceLatencyMs']:.1f}ms e2e={frame['endToEndLatencyMs']:.1f}ms"
    )
    for d in frame["detections"][:5]:
        print(f"          - {d['label']} {d['score']:.2f} {d['bbox']}")
    if frame["provenance"] != "model_inference" or not frame["detections"]:
        print("[smoke] FAIL: expected real model_inference detections")
        return 1

    video = Path(args.video)
    if video.is_file():
        vsrc = _upload(base, video)
        print(f"[smoke] uploaded video {vsrc['name']} ({vsrc['frameCount']} frames @ {vsrc['fps']} fps)")
        _post(base, "/api/v1/vision/session/stop")
        _post(base, "/api/v1/vision/session/start", {"sourceId": vsrc["id"], "queueCapacity": 8})
        got = 0
        t0 = time.time()
        last = None
        try:
            while time.time() - t0 < 30:
                msg = json.loads(ws.recv())
                if msg.get("type") == "frame":
                    got += 1
                    last = msg
                if msg.get("type") == "state" and msg["session"]["state"] == "completed":
                    break
                if got > 200:
                    break
        except ConnectionError as exc:  # backpressure: the client fell behind and was cut off
            print(f"[smoke] note: websocket dropped by server during video run ({exc})")
        print(f"[smoke] video frames received={got} last fps={last['fps'] if last else 0}")
    _post(base, "/api/v1/vision/session/stop")
    ws.close()
    print("[smoke] OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

