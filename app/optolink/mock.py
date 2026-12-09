"""Simulated Optolink device. Used by tests and by the demo mode (no heating required)."""
from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable

from .exceptions import TransportError
from .protocol import (
    ACK,
    ENQ,
    EOT,
    FUNC_READ,
    FUNC_WRITE,
    INIT_SEQUENCE,
    MSG_ERROR,
    MSG_RESPONSE,
    NACK,
    START,
    checksum,
)
from .transport import Transport

Memory = dict[int, bytes]


class MockTransport(Transport):
    """Speaks the 300 protocol on top of an in-memory address space.

    Failure injection (for tests): drop_next, corrupt_next, nack_next, unplug().
    `memory` may be a dict or a callable returning one (for the dynamic demo).
    """

    def __init__(self, memory: Memory | Callable[[], Memory]):
        self._memory_src = memory
        self._rx = bytearray()
        self._open = False
        self._await_init = False
        self._session = False
        self._lock = threading.Lock()
        self.unplugged = False
        self.drop_next = 0
        self.corrupt_next = 0
        self.nack_next = 0
        self.write_log: list[tuple[int, bytes]] = []
        self.requests: list[bytes] = []

    # ------------------------------------------------------------- helpers
    @property
    def memory(self) -> Memory:
        return self._memory_src() if callable(self._memory_src) else self._memory_src

    def unplug(self) -> None:
        self.unplugged = True
        self._open = False

    def replug(self) -> None:
        self.unplugged = False

    # ----------------------------------------------------------- Transport
    def open(self) -> None:
        if self.unplugged:
            raise TransportError("mock device unplugged")
        self._open = True
        self._rx.clear()
        self._session = False
        self._await_init = False

    def close(self) -> None:
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open and not self.unplugged

    def reset_input(self) -> None:
        with self._lock:
            self._rx.clear()

    def read(self, n: int, timeout: float) -> bytes:
        if self.unplugged:
            raise TransportError("mock device unplugged")
        with self._lock:
            out = bytes(self._rx[:n])
            del self._rx[:n]
        if not out:
            time.sleep(min(max(timeout, 0.0), 0.005))
        return out

    def write(self, data: bytes) -> None:
        if self.unplugged:
            raise TransportError("mock device unplugged")
        self.requests.append(bytes(data))
        if data == bytes([EOT]):
            self._session = False
            self._await_init = True
            self._push(bytes([ENQ]))
        elif data == INIT_SEQUENCE and self._await_init:
            self._await_init = False
            self._session = True
            self._push(bytes([ACK]))
        elif self._session and data and data[0] == START:
            self._handle_request(bytes(data))

    # ------------------------------------------------------------ internals
    def _push(self, data: bytes) -> None:
        with self._lock:
            self._rx += data

    def _handle_request(self, frame: bytes) -> None:
        if self.drop_next > 0:
            self.drop_next -= 1
            return
        if self.nack_next > 0:
            self.nack_next -= 1
            self._push(bytes([NACK]))
            return
        if len(frame) < 8 or checksum(frame[1:-1]) != frame[-1]:
            self._push(bytes([NACK]))
            return
        func, addr, n = frame[3] & 0x0F, (frame[4] << 8) | frame[5], frame[6]
        mem = self.memory
        if func == FUNC_READ:
            stored = mem.get(addr)
            if stored is None or len(stored) < n:
                self._push(bytes([ACK]) + self._frame(MSG_ERROR, func, addr, n, b""))
                return
            resp = self._frame(MSG_RESPONSE, func, addr, n, stored[:n])
        elif func == FUNC_WRITE:
            payload = frame[7:-1]
            if addr not in mem or len(mem[addr]) != len(payload):
                self._push(bytes([ACK]) + self._frame(MSG_ERROR, func, addr, n, b""))
                return
            mem[addr] = bytes(payload)
            self.write_log.append((addr, bytes(payload)))
            resp = self._frame(MSG_RESPONSE, func, addr, n, b"")
        else:
            self._push(bytes([ACK]) + self._frame(MSG_ERROR, func, addr, n, b""))
            return
        if self.corrupt_next > 0:
            self.corrupt_next -= 1
            resp = resp[:-1] + bytes([(resp[-1] + 1) & 0xFF])
        self._push(bytes([ACK]) + resp)

    @staticmethod
    def _frame(mtype: int, func: int, addr: int, n: int, data: bytes) -> bytes:
        body = bytes([5 + len(data), mtype, func, addr >> 8, addr & 0xFF, n]) + data
        return bytes([START]) + body + bytes([checksum(body)])


