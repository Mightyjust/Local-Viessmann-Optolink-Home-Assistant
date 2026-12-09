"""Heating domain logic: derived burner state, API views and the guarded write path."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any

from ..devices.profile import Datapoint, Profile
from ..optolink import decoder
from ..optolink.client import PRIO_HIGH, OptolinkClient
from ..optolink.exceptions import OptolinkError, ValidationError, WriteNotAllowed
from .cache_service import History, ValueCache
from .consumption_service import ConsumptionService
from .websocket_service import EventHub

log = logging.getLogger("heating")


class WriteFailed(OptolinkError):
    """The device did not confirm the written value on read-back."""


class HeatingService:
    def __init__(
        self,
        *,
        profile: Profile,
        client: OptolinkClient,
        cache: ValueCache,
        history: History | None,
        consumption: ConsumptionService | None,
        hub: EventHub,
        writes_enabled: bool,
        write_min_interval_s: float,
        audit: logging.Logger,
        journal: logging.Logger | None = None,
    ):
        self.profile, self.client, self.cache = profile, client, cache
        self.history, self.consumption, self.hub = history, consumption, hub
        self.writes_enabled = writes_enabled
        self._write_min_interval = write_min_interval_s
        self._audit = audit
        self._journal = journal
        self.test_released: set[str] = set()      # temporarily released from the local config, not yet verified in the profile
        self._write_lock = asyncio.Lock()
        self._last_write = 0.0
        # derived burner state (from the runtime counter)
        self._rt_prev: tuple[int, float] | None = None
        self.burner_active: bool | None = None
        self.burner_since: float | None = None
        self.last_cycle_s: float | None = None
        self.burner_mono: float | None = None
        self.fault_active: bool | None = None

    # -------------------------------------------------------- poller callbacks
    def on_reading(self, dp: Datapoint, value: Any, raw: bytes) -> None:
        previous = self.cache.entry(dp.name).value if self.cache.entry(dp.name).ok else None
        had_value = self.cache.entry(dp.name).ok
        changed = self.cache.update(dp.name, value, raw)
        if changed and dp.expose == "value":
            self.hub.publish({"type": "value_changed", "name": dp.name, "value": value, "unit": dp.unit or None})
            if had_value and dp.name.startswith("operating_mode"):
                self.hub.publish({"type": "operating_mode_changed", "name": dp.name, "value": value})
            elif had_value and dp.kind == "setting" and dp.unit in ("°C", "K"):
                self.hub.publish({"type": "setpoint_changed", "name": dp.name, "value": value, "previous": previous})
        if changed and had_value and self._journal and dp.name != "controller_clock" and (
            (dp.kind == "status" and dp.type == "bool") or dp.kind == "setting" or dp.name == "fault_collective"
            or (dp.kind == "diagnostic" and dp.name not in ("burner_hours_alt", "oil_consumption_ctrl"))   # raw values: observe what they mean
        ):
            label = value
            if dp.enum and isinstance(value, (int, float)) and int(value) in dp.enum:
                label = f"{value} ({dp.enum[int(value)]})"
            self._journal.info("%s: %s -> %s", dp.name, previous, label)
        if self.history and dp.expose == "value" and dp.kind == "temperature":
            self.history.record(dp.name, value)
        if dp.name == "burner_runtime_s":
            self._on_runtime(int(value))
        elif dp.name == "burner_starts":
            if changed and had_value and self._journal and isinstance(previous, (int, float)):
                self._journal.info("burner_starts: %s -> %s (+%s)", int(previous), int(value), int(value) - int(previous))
            if self.consumption:
                self.consumption.on_starts(int(value))
        elif dp.name == "fault_collective":
            self._on_fault(bool(value))

    def on_failure(self, dp: Datapoint, error: str) -> None:
        was_ok = self.cache.fail(dp.name, error)
        if was_ok:
            log.warning("%s: %s", dp.name, error)

    def on_link_state(self, connected: bool) -> None:
        if connected:
            self.hub.publish({"type": "connection_restored"})
        else:
            self.cache.invalidate_all("connection to heating lost")
            self.hub.publish({"type": "connection_lost"})

    # ------------------------------------------------------------ derived state
    def _on_runtime(self, seconds: int) -> None:
        now = time.monotonic()
        if self.consumption:
            self.consumption.on_runtime(seconds)
        prev, self._rt_prev = self._rt_prev, (seconds, now)
        self.burner_mono = now
        if prev is None or seconds < prev[0]:
            return
        active = seconds > prev[0]
        if active != self.burner_active:
            was = self.burner_active
            self.burner_active = active
            if active:
                self.burner_since = now
                self.hub.publish({"type": "burner_started"})
                if self._journal and was is not None:
                    self._journal.info("burner: aus -> an")
            else:
                if self.burner_since is not None and was:
                    self.last_cycle_s = round(now - self.burner_since)
                self.burner_since = None
                self.hub.publish({"type": "burner_stopped", "last_cycle_s": self.last_cycle_s})
                if self._journal and was is not None:
                    self._journal.info("burner: an -> aus (Laufzeit %s s)", self.last_cycle_s)
            if self.history:
                self.history.record("burner_active", active, now=time.time())

    def _on_fault(self, active: bool) -> None:
        if self.fault_active is not None and active != self.fault_active:
            self.hub.publish({"type": "fault_detected" if active else "fault_cleared"})
        self.fault_active = active

    # ----------------------------------------------------------------- views
    def _v(self, name: str | None) -> dict | None:
        return self.cache.view(name) if name and name in self.profile.by_name() else None

    def values(self, *, diagnostic: bool = False) -> dict[str, dict]:
        out = self.cache.views(diagnostic=diagnostic)
        out["burner_active"] = self.burner_view()
        return out

    def temperatures(self) -> dict[str, dict]:
        return {
            d.name: self.cache.view(d.name)
            for d in self.profile.active()
            if d.kind == "temperature" and d.expose == "value"
        }

    def burner_view(self) -> dict:
        rt = self.cache.view("burner_runtime_s") if "burner_runtime_s" in self.profile.by_name() else None
        available = self.burner_active is not None and rt is not None and rt["available"]
        stale = bool(rt and (rt["stale"] or not rt["valid"]))
        return {
            "name": "burner_active",
            "label": "Brenner aktiv",
            "value": self.burner_active if available else None,
            "unit": None,
            "available": available,
            "valid": available and not stale,
            "stale": stale,
            "derived": True,
            "basis": "abgeleitet: Brennerlaufzeit-Zähler steigt zwischen zwei Abfragen",
            "timestamp": rt["timestamp"] if rt else None,
            "age_s": rt["age_s"] if rt else None,
            "error": None,
        }

    def burner(self) -> dict:
        runtime = self._v("burner_runtime_s")
        if runtime and runtime["available"] and runtime["value"] is not None:
            runtime["hours"] = round(runtime["value"] / 3600, 2)
        since = None
        if self.burner_since is not None and self.burner_active:
            since = round(time.monotonic() - self.burner_since)
        return {
            "active": self.burner_view(),
            "active_for_s": since,
            "last_cycle_s": self.last_cycle_s,
            "runtime": runtime,
            "starts": self._v("burner_starts"),
        }

    def circuits(self) -> dict[str, dict]:
        out = {}
        for cid, mapping in self.profile.circuits.items():
            entry: dict[str, Any] = {"id": cid, "label": mapping.get("label", cid)}
            for role, dp in mapping.items():
                if role != "label":
                    entry[role] = self._v(dp)
            out[cid] = entry
        return out

    def hot_water(self) -> dict:
        return {role: self._v(dp) for role, dp in self.profile.hot_water.items()}

    def schedules(self) -> dict:
        """Time programs as stored in the controller (read only). Days: Monday first."""
        keys = ("mo", "di", "mi", "do", "fr", "sa", "so")
        out: dict[str, dict] = {}
        for sid, names in self.profile.schedules.items():
            days = {}
            for key, name in zip(keys, names):
                v = self.cache.view(name)
                days[key] = {
                    "slots": v["value"] if v["available"] else None,
                    "valid": v["valid"], "stale": v["stale"], "status": v.get("status"),
                }
            known = [d["slots"] for d in days.values() if d["slots"] is not None]
            by_name = self.profile.by_name()
            released = all(by_name[n].write is not None and by_name[n].write.verified for n in names)
            out[sid] = {
                "writable": bool(self.writes_enabled and released),
                "label": {"m2_heating": "Heizung M2", "hot_water": "Warmwasser"}.get(sid, sid),
                "days": days,
                "uniform": bool(known) and len(known) == 7 and all(k == known[0] for k in known),
                "status": days["mo"]["status"],
            }
        return out

    def holidays(self) -> dict:
        """Holiday program per circuit. A date of 1970-01-01 means 'not set'."""
        from ..optolink.decoder import HOLIDAY_UNSET
        out = {}
        for cid, m in self.profile.holidays.items():
            a, b = self.cache.view(m["start"]), self.cache.view(m["end"])
            known = a["available"] and b["available"]
            start = a["value"] if a["available"] else None
            end = b["value"] if b["available"] else None
            out[cid] = {
                "label": self.profile.circuits.get(cid, {}).get("label", cid),
                "start": None if start in (None, HOLIDAY_UNSET) else start,
                "end": None if end in (None, HOLIDAY_UNSET) else end,
                "set": bool(known and (start != HOLIDAY_UNSET or end != HOLIDAY_UNSET)),
                "known": known,
                "valid": bool(a["valid"] and b["valid"]),
                "stale": bool(a["stale"] or b["stale"]),
                "status_raw": self.cache.view(m["status"])["value"] if m.get("status") else None,
            }
        return out

    def faults(self) -> dict:
        v = self._v("fault_collective")
        return {
            "active": v["value"] if v and v["available"] else None,
            "available": bool(v and v["available"]),
            "stale": bool(v and v["stale"]),
            "detail": v,
            "note": "Zeigt nur die Sammelstörung der Regelung; Fehlerhistorie wird (noch) nicht ausgelesen.",
        }

    def capabilities(self) -> dict:
        writable = []
        for d in self.profile.active():
            if d.write and d.type not in ("schedule", "date"):
                writable.append(
                    {
                        "name": d.name,
                        "label": d.label,
                        "unit": d.unit or None,
                        "min": d.write.min,
                        "max": d.write.max,
                        "step": d.write.step,
                        "verified": d.write.verified,
                        "writable_now": self.writes_enabled and d.write.verified,
                        "enum": d.enum,
                        "enum_verified": d.enum_verified,
                    }
                )
        return {
            "device_id": self.profile.profile.device_id,
            "family": self.profile.profile.family,
            "circuits": {cid: m.get("label", cid) for cid, m in self.profile.circuits.items()},
            "hot_water": bool(self.profile.hot_water),
            "consumption": bool(self.consumption),
            "consumption_litres_configured": bool(self.consumption and self.consumption.configured),
            "history": bool(self.history),
            "writes_enabled": self.writes_enabled,
            "writable_datapoints": writable,
            "events": [
                "value_changed", "burner_started", "burner_stopped", "operating_mode_changed",
                "setpoint_changed", "fault_detected", "fault_cleared", "connection_lost", "connection_restored",
            ],
        }

    def catalog(self) -> list[dict]:
        out = []
        for d in self.profile.datapoints:
            out.append(
                {
                    "name": d.name, "label": d.label, "address": f"0x{d.addr:04X}", "length": d.length,
                    "type": d.type, "scale": d.scale, "unit": d.unit or None, "group": d.group,
                    "kind": d.kind, "poll_s": self.profile.interval(d), "range": d.range,
                    "status": d.status, "source": d.source, "note": d.note, "enabled": d.enabled,
                    "writable": bool(d.write and d.write.verified and self.writes_enabled),
                    "write_candidate": d.write is not None,
                    "write_verified": bool(d.write and d.write.verified and d.name not in self.test_released),
                    "test_release": d.name in self.test_released,
                }
            )
        return out

    def status_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for d in self.profile.datapoints:
            counts[d.status] = counts.get(d.status, 0) + 1
        return counts

    # ------------------------------------------------------------ guarded write
    async def write(self, name: str, value: float, *, source: str = "api") -> dict:
        """Write one datapoint. Every precondition is checked; success only after read-back."""
        dp = self.profile.by_name().get(name)
        if dp is None or not dp.enabled:
            raise ValidationError(f"unknown datapoint {name}")
        if not self.writes_enabled:
            self._audit.warning("REJECTED %s=%s source=%s reason=writes_disabled", name, value, source)
            raise WriteNotAllowed("writes are disabled in the configuration")
        if dp.write is None or not dp.write.verified:
            self._audit.warning("REJECTED %s=%s source=%s reason=not_verified", name, value, source)
            raise WriteNotAllowed(f"{name} is not released for writing (profile)")
        if not self.client.connected or not self.cache.is_fresh(name):
            self._audit.warning("REJECTED %s=%s source=%s reason=link_or_stale", name, value, source)
            raise WriteNotAllowed("no fresh data / communication problem: write rejected")
        raw = decoder.encode(dp, value)                      # validates range and step
        async with self._write_lock:
            wait = self._write_min_interval - (time.monotonic() - self._last_write)
            if wait > 0:
                await asyncio.sleep(wait)
            previous = self.cache.entry(name).value
            self._audit.warning("WRITE %s: %s -> %s (raw %s) source=%s", name, previous, value, raw.hex(), source)
            self._last_write = time.monotonic()
            await self.client.write(dp.addr, raw)            # no retry, high priority
            await asyncio.sleep(0.3)
            back = await self.client.read(dp.addr, dp.length, PRIO_HIGH)
            confirmed = decoder.decode(dp, back)
            if back != raw:
                self._audit.error("READBACK MISMATCH %s: wrote %s read %s", name, raw.hex(), back.hex())
                self.cache.update(name, confirmed, back)
                raise WriteFailed(f"read-back mismatch for {name}: expected {value}, device reports {confirmed}")
            self.on_reading(dp, confirmed, back)
            self._audit.warning("CONFIRMED %s=%s", name, confirmed)
            return {
                "name": name,
                "previous": previous,
                "requested": value,
                "confirmed": confirmed,
                "verified": True,
                "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
            }
