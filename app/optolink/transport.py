"""Byte transports for the Optolink: a real serial port and the abstract base class."""
from __future__ import annotations

import abc
import time

from .exceptions import OptolinkTimeout, TransportError


class Transport(abc.ABC):
    """Minimal byte-oriented interface used by OptolinkClient (worker thread only)."""

    @abc.abstractmethod
    def open(self) -> None: ...

    @abc.abstractmethod
    def close(self) -> None: ...

    @property
    @abc.abstractmethod
    def is_open(self) -> bool: ...

    @abc.abstractmethod
    def write(self, data: bytes) -> None: ...

    @abc.abstractmethod
    def read(self, n: int, timeout: float) -> bytes:
        """Return up to n bytes; fewer (possibly none) after the timeout."""

    @abc.abstractmethod
    def reset_input(self) -> None: ...

    def read_exact(self, n: int, timeout: float) -> bytes:
        """Return exactly n bytes or raise OptolinkTimeout."""
        deadline = time.monotonic() + timeout
        buf = bytearray()
        while len(buf) < n:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OptolinkTimeout(f"expected {n} bytes, got {len(buf)}")
            buf += self.read(n - len(buf), remaining)
        return bytes(buf)


class SerialTransport(Transport):
    """Real serial port (4800 baud, 8E2) via pyserial."""

    def __init__(self, port: str, baudrate: int = 4800):
        self._port = port
        self._baudrate = baudrate
        self._ser = None

    def open(self) -> None:
        import serial  # imported lazily so the mock works without pyserial

        try:
            self._ser = serial.Serial(
                self._port,
                baudrate=self._baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_EVEN,
                stopbits=serial.STOPBITS_TWO,
                timeout=0.1,
                write_timeout=2.0,
                exclusive=True,
            )
        except (serial.SerialException, OSError) as exc:
            self._ser = None
            raise TransportError(f"cannot open {self._port}: {exc}") from exc

    def close(self) -> None:
        ser, self._ser = self._ser, None
        if ser is not None:
            try:
                ser.close()
            except Exception:  # noqa: BLE001 - closing must never raise
                pass

    @property
    def is_open(self) -> bool:
        return self._ser is not None and self._ser.is_open

    def write(self, data: bytes) -> None:
        if not self.is_open:
            raise TransportError("port not open")
        try:
            self._ser.write(data)
            self._ser.flush()
        except Exception as exc:  # serial.SerialException, OSError
            raise TransportError(f"write failed: {exc}") from exc

    def read(self, n: int, timeout: float) -> bytes:
        if not self.is_open:
            raise TransportError("port not open")
        try:
            self._ser.timeout = max(0.0, timeout)
            return self._ser.read(n)
        except Exception as exc:
            raise TransportError(f"read failed: {exc}") from exc

    def reset_input(self) -> None:
        if self.is_open:
            try:
                self._ser.reset_input_buffer()
            except Exception as exc:
                raise TransportError(f"reset failed: {exc}") from exc
