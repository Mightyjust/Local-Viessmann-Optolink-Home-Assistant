"""Periodic polling of the profile's datapoints into the cache.

One scheduler, one request at a time (the client serialises anyway). Failures never spin:
a failed datapoint is retried only after a back-off, a dead link pauses the whole loop.
"""
from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Callable
from typing import Any

from ..devices.profile import Datapoint, Profile
from ..optolink.client import PRIO_NORMAL, OptolinkClient
from ..optolink.decoder import decode, in_range
from ..optolink.exceptions import (
    DeviceError,
    NotConnectedError,
    OptolinkError,
    ProtocolError,
)

log = logging.getLogger("polling")


class PollingService:
    def __init__(
        self,
        client: OptolinkClient,
        profile: Profile,
        *,
        interval_overrides: dict[str, float] | None = None,
        on_reading: Callable[[Datapoint, Any, bytes], None],
        on_failure: Callable[[Datapoint, str], None],
    ):
        self._client = client
        self._profile = profile
        self._overrides = interval_overrides or {}
        self._on_reading = on_reading
        self._on_failure = on_failure
        self.cycles = 0
        self.last_cycle_at: float | None = None

    def _interval(self, dp: Datapoint) -> float:
        return self._profile.interval(dp, self._overrides)

    async def run(self, stop: asyncio.Event) -> None:
        dps = {d.name: d for d in self._profile.active()}
        due: dict[str, float] = {name: 0.0 for name in dps}
        log.info("polling %d datapoints", len(dps))
        while not stop.is_set():
            now = time.monotonic()
            ready = sorted((t, n) for n, t in due.items() if t <= now)
            if not ready:
                nxt = min(due.values(), default=now + 1)
                await _sleep(stop, min(max(nxt - now, 0.05), 1.0) if math.isfinite(nxt) else 1.0)
                continue
            for _, name in ready:
                if stop.is_set():
                    return
                dp = dps[name]
                now = time.monotonic()
                try:
                    raw = await self._client.read(dp.addr, dp.length, PRIO_NORMAL)
                    value = decode(dp, raw)
                except NotConnectedError as exc:
                    self._on_failure(dp, f"not connected: {exc}")
                    due[name] = now + 2.0
                    await _sleep(stop, 2.0)       # link down: pause the whole round
                    break
                except DeviceError as exc:
                    self._on_failure(dp, f"device refused: {exc}")
                    due[name] = now + max(self._interval(dp), 120.0)
                    continue
                except (ProtocolError, OptolinkError) as exc:
                    self._on_failure(dp, f"{type(exc).__name__}: {exc}")
                    due[name] = now + min(max(self._interval(dp), 5.0), 30.0)
                    continue
                if not in_range(dp, value):
                    self._on_failure(dp, f"value {value} outside plausible range {dp.range}")
                    due[name] = now + max(self._interval(dp), 10.0)
                    continue
                self._on_reading(dp, value, raw)
                interval = self._interval(dp)
                due[name] = now + interval if interval > 0 else math.inf
            self.cycles += 1
            self.last_cycle_at = time.time()


async def _sleep(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        pass
