"""Optolink "300" (VS2) telegram handling. Pure functions, no I/O.

Frame layout (all values verified against the real device with read requests):

    request : 41 LEN 00 FUNC AH AL N [DATA...] CRC
    response: 06 41 LEN 01 FUNC AH AL N [DATA...] CRC      (06 = ACK, sent by the device)

LEN counts the bytes between LEN and CRC (type, function, address, N, data).
CRC is the sum of all bytes from LEN to the last data byte, modulo 256.
"""
from __future__ import annotations

from dataclasses import dataclass

from .exceptions import DeviceError, ProtocolError

EOT = 0x04
ENQ = 0x05
ACK = 0x06
NACK = 0x15
START = 0x41
INIT_SEQUENCE = bytes([0x16, 0x00, 0x00])

MSG_REQUEST = 0x00
MSG_RESPONSE = 0x01
MSG_ERROR = 0x03

FUNC_READ = 0x01
FUNC_WRITE = 0x02


def checksum(body: bytes) -> int:
    """Checksum over LEN..last data byte."""
    return sum(body) & 0xFF


def _build(func: int, addr: int, n: int, data: bytes) -> bytes:
    if not 0 <= addr <= 0xFFFF:
        raise ValueError("address out of range")
    if not 0 <= n <= 0xFF:
        raise ValueError("length out of range")
    body = bytes([5 + len(data), MSG_REQUEST, func, addr >> 8, addr & 0xFF, n]) + data
    return bytes([START]) + body + bytes([checksum(body)])


def build_read_request(addr: int, length: int) -> bytes:
    """Virtual read request. This is the only request used for polling."""
    if not 1 <= length <= 0x20:
        raise ValueError("read length must be 1..32")
    return _build(FUNC_READ, addr, length, b"")


def build_write_request(addr: int, data: bytes) -> bytes:
    """Virtual write request. Only called by OptolinkClient.write(), which is gated."""
    if not 1 <= len(data) <= 0x20:
        raise ValueError("write length must be 1..32")
    return _build(FUNC_WRITE, addr, len(data), bytes(data))


@dataclass(frozen=True)
class Response:
    func: int
    addr: int
    data: bytes


def decode_response(frame: bytes, *, func: int, addr: int, length: int) -> Response:
    """Validate a response frame (starting with 0x41, without the leading ACK)."""
    if len(frame) < 4 or frame[0] != START:
        raise ProtocolError("missing start byte 0x41")
    plen = frame[1]
    if len(frame) != plen + 3:
        raise ProtocolError(f"length mismatch: LEN={plen}, frame has {len(frame)} bytes")
    if checksum(frame[1:-1]) != frame[-1]:
        raise ProtocolError("checksum mismatch")
    mtype = frame[2]
    if mtype == MSG_ERROR:
        raise DeviceError(f"device error telegram: {frame.hex(' ')}")
    if mtype != MSG_RESPONSE or plen < 5:
        raise ProtocolError(f"unexpected message type 0x{mtype:02x}")
    rfunc = frame[3] & 0x0F
    raddr = (frame[4] << 8) | frame[5]
    n = frame[6]
    data = bytes(frame[7:-1])
    if rfunc != func or raddr != addr:
        raise ProtocolError(
            f"response does not match request (func 0x{rfunc:02x}, addr 0x{raddr:04x})"
        )
    if func == FUNC_READ and (n != length or len(data) != length):
        raise ProtocolError(f"expected {length} data bytes, got {len(data)}")
    return Response(rfunc, raddr, data)
