"""In-process event hub used by the WebSocket endpoint.

Producers (poller, write path, connection monitor) call publish(); every WebSocket
connection owns a bounded queue, so a slow client can never block polling.
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any


class EventHub:
    MAX_CLIENTS = 10

    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()

    @property
    def clients(self) -> int:
        return len(self._subs)

    def subscribe(self) -> asyncio.Queue | None:
        if len(self._subs) >= self.MAX_CLIENTS:
            return None
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, event: dict[str, Any]) -> None:
        event = {"ts": round(time.time(), 1), **event}
        for q in list(self._subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                # drop the backlog and tell the client to resynchronise via REST
                with contextlib.suppress(asyncio.QueueEmpty):
                    while True:
                        q.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    q.put_nowait({"ts": event["ts"], "type": "resync"})
