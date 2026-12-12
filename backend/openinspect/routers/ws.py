"""WebSocket endpoints for live vision results."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, FastAPI, WebSocket, WebSocketDisconnect

from ..hub import WebSocketHub

log = logging.getLogger(__name__)


def attach_ws_routes(app: FastAPI, get_runtime) -> None:  # noqa: ANN001
    """Register WebSocket endpoints directly on the app (not via include_router).

    Starlette's include_router path is version sensitive for WebSocket routes;
    registering on ``app.websocket`` keeps the routing explicit and ordered
    before the SPA catch-all.
    """

    async def _serve(websocket: WebSocket, hub: WebSocketHub, runtime) -> None:  # noqa: ANN001
        await websocket.accept()
        hub.bind_loop(asyncio.get_running_loop())
        client_id, slot = hub.register()
        log.info("vision ws client %s connected (%d total)", client_id, hub.client_count)
        try:
            await websocket.send_text(
                hub.dumps({"type": "hello", "hub": hub.stats(), "session": runtime.session_state()})
            )
            for message in hub.replay_messages():
                await websocket.send_text(hub.dumps(message))

            async def pump() -> None:
                while True:
                    message = await slot.queue.get()
                    if message is None:
                        return
                    await websocket.send_text(hub.dumps(message))

            async def drain() -> None:
                while True:
                    raw = await websocket.receive_text()
                    if raw.strip() in ("ping", '{"type":"ping"}'):
                        await websocket.send_text(hub.dumps({"type": "pong"}))
                    elif raw.strip() in ("snapshot", '{"type":"snapshot"}'):
                        await websocket.send_text(
                            hub.dumps({"type": "snapshot", "session": runtime.session_state(), "hub": hub.stats()})
                        )

            pump_task = asyncio.create_task(pump())
            drain_task = asyncio.create_task(drain())
            done, pending = await asyncio.wait({pump_task, drain_task}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                    log.warning("vision ws task ended: %r", exc)
        except WebSocketDisconnect:
            pass
        except Exception as exc:  # noqa: BLE001 - never crash the server on a socket error
            log.warning("vision ws error: %s", exc)
        finally:
            hub.unregister(client_id)
            log.info("vision ws client %s disconnected (%d total)", client_id, hub.client_count)

    @app.websocket("/ws/vision")
    async def vision_stream(websocket: WebSocket) -> None:
        runtime = get_runtime()
        if runtime is None:
            await websocket.close(code=1011, reason="vision runtime unavailable")
            return
        await _serve(websocket, runtime.hub, runtime)

    @app.websocket("/ws/vision/{session_id}")
    async def vision_stream_for_session(websocket: WebSocket, session_id: str) -> None:  # noqa: ARG001
        runtime = get_runtime()
        if runtime is None:
            await websocket.close(code=1011, reason="vision runtime unavailable")
            return
        await _serve(websocket, runtime.hub, runtime)


def build_ws_router() -> APIRouter:  # kept for backwards compatibility
    router = APIRouter()
    return router
