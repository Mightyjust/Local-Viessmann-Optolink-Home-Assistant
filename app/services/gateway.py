"""Gateway: owns the client, identifies the device, selects the profile and runs the services."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from pathlib import Path

from .. import __version__
from ..core.config import Settings
from ..core.logging import audit_logger, journal_logger
from ..core.security import load_or_create_token
from ..devices.profile import Profile, find_profile
from ..optolink.client import PRIO_HIGH, ClientConfig, OptolinkClient
from ..optolink.exceptions import OptolinkError
from ..optolink.mock import DemoDevice, MockTransport
from ..optolink.transport import SerialTransport, Transport
from .cache_service import History, ValueCache
from .consumption_service import ConsumptionService
from .discovery import Discovery
from .heating_service import HeatingService
from .polling_service import PollingService
from .websocket_service import EventHub

log = logging.getLogger("gateway")


class Gateway:
    def __init__(self, settings: Settings, *, transport_factory=None):
        self.settings = settings
        self.started_at = time.time()
        self.hub = EventHub()
        self.phase = "starting"
        self.phase_detail: str | None = None
        self.test_released: set[str] = set()
        self.discovery = Discovery(settings, __version__)
        self.device_id: str | None = None
        self.profile: Profile | None = None
        self.heating: HeatingService | None = None
        self.polling: PollingService | None = None
        self.token: str | None = None
        if settings.auth.enabled:
            self.token = load_or_create_token(settings.path(settings.auth.token_file))
        self._factory = transport_factory or self._default_factory()
        oc = settings.optolink
        self.client = OptolinkClient(
            self._factory,
            ClientConfig(
                response_timeout_s=oc.response_timeout_s,
                retries=oc.retries,
                pause_s=oc.pause_s,
                reconnect_min_s=oc.reconnect_min_s,
                reconnect_max_s=oc.reconnect_max_s,
                session_idle_reinit_s=oc.session_idle_reinit_s,
                allow_writes=settings.writes.enabled,
            ),
        )
        self._stop: asyncio.Event | None = None
        self._tasks: list[asyncio.Task] = []

    # ---------------------------------------------------------------- setup
    def _default_factory(self):
        oc = self.settings.optolink
        if oc.transport == "mock":
            demo = DemoDevice()
            log.warning("DEMO MODE: simulated heating, no serial port is used")
            return lambda: MockTransport(demo)
        return lambda: SerialTransport(oc.port, oc.baudrate)

    async def start(self) -> None:
        self._stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        self.client.add_state_listener(lambda c: loop.call_soon_threadsafe(self._link_changed, c))
        self.client.start()
        self._tasks = [asyncio.create_task(self._main(), name="gateway-main")]
        await self.discovery.start()

    async def stop(self) -> None:
        await self.discovery.stop()
        if self._stop:
            self._stop.set()
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        if self.heating and self.heating.consumption:
            self.heating.consumption.persist(force=True)
        # releases the serial port and sends EOT so the device returns to idle
        await asyncio.get_running_loop().run_in_executor(None, self.client.stop)

    def _link_changed(self, connected: bool) -> None:
        if self.heating:
            self.heating.on_link_state(connected)
        else:
            self.hub.publish({"type": "connection_restored" if connected else "connection_lost"})

    # ----------------------------------------------------------------- main
    def _apply_test_release(self, profile: Profile) -> None:
        """Release named datapoints for writing (local test only). Unknown names abort, never ignored."""
        names = self.settings.writes.test_release
        if not names:
            return
        by_name = profile.by_name()
        for n in names:
            dp = by_name.get(n)
            if dp is None or dp.write is None:
                raise ValueError(f"writes.test_release: {n} is unknown or has no write definition")
            dp.write.verified = True
            self.test_released.add(n)
            log.warning("TEST RELEASE: %s may be written (writes.enabled=%s)", n, self.settings.writes.enabled)

    async def _main(self) -> None:
        assert self._stop is not None
        self.phase = "connecting"
        while not self._stop.is_set():
            try:
                raw = await self.client.read(0x00F8, 2, PRIO_HIGH)
                self.device_id = raw.hex().upper()
                break
            except OptolinkError as exc:
                self.phase_detail = str(exc)
                await _wait(self._stop, 3.0)
        else:
            return
        self.phase = "identifying"
        log.info("device id 0x%s", self.device_id)
        profile = find_profile(self.settings.path(self.settings.device.profiles_dir), self.device_id)
        if profile is None:
            self.phase = "unsupported_device"
            self.phase_detail = (
                f"No profile for device id 0x{self.device_id}. Polling is not started "
                "(datapoints are never guessed from other models)."
            )
            log.error(self.phase_detail)
            return
        self._apply_test_release(profile)
        self.profile = profile
        self._build_services(profile)
        self.phase, self.phase_detail = "running", None
        assert self.polling is not None and self.heating is not None
        poll = asyncio.create_task(self.polling.run(self._stop), name="polling")
        tick = asyncio.create_task(self._housekeeping(), name="housekeeping")
        self._tasks += [poll, tick]

    def _build_services(self, profile: Profile) -> None:
        s = self.settings
        cache = ValueCache(
            profile,
            interval_overrides=s.polling.intervals,
            stale_factor=s.polling.stale_factor,
            stale_min_s=s.polling.stale_min_s,
        )
        history = History(s.history.sample_interval_s, s.history.retention_h) if s.history.enabled else None
        consumption = None
        if s.consumption.enabled:
            c = s.consumption
            consumption = ConsumptionService(
                Path(s.path(c.state_file)),
                oil_flow_l_per_h=c.oil_flow_l_per_h,
                heating_value_kwh_per_l=c.heating_value_kwh_per_l,
                calibration_factor=c.calibration_factor,
                persist_interval_s=c.persist_interval_s,
            )
        self.heating = HeatingService(
            profile=profile,
            client=self.client,
            cache=cache,
            history=history,
            consumption=consumption,
            hub=self.hub,
            writes_enabled=s.writes.enabled,
            write_min_interval_s=s.writes.min_interval_s,
            audit=audit_logger(s.path(s.writes.audit_file)),
            journal=journal_logger(s.path(s.history.journal_file)) if s.history.enabled else None,
        )
        self.heating.test_released = self.test_released
        self.polling = PollingService(
            self.client,
            profile,
            interval_overrides=s.polling.intervals,
            on_reading=self.heating.on_reading,
            on_failure=self.heating.on_failure,
        )

    async def _housekeeping(self) -> None:
        assert self._stop is not None
        while not self._stop.is_set():
            await _wait(self._stop, 30.0)
            if self.heating and self.heating.consumption:
                self.heating.consumption.persist()

    # ---------------------------------------------------------------- views
    def device_info(self) -> dict:
        info: dict = {
            "manufacturer": "Viessmann",
            "device_id": self.device_id,
            "model": None,
            "family": None,
            "protocol": None,
            "identified": self.profile is not None,
            "note": self.phase_detail,
        }
        if self.profile and self.heating:
            p = self.profile.profile
            info.update(
                model=p.name, family=p.family, protocol=p.protocol,
                description=p.description, verification=p.verification,
            )
            for key in ("device_id_ext", "system_scheme", "system_type", "controller_clock"):
                if key in self.profile.by_name():
                    v = self.heating.cache.view(key)
                    if v["available"]:
                        info[key] = v["value"]
        return info

    def connection(self) -> dict:
        snap = self.client.snapshot()
        return {
            "connected": snap["connected"],
            "last_successful_read": snap["last_successful_read"],
            "last_error": snap["last_error"],
            "last_error_at": snap["last_error_at"],
        }

    def snapshot(self) -> dict:
        data: dict = {"phase": self.phase, "connection": self.connection()}
        if self.heating:
            data.update(values=self.heating.values(), burner=self.heating.burner())
        return data


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        pass


__all__ = ["Gateway", "Transport"]
