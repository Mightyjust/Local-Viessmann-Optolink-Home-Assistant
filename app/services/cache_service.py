"""Value cache with freshness tracking, plus a small in-memory history for charts."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..devices.profile import Datapoint, Profile


@dataclass
class Entry:
    value: Any = None
    raw: str | None = None
    ts: datetime | None = None          # time of last successful read (UTC)
    mono: float | None = None
    ok: bool = False                    # last attempt succeeded and value is plausible
    error: str | None = None
    attempts: int = 0


class ValueCache:
    """REST/WebSocket read from here; only the poller talks to the heating.

    Every value carries: timestamp, validity (last attempt ok), freshness (stale flag),
    availability (ever read) and an error text. Old values are never presented as current.
    """

    def __init__(
        self,
        profile: Profile,
        *,
        interval_overrides: dict[str, float] | None = None,
        stale_factor: float = 3.0,
        stale_min_s: float = 15.0,
        clock=time.monotonic,
    ):
        self.profile = profile
        self._dps = profile.by_name()
        self._overrides = interval_overrides or {}
        self._stale_factor = stale_factor
        self._stale_min = stale_min_s
        self._clock = clock
        self._entries: dict[str, Entry] = {d.name: Entry() for d in profile.datapoints}

    # ---------------------------------------------------------------- updates
    def update(self, name: str, value: Any, raw: bytes) -> bool:
        """Store a good reading. Returns True if the value changed."""
        e = self._entries[name]
        changed = (not e.ok) or e.value != value
        e.value, e.raw = value, raw.hex()
        e.ts, e.mono = datetime.now(UTC), self._clock()
        e.ok, e.error = True, None
        e.attempts += 1
        return changed

    def fail(self, name: str, error: str, *, keep_value: bool = True) -> bool:
        """Record a failed attempt. Returns True if the validity state changed."""
        e = self._entries[name]
        was_ok = e.ok
        e.ok, e.error = False, error
        e.attempts += 1
        if not keep_value:
            e.value = None
        return was_ok

    # ------------------------------------------------------------------ reads
    def entry(self, name: str) -> Entry:
        return self._entries[name]

    def age(self, name: str) -> float | None:
        e = self._entries[name]
        return None if e.mono is None else self._clock() - e.mono

    def is_fresh(self, name: str) -> bool:
        e = self._entries[name]
        return e.ok and not self._stale(self._dps[name], e)

    def _stale(self, dp: Datapoint, e: Entry) -> bool:
        if e.mono is None:
            return False
        interval = self.profile.interval(dp, self._overrides)
        if interval <= 0:          # read once at startup: constant data
            return False
        return (self._clock() - e.mono) > max(self._stale_min, self._stale_factor * interval)

    def view(self, name: str) -> dict:
        dp, e = self._dps[name], self._entries[name]
        available = dp.enabled and e.mono is not None
        out: dict[str, Any] = {
            "name": dp.name,
            "label": dp.label,
            "value": e.value if available else None,
            "unit": dp.unit or None,
            "available": available,
            "valid": e.ok,
            "stale": self._stale(dp, e) if available else False,
            "timestamp": e.ts.isoformat(timespec="seconds") if e.ts else None,
            "age_s": round(self._clock() - e.mono, 1) if e.mono is not None else None,
            "error": e.error,
            "status": dp.status,
        }
        if dp.enum is not None and available and isinstance(e.value, int):
            out["value_label"] = dp.enum.get(e.value)
            out["label_verified"] = dp.enum_verified
        return out

    def views(self, *, diagnostic: bool = False) -> dict[str, dict]:
        return {
            d.name: self.view(d.name)
            for d in self.profile.active()
            if diagnostic or d.expose == "value"
        }

    def invalidate_all(self, error: str) -> None:
        """Link lost: mark everything invalid (values stay visible but flagged)."""
        for e in self._entries.values():
            if e.mono is not None:
                e.ok, e.error = False, error


class History:
    """Ring buffers of (epoch, value) for the dashboard charts. Not persisted (HA keeps long-term data)."""

    def __init__(self, sample_interval_s: float = 60.0, retention_h: float = 24.0):
        self._interval = sample_interval_s
        self._maxlen = max(10, int(retention_h * 3600 / max(sample_interval_s, 1)))
        self._series: dict[str, deque[tuple[float, float]]] = {}
        self._last: dict[str, tuple[float, float]] = {}

    def record(self, name: str, value: float | bool, now: float | None = None) -> None:
        ts = now if now is not None else time.time()
        v = float(value)
        last = self._last.get(name)
        if last and last[1] == v and ts - last[0] < self._interval:
            return
        if last and ts - last[0] < 1.0:
            return
        self._last[name] = (ts, v)
        self._series.setdefault(name, deque(maxlen=self._maxlen)).append((ts, v))

    def series(self, name: str, since_s: float | None = None) -> list[list[float]]:
        data = self._series.get(name, ())
        if since_s is not None:
            cutoff = time.time() - since_s
            data = [p for p in data if p[0] >= cutoff]
        return [[round(t, 1), v] for t, v in data]

    def names(self) -> list[str]:
        return sorted(self._series)
