"""Raw bytes <-> engineering values, driven by the datapoint definition."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..devices.profile import INT_TYPES, Datapoint
from .exceptions import ProtocolError, ValidationError


def _bcd(b: int) -> int:
    hi, lo = b >> 4, b & 0x0F
    if hi > 9 or lo > 9:
        raise ProtocolError(f"invalid BCD byte 0x{b:02x}")
    return hi * 10 + lo


def _slot_time(b: int) -> str:
    """Schedule byte: hours * 8 + minutes / 10 (0xFF = unused)."""
    h, m = b >> 3, (b & 7) * 10
    if h > 24 or m > 50 or (h == 24 and m):
        raise ProtocolError(f"invalid schedule time byte 0x{b:02x}")
    return f"{h:02d}:{m:02d}"


def decode_schedule(raw: bytes) -> list[dict[str, str]]:
    """Four on/off pairs; unused pairs are 0xFF. Returns only the used ones."""
    out = []
    for i in range(0, 8, 2):
        on, off = raw[i], raw[i + 1]
        if on == 0xFF and off == 0xFF:
            continue
        if on == 0xFF or off == 0xFF:
            raise ProtocolError(f"incomplete schedule slot {raw.hex()}")
        out.append({"on": _slot_time(on), "off": _slot_time(off)})
    return out


def decode(dp: Datapoint, raw: bytes) -> Any:
    if len(raw) != dp.length:
        raise ProtocolError(f"{dp.name}: expected {dp.length} bytes, got {len(raw)}")
    if dp.type in INT_TYPES:
        _, signed = INT_TYPES[dp.type]
        value = int.from_bytes(raw, "little", signed=signed)
        if dp.scale != 1.0:
            return round(value * dp.scale, 4)
        return value
    if dp.type == "bool":
        return raw[0] != 0
    if dp.type == "hex":
        return raw.hex().upper()
    if dp.type == "schedule":
        return decode_schedule(raw)
    if dp.type == "clock":
        # BCD: century, year, month, day, weekday, hour, minute, second
        year = _bcd(raw[0]) * 100 + _bcd(raw[1])
        try:
            return datetime(
                year, _bcd(raw[2]), _bcd(raw[3]), _bcd(raw[5]), _bcd(raw[6]), _bcd(raw[7])
            ).isoformat()
        except ValueError as exc:
            raise ProtocolError(f"{dp.name}: invalid clock value {raw.hex()}") from exc
    return raw.hex()


def in_range(dp: Datapoint, value: Any) -> bool:
    """Plausibility check; non-numeric values are always accepted."""
    if dp.range is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return True
    return dp.range[0] <= value <= dp.range[1]


def encode(dp: Datapoint, value: float) -> bytes:
    """Encode a value for writing. Validates against the datapoint's write limits."""
    if dp.write is None:
        raise ValidationError(f"{dp.name} has no write definition")
    if dp.type not in INT_TYPES:
        raise ValidationError(f"{dp.name}: type {dp.type} cannot be written")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError("value must be a number")
    w = dp.write
    if not (w.min <= value <= w.max):
        raise ValidationError(f"{dp.name}: {value} outside {w.min}..{w.max}")
    if w.step:
        steps = (value - w.min) / w.step
        if abs(steps - round(steps)) > 1e-6:
            raise ValidationError(f"{dp.name}: {value} is not a multiple of {w.step}")
    raw_value = round(value / dp.scale)
    size, signed = INT_TYPES[dp.type]
    try:
        return int(raw_value).to_bytes(size, "little", signed=signed)
    except OverflowError as exc:
        raise ValidationError(f"{dp.name}: value does not fit {dp.type}") from exc
