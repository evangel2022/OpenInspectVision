"""WebSocket result hub with drop-oldest delivery.

Guarantees (OIV-002 P0-5):
* A slow or disconnected UI can never grow memory: each client owns a
  single-slot mailbox, the newest frame always replaces the previous one.
* Server-side exceptions are pushed explicitly as ``{"type": "error"}`` messages.
* Clients replay the last frame on reconnect (``replay``) so the viewport does
  not go blank.
* ``snapshot`` messages carry session state + stats for the REST-free refresh.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Optional

log = logging.getLogger(__name__)


@dataclass
class ClientSlot:
    queue: "asyncio.Queue[Optional[dict[str, Any]]]" = field(default_factory=lambda: asyncio.Queue(maxsize=1))

    def offer(self, message: dict[str, Any]) -> int:
        """Offer a message; returns the number of messages dropped (0 or 1)."""
        dropped = 0
        while True:
            try:
                self.queue.put_nowait(message)
                return dropped
            except asyncio.QueueFull:
                try:
                    self.queue.get_nowait()
                    dropped += 1
                except asyncio.QueueEmpty:
                    pass


class WebSocketHub:
    """Owns the event loop reference and all connected client slots."""

    def __init__(self) -> None:
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._clients: dict[int, ClientSlot] = {}
        self._lock = threading.Lock()
        self._last_frame: Optional[dict[str, Any]] = None
        self._last_snapshot: Optional[dict[str, Any]] = None
        self.frames_sent = 0
        self.frames_dropped = 0

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    # -------------------------------------------------------------- clients
    def register(self) -> tuple[int, ClientSlot]:
        slot = ClientSlot()
        cid = id(slot)
        with self._lock:
            self._clients[cid] = slot
        return cid, slot

    def unregister(self, cid: int) -> None:
        with self._lock:
            self._clients.pop(cid, None)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def close_all(self, reason: str = "service shutting down") -> int:
        """Tell every client the service is going away, then clear the slots.

        Called from the lifespan shutdown path so a browser sees a clean close
        instead of a dropped TCP connection.
        """
        message = {"type": "bye", "reason": reason}
        with self._lock:
            slots = list(self._clients.values())
            self._clients.clear()
        for slot in slots:
            try:
                slot.offer(message)
            except Exception:  # noqa: BLE001 - shutdown must never raise
                pass
        return len(slots)

    def replay_messages(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        with self._lock:
            if self._last_snapshot is not None:
                out.append(self._last_snapshot)
            if self._last_frame is not None:
                frame = dict(self._last_frame)
                frame["replay"] = True
                out.append(frame)
        return out

    # -------------------------------------------------------------- publish
    def _publish(self, message: dict[str, Any], kind: str) -> None:
        with self._lock:
            if kind == "frame":
                self._last_frame = message
            elif kind == "snapshot":
                self._last_snapshot = message
            slots = list(self._clients.values())
        dropped = 0
        for slot in slots:
            dropped += slot.offer(message)
        self.frames_dropped += dropped
        if kind == "frame":
            self.frames_sent += 1

    def publish_threadsafe(self, message: dict[str, Any], kind: str = "frame") -> None:
        """Called from worker threads (capture/inference) — never blocks."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._publish, message, kind)
        except RuntimeError:  # loop already shut down
            pass

    # -------------------------------------------------------------- messages
    def frame_message(self, frame: dict[str, Any]) -> dict[str, Any]:
        return {"type": "frame", **frame}

    def snapshot(self, session: dict[str, Any], extra: Optional[dict[str, Any]] = None) -> None:
        message = {"type": "snapshot", "session": session, "hub": self.stats()}
        if extra:
            message.update(extra)
        self.publish_threadsafe(message, kind="snapshot")

    def event(self, event_type: str, payload: dict[str, Any]) -> None:
        self.publish_threadsafe({"type": event_type, **payload}, kind=event_type)

    def error(self, code: str, message: str) -> None:
        log.warning("vision ws error %s: %s", code, message)
        self.publish_threadsafe({"type": "error", "code": code, "message": message}, kind="error")

    def stats(self) -> dict[str, Any]:
        return {
            "clients": self.client_count,
            "framesSent": self.frames_sent,
            "framesDroppedForSlowClients": self.frames_dropped,
        }

    @staticmethod
    def dumps(message: dict[str, Any]) -> str:
        return json.dumps(message, separators=(",", ":"))
