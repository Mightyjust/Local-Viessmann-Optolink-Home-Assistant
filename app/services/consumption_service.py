"""Persistent, calculated oil consumption from the cumulative burner runtime counter.

* Litres = runtime hours x configured oil flow (l/h). The flow is NEVER assumed: without
  configuration only runtime and starts are reported, no litres.
* The controller's own cumulative counter is used, so downtime of the Pi or the link is
  caught up on the next successful read (no double counting: only deltas are added).
* Counter resets / overflow / implausible jumps are detected and never produce negative
  or inflated values.
* All values are estimates and are labelled as calculated.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("consumption")

U32 = 2**32
RETENTION_DAYS = 400


class ConsumptionService:
    def __init__(
        self,
        state_file: Path,
        *,
        oil_flow_l_per_h: float | None = None,
        heating_value_kwh_per_l: float = 10.0,
        calibration_factor: float = 1.0,
        persist_interval_s: float = 60.0,
        clock=time.time,
    ):
        self._path = state_file
        self.flow = oil_flow_l_per_h
        self.heating_value = heating_value_kwh_per_l
        self.calibration = calibration_factor
        self._persist_interval = persist_interval_s
        self._clock = clock
        self._dirty = False
        self._last_persist = 0.0
        self.state: dict[str, Any] = self._load()

    # ------------------------------------------------------------ persistence
    @staticmethod
    def _empty(now: float) -> dict[str, Any]:
        return {
            "version": 1,
            "tracking_since": datetime.fromtimestamp(now).date().isoformat(),
            "runtime": {"baseline": None, "wall": None, "total_s": 0},
            "starts": {"baseline": None, "wall": None, "total": 0},
            "daily": {},
            "resets": 0,
            "anomalies": 0,
        }

    def _load(self) -> dict[str, Any]:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("version") == 1:
                return data
            log.warning("unknown consumption state version, starting fresh")
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            log.error("cannot read %s (%s); starting fresh", self._path, exc)
            try:
                os.replace(self._path, str(self._path) + ".corrupt")
            except OSError:
                pass
        return self._empty(self._clock())

    def persist(self, force: bool = False) -> None:
        now = self._clock()
        if not self._dirty:
            return
        if not force and now - self._last_persist < self._persist_interval:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.state, fh)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self._path)
            self._dirty = False
            self._last_persist = now
        except OSError as exc:
            log.error("cannot persist consumption state: %s", exc)

    # ---------------------------------------------------------------- updates
    def on_runtime(self, seconds: int) -> None:
        """New reading of the cumulative burner runtime counter (seconds)."""
        delta = self._delta(self.state["runtime"], seconds, plausible=True)
        if delta:
            self.state["runtime"]["total_s"] += delta
            self._add_daily("runtime_s", delta)
        self._dirty = True
        self.persist()

    def on_starts(self, starts: int) -> None:
        """New reading of the cumulative burner start counter."""
        delta = self._delta(self.state["starts"], starts, plausible=False)
        if delta:
            self.state["starts"]["total"] += delta
            self._add_daily("starts", delta)
        self._dirty = True
        self.persist()

    def _delta(self, track: dict, value: int, *, plausible: bool) -> int:
        now = self._clock()
        base, wall = track["baseline"], track["wall"]
        track["baseline"], track["wall"] = value, now
        if base is None:
            return 0                      # first reading: baseline only
        if value >= base:
            delta = value - base
        elif base > U32 - 7 * 86400 and value < 7 * 86400:
            delta = value + U32 - base    # 32-bit overflow
            log.info("counter overflow handled")
        else:
            self.state["resets"] += 1     # counter reset (e.g. controller replaced)
            log.warning("counter went backwards (%s -> %s): re-baselined", base, value)
            return 0
        if plausible and wall is not None:
            # the burner cannot have run longer than the wall-clock time since the last reading
            if delta > (now - wall) * 1.05 + 5:
                self.state["anomalies"] += 1
                log.warning("implausible runtime jump %ss in %.0fs: ignored", delta, now - wall)
                return 0
        return delta

    def _add_daily(self, key: str, amount: int) -> None:
        day = datetime.fromtimestamp(self._clock()).date().isoformat()
        d = self.state["daily"].setdefault(day, {"runtime_s": 0, "starts": 0})
        d[key] += amount
        if len(self.state["daily"]) > RETENTION_DAYS:
            for old in sorted(self.state["daily"])[:-RETENTION_DAYS]:
                del self.state["daily"][old]

    # ------------------------------------------------------------------ views
    @property
    def configured(self) -> bool:
        return self.flow is not None and self.flow > 0

    def _liters(self, seconds: float) -> float | None:
        if not self.configured:
            return None
        return round(seconds / 3600.0 * self.flow * self.calibration, 2)

    def _kwh(self, liters: float | None) -> float | None:
        return None if liters is None else round(liters * self.heating_value, 1)

    def _window(self, days: int) -> dict[str, Any]:
        today = datetime.fromtimestamp(self._clock()).date()
        secs = starts = 0
        for day, d in self.state["daily"].items():
            if (today - datetime.fromisoformat(day).date()).days < days:
                secs += d["runtime_s"]
                starts += d["starts"]
        lit = self._liters(secs)
        return {
            "runtime_s": secs,
            "runtime_h": round(secs / 3600, 2),
            "starts": starts,
            "liters": lit,
            "kwh": self._kwh(lit),
        }

    def snapshot(self) -> dict[str, Any]:
        total = self.state["runtime"]["total_s"]
        lit = self._liters(total)
        return {
            "calculated": True,
            "estimate": True,
            "basis": "Brennerlaufzeit-Zähler der Regelung x konfigurierter Öldurchsatz",
            "configured": self.configured,
            "oil_flow_l_per_h": self.flow,
            "heating_value_kwh_per_l": self.heating_value,
            "calibration_factor": self.calibration,
            "tracking_since": self.state["tracking_since"],
            "total": {
                "runtime_s": total,
                "runtime_h": round(total / 3600, 2),
                "starts": self.state["starts"]["total"],
                "liters": lit,
                "kwh": self._kwh(lit),
            },
            "today": self._window(1),
            "last_7_days": self._window(7),
            "last_30_days": self._window(30),
            "counter_resets": self.state["resets"],
            "ignored_anomalies": self.state["anomalies"],
            "note": None if self.configured else "Öldurchsatz nicht konfiguriert: es werden nur Laufzeit und Starts angezeigt.",
        }
