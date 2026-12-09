"""WebSocket endpoint /api/v1/ws.

Protocol: the first client message must be {"type": "auth", "token": "..."} (within 5 s)
unless authentication is disabled. The server then sends a full "snapshot" and afterwards
events: value_changed, burner_started, burner_stopped, operating_mode_changed,
setpoint_changed, fault_detected, fault_cleared, connection_lost, connection_restored.
"resync" means: events were dropped, reload via REST. A "ping" is sent every 25 s.
"""
from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core.security import token_matches

router = APIRouter()


@router.websocket("/api/v1/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    gw = websocket.app.state.gateway
    await websocket.accept()
    if gw.token is not None:
        try:
            msg = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        except (TimeoutError, ValueError, WebSocketDisconnect, RuntimeError):
            with contextlib.suppress(Exception):
                await websocket.close(code=4401)
            return
        if msg.get("type") != "auth" or not token_matches(gw.token, msg.get("token")):
            await asyncio.sleep(0.5)
            await websocket.close(code=4401)
            return
    queue = gw.hub.subscribe()
    if queue is None:
        await websocket.close(code=4429)
        return
    recv = asyncio.create_task(websocket.receive_text())
    get = asyncio.create_task(queue.get())
    try:
        await websocket.send_json({"type": "snapshot", **gw.snapshot()})
        while True:
            done, _ = await asyncio.wait({recv, get}, timeout=25, return_when=asyncio.FIRST_COMPLETED)
            if not done:
                await websocket.send_json({"type": "ping"})
                continue
            if recv in done:
                text = recv.result()            # raises WebSocketDisconnect on close
                if '"ping"' in text:
                    await websocket.send_json({"type": "pong"})
                recv = asyncio.create_task(websocket.receive_text())
            if get in done:
                event = get.result()
                if event.get("type") == "token_changed":
                    await websocket.close(code=4401)      # everyone must log in again with the new token
                    return
                await websocket.send_json(event)
                get = asyncio.create_task(queue.get())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        recv.cancel()
        get.cancel()
        gw.hub.unsubscribe(queue)
