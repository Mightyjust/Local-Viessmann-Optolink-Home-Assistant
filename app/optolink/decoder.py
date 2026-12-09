"""Raw bytes <-> engineering values, driven by the datapoint definition."""
from __future__ import annotations

from datetime import date, datetime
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
    if dp.type == "date":
        try:
            return date(_bcd(raw[0]) * 100 + _bcd(raw[1]), _bcd(raw[2]), _bcd(raw[3])).isoformat()
        except ValueError as exc:
            raise ProtocolError(f"{dp.name}: invalid date {raw.hex()}") from exc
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


def _parse_time(text: Any) -> int:
    """'HH:MM' -> minutes; only multiples of 10 minutes between 00:00 and 24:00 are representable."""
    if not isinstance(text, str) or len(text) != 5 or text[2] != ":" or not (text[:2] + text[3:]).isdigit():
        raise ValidationError(f"time must look like HH:MM, got {text!r}")
    minutes = int(text[:2]) * 60 + int(text[3:])
    if int(text[3:]) % 10 or minutes > 24 * 60 or int(text[3:]) > 59:
        raise ValidationError(f"{text}: only 10-minute steps from 00:00 to 24:00 are possible")
    return minutes


def encode_schedule(slots: Any) -> bytes:
    """Up to four non-overlapping on/off slots in ascending order -> 8 bytes (0xFF = unused)."""
    if not isinstance(slots, list) or len(slots) > 4:
        raise ValidationError("a schedule needs a list of at most 4 slots")
    out = bytearray(b"\xff" * 8)
    previous_off = -1
    for i, slot in enumerate(slots):
        if not isinstance(slot, dict) or set(slot) != {"on", "off"}:
            raise ValidationError("each slot needs exactly 'on' and 'off'")
        on, off = _parse_time(slot["on"]), _parse_time(slot["off"])
        if on >= off:
            raise ValidationError(f"slot {slot['on']}-{slot['off']}: 'on' must be before 'off'")
        if on < previous_off:
            raise ValidationError("slots must be in ascending order and must not overlap")
        previous_off = off
        out[2 * i] = (on // 60) * 8 + (on % 60) // 10
        out[2 * i + 1] = (off // 60) * 8 + (off % 60) // 10
    return bytes(out)


HOLIDAY_UNSET = "1970-01-01"


def _to_bcd(n: int) -> int:
    return (n // 10) << 4 | n % 10


def encode_date(value: Any) -> bytes:
    """'YYYY-MM-DD' -> century, year, month, day, weekday (Mon=1), 00 00 00. 1970-01-01 clears the date."""
    if not isinstance(value, str):
        raise ValidationError("a date must look like YYYY-MM-DD")
    try:
        d = date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(f"{value!r} is not a valid date (YYYY-MM-DD)") from exc
    if value != HOLIDAY_UNSET and not (2000 <= d.year <= 2099):
        raise ValidationError("year must be between 2000 and 2099")
    return bytes([_to_bcd(d.year // 100), _to_bcd(d.year % 100), _to_bcd(d.month), _to_bcd(d.day), d.isoweekday(), 0, 0, 0])


def encode(dp: Datapoint, value: Any) -> bytes:
    """Encode a value for writing. Validates against the datapoint's write limits."""
    if dp.write is None:
        raise ValidationError(f"{dp.name} has no write definition")
    if dp.type == "schedule":
        return encode_schedule(value)
    if dp.type == "date":
        return encode_date(value)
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
