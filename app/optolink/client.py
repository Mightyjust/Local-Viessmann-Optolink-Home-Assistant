"""Central Optolink communication manager.

All serial access happens in ONE worker thread that drains a priority queue, so no
two requests can ever overlap on the wire, no matter how many API calls, pollers or
websocket clients exist. The asyncio side only submits requests and awaits futures.

Responsibilities: serialisation, request timeouts, controlled retries (reads only,
never writes), session (re)initialisation, automatic reconnect with exponential
back-off, connection state, error statistics and the time of the last success.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import UTC, datetime

from . import protocol as p
from .exceptions import (
    DeviceError,
    NotConnectedError,
    OptolinkError,
    OptolinkTimeout,
    ProtocolError,
    TransportError,
    WriteNotAllowed,
)
from .transport import Transport

log = logging.getLogger("optolink")

PRIO_WRITE = 0
PRIO_HIGH = 1
PRIO_NORMAL = 5
PRIO_LOW = 9


@dataclass
class ClientConfig:
    response_timeout_s: float = 1.5
    init_timeout_s: float = 3.0
    retries: int = 2                  # additional attempts for READS only
    pause_s: float = 0.05             # pause between requests ("breathing")
    reconnect_min_s: float = 2.0
    reconnect_max_s: float = 60.0
    session_idle_reinit_s: float = 20.0
    reinit_after_failures: int = 3    # consecutive failed requests -> full reconnect
    queue_timeout_s: float = 20.0     # a request waiting longer is dropped
    allow_writes: bool = False        # hard gate; also set only if config enables writes


@dataclass
class Stats:
    requests: int = 0
    successes: int = 0
    timeouts: int = 0
    protocol_errors: int = 0
    device_errors: int = 0
    transport_errors: int = 0
    retries: int = 0
    reconnects: int = 0
    session_inits: int = 0
    consecutive_failures: int = 0
    last_error: str | None = None
    last_error_at: datetime | None = None
    last_success_at: datetime | None = None
    connected_since: datetime | None = None


@dataclass(order=True)
class _Item:
    priority: int
    seq: int
    req: _Request = field(compare=False)


@dataclass
class _Request:
    kind: str                      # "read" | "write"
    addr: int
    length: int
    data: bytes
    future: Future
    deadline: float


class OptolinkClient:
    def __init__(
        self,
        transport_factory: Callable[[], Transport],
        config: ClientConfig | None = None,
    ):
        self._factory = transport_factory
        self.cfg = config or ClientConfig()
        self._transport: Transport | None = None
        self._queue: queue.PriorityQueue[_Item] = queue.PriorityQueue()
        self._seq = itertools.count()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._connected = False
        self._session_ok = False
        self._last_comm = 0.0
        self._backoff = self.cfg.reconnect_min_s
        self._next_connect = 0.0
        self.stats = Stats()
        self._listeners: list[Callable[[bool], None]] = []

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="optolink", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the worker, release the serial port (device gets EOT to resync)."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._disconnect(send_eot=True, notify=False)
        self._fail_pending(NotConnectedError("client stopped"))

    @property
    def connected(self) -> bool:
        return self._connected

    def add_state_listener(self, fn: Callable[[bool], None]) -> None:
        """fn(connected) is called from the worker thread on state changes."""
        self._listeners.append(fn)

    def snapshot(self) -> dict:
        s = self.stats
        return {
            "connected": self._connected,
            "connected_since": _iso(s.connected_since),
            "last_successful_read": _iso(s.last_success_at),
            "last_error": s.last_error,
            "last_error_at": _iso(s.last_error_at),
            "queue_depth": self._queue.qsize(),
            "consecutive_failures": s.consecutive_failures,
            "requests": s.requests,
            "successes": s.successes,
            "timeouts": s.timeouts,
            "protocol_errors": s.protocol_errors,
            "device_errors": s.device_errors,
            "transport_errors": s.transport_errors,
            "retries": s.retries,
            "reconnects": s.reconnects,
            "session_inits": s.session_inits,
            "writes_allowed": self.cfg.allow_writes,
        }

    # ----------------------------------------------------------- public API
    def submit_read(self, addr: int, length: int, priority: int = PRIO_NORMAL) -> Future:
        return self._submit("read", addr, length, b"", priority)

    def submit_write(self, addr: int, data: bytes) -> Future:
        if not self.cfg.allow_writes:
            f: Future = Future()
            f.set_exception(WriteNotAllowed("writes are disabled"))
            return f
        return self._submit("write", addr, len(data), bytes(data), PRIO_WRITE)

    async def read(self, addr: int, length: int, priority: int = PRIO_NORMAL) -> bytes:
        return await asyncio.wrap_future(self.submit_read(addr, length, priority))

    async def write(self, addr: int, data: bytes) -> None:
        await asyncio.wrap_future(self.submit_write(addr, data))

    # ------------------------------------------------------------- internals
    def _submit(self, kind: str, addr: int, length: int, data: bytes, prio: int) -> Future:
        fut: Future = Future()
        if self._stop.is_set() or not (self._thread and self._thread.is_alive()):
            fut.set_exception(NotConnectedError("client not running"))
            return fut
        req = _Request(kind, addr, length, data, fut, time.monotonic() + self.cfg.queue_timeout_s)
        self._queue.put(_Item(prio, next(self._seq), req))
        return fut

    def _fail_pending(self, exc: Exception) -> None:
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return
            if not item.req.future.done():
                item.req.future.set_exception(exc)

    def _run(self) -> None:
        log.info("optolink worker started")
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.25)
            except queue.Empty:
                self._maintain()
                continue
            req = item.req
            if req.future.done():
                continue
            if time.monotonic() > req.deadline:
                req.future.set_exception(OptolinkTimeout("request expired in queue"))
                continue
            try:
                result = self._execute(req)
            except Exception as exc:  # noqa: BLE001 - delivered to the caller
                if not req.future.done():
                    req.future.set_exception(exc)
            else:
                if not req.future.done():
                    req.future.set_result(result)
            self._stop.wait(self.cfg.pause_s)
        log.info("optolink worker stopped")

    def _maintain(self) -> None:
        """Idle housekeeping: keep trying to (re)connect so the state is up to date."""
        if not self._connected and time.monotonic() >= self._next_connect:
            try:
                self._connect()
            except OptolinkError:
                pass

    # -- connection ---------------------------------------------------------
    def _connect(self) -> None:
        if time.monotonic() < self._next_connect:
            raise NotConnectedError("reconnect back-off active")
        self._disconnect(send_eot=False, notify=False)
        try:
            tr = self._factory()
            tr.open()
            self._transport = tr
            self._init_session()
        except OptolinkError as exc:
            self._disconnect(send_eot=False, notify=False)
            self._note_error(exc)
            self._next_connect = time.monotonic() + self._backoff
            log.warning("connect failed (%s); retry in %.0fs", exc, self._backoff)
            self._backoff = min(self._backoff * 2, self.cfg.reconnect_max_s)
            raise NotConnectedError(str(exc)) from exc
        self._backoff = self.cfg.reconnect_min_s
        self.stats.reconnects += 1
        self.stats.connected_since = datetime.now(UTC)
        self._set_connected(True)

    def _disconnect(self, *, send_eot: bool, notify: bool) -> None:
        tr, self._transport = self._transport, None
        self._session_ok = False
        if tr is not None:
            try:
                if send_eot and tr.is_open:
                    tr.write(bytes([p.EOT]))  # return the device to idle / free the line
            except Exception:  # noqa: BLE001
                pass
            tr.close()
        if notify:
            self._set_connected(False)
        else:
            self._connected = False

    def _set_connected(self, value: bool) -> None:
        if value == self._connected:
            return
        self._connected = value
        log.info("optolink %s", "connected" if value else "disconnected")
        for fn in list(self._listeners):
            try:
                fn(value)
            except Exception:  # noqa: BLE001
                log.exception("state listener failed")

    def _init_session(self) -> None:
        tr = self._transport
        assert tr is not None
        self.stats.session_inits += 1
        tr.reset_input()
        tr.write(bytes([p.EOT]))
        self._wait_for(p.ENQ)
        tr.reset_input()
        tr.write(p.INIT_SEQUENCE)
        self._wait_for(p.ACK)
        self._session_ok = True
        self._last_comm = time.monotonic()

    def _wait_for(self, value: int) -> None:
        tr = self._transport
        assert tr is not None
        deadline = time.monotonic() + self.cfg.init_timeout_s
        while time.monotonic() < deadline:
            chunk = tr.read(1, 0.1)
            if chunk and chunk[0] == value:
                return
        raise OptolinkTimeout(f"no 0x{value:02x} during session init")

    # -- request execution --------------------------------------------------
    def _execute(self, req: _Request):
        if not self._connected:
            self._connect()  # raises NotConnectedError during back-off
        attempts = 1 + (self.cfg.retries if req.kind == "read" else 0)
        last_exc: Exception | None = None
        self.stats.requests += 1
        for attempt in range(attempts):
            if attempt:
                self.stats.retries += 1
                self._stop.wait(0.2)
            try:
                if not self._session_ok or (
                    time.monotonic() - self._last_comm > self.cfg.session_idle_reinit_s
                ):
                    self._init_session()
                data = self._exchange(req)
            except DeviceError as exc:
                # The device answered: it just does not know this address. Not a link fault.
                self.stats.device_errors += 1
                self._after_success()
                self._note_error(exc, count_link=False)
                raise
            except TransportError as exc:
                self.stats.transport_errors += 1
                self._note_error(exc)
                self._disconnect(send_eot=False, notify=True)
                self._next_connect = time.monotonic() + self._backoff
                raise NotConnectedError(str(exc)) from exc
            except (OptolinkTimeout, ProtocolError) as exc:
                if isinstance(exc, OptolinkTimeout):
                    self.stats.timeouts += 1
                else:
                    self.stats.protocol_errors += 1
                self._session_ok = False
                last_exc = exc
                self._note_error(exc)
                continue
            self._after_success()
            return data
        self.stats.consecutive_failures += 1
        if self.stats.consecutive_failures >= self.cfg.reinit_after_failures:
            log.warning("%d consecutive failures: full reconnect", self.stats.consecutive_failures)
            self._disconnect(send_eot=True, notify=True)
            self._next_connect = time.monotonic() + self._backoff
        assert last_exc is not None
        raise last_exc

    def _exchange(self, req: _Request) -> bytes:
        tr = self._transport
        assert tr is not None
        if req.kind == "read":
            frame, func = p.build_read_request(req.addr, req.length), p.FUNC_READ
        else:
            frame, func = p.build_write_request(req.addr, req.data), p.FUNC_WRITE
        tr.reset_input()
        tr.write(frame)
        first = tr.read_exact(1, self.cfg.response_timeout_s)[0]
        if first == p.NACK:
            raise DeviceError("device sent NACK")
        if first != p.ACK:
            raise ProtocolError(f"expected ACK, got 0x{first:02x}")
        head = tr.read_exact(2, self.cfg.response_timeout_s)
        rest = tr.read_exact(head[1] + 1, self.cfg.response_timeout_s)
        resp = p.decode_response(head + rest, func=func, addr=req.addr, length=req.length)
        return resp.data

    def _after_success(self) -> None:
        self._last_comm = time.monotonic()
        self.stats.successes += 1
        self.stats.consecutive_failures = 0
        self.stats.last_success_at = datetime.now(UTC)

    def _note_error(self, exc: Exception, *, count_link: bool = True) -> None:
        self.stats.last_error = f"{type(exc).__name__}: {exc}"
        self.stats.last_error_at = datetime.now(UTC)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None