# ---------------------------------------------------------------- demo data
def _i16(value: float, scale: float = 0.1) -> bytes:
    return int(round(value / scale)).to_bytes(2, "little", signed=True)


def build_demo_memory(t: float = 0.0, runtime_s: int = 20_000_000, starts: int = 164_000) -> Memory:
    """Plausible, slowly changing values for development without a heater."""
    burner_on = (t // 240) % 2 == 1
    boiler = 58 + 8 * math.sin(t / 180.0)
    return {
        0x00F8: bytes([0x20, 0xC8, 0x05, 0x72]),
        0x7700: bytes([4]),
        0x7701: bytes([1]),
        0x5525: _i16(3.5 + 2 * math.sin(t / 900.0)),
        0x5527: _i16(3.0 + 2 * math.sin(t / 900.0)),
        0x0810: _i16(boiler),
        0x555A: _i16(62.0),
        0x3900: _i16(boiler - 4),
        0x0812: _i16(47.0 - 3 * math.sin(t / 400.0)),
        0x0816: _i16(70.0 if burner_on else 52.0),
        0x0886: int(runtime_s + t * (1 if burner_on else 0)).to_bytes(4, "little"),
        0x088A: int(starts + t // 480).to_bytes(4, "little"),
        0x55DE: bytes([0x1B if not burner_on else 0x0B]),
        0x55DD: bytes([0x3D]),
        0x7660: bytes([1]),
        0x7665: bytes([1]),
        0x6513: bytes([0]),
        0x6515: bytes([0]),
        0x0A82: bytes([0]),
        **{0x3000 + 8 * d: bytes.fromhex("ffff7bb0ffffffff") for d in range(7)},   # heating M2: 15:30-22:00
        **{0x2100 + 8 * d: bytes.fromhex("1340ffffffffffff") for d in range(7)},   # hot water: 02:30-08:00
        **{0x2200 + 8 * d: bytes.fromhex("1340ffffffffffff") for d in range(7)},   # circulation
        0x3302: bytes([0]), 0x3303: bytes([0]), 0x3330: bytes([0]), 0x3331: bytes([0]), 0x3535: bytes([2]),
        0x3309: bytes.fromhex("1970010104000000"), 0x3311: bytes.fromhex("1970010104000000"),
        0x3323: bytes([2]),
        0x3500: bytes([2]),
        0x3306: bytes([22]),
        0x3307: bytes([16]),
        0x6300: bytes([55]),
        0x37D3: bytes([12]),
        0x37D4: bytes([3]),
        0x088E: bytes.fromhex("2026120903191237"),
        0x08A7: (61380).to_bytes(2, "little"),
        0x7574: (0).to_bytes(4, "little"),
    }


class DemoDevice:
    """Dict-like memory source that evolves with wall-clock time (for demo mode)."""

    def __init__(self) -> None:
        self._t0 = time.monotonic()
        self._overrides: Memory = {}

    def __call__(self) -> Memory:
        mem = build_demo_memory(time.monotonic() - self._t0)
        mem.update(self._overrides)
        # writes land in overrides so that the read-back sees them
        return _OverrideView(mem, self._overrides)


class _OverrideView(dict):
    def __init__(self, base: Memory, overrides: Memory):
        super().__init__(base)
        self._ov = overrides

    def __setitem__(self, key: int, value: bytes) -> None:  # noqa: D401
        self._ov[key] = value
        super().__setitem__(key, value)
