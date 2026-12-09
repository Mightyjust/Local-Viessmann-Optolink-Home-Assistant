#!/usr/bin/env python3
"""Read-only Optolink probe (Phase 3 of the Viessmann Local Heating Assistant).

Purpose: detect the Optolink protocol (KW/VS1 or 300/VS2), read the device
identification and a small list of explicitly given datapoint addresses.

SAFETY: this tool is read-only by construction. The only request frames it can
build are the "virtual read" frames (KW function 0xF7, 300 function 0x01).
No write function code (KW 0xF4, 300 0x02) exists in this file. There is no
address scan: only addresses passed with --read are requested.

Protocol facts (4800 baud, 8 data bits, even parity, 2 stop bits) are taken
from the public openv documentation and the behaviour of the open source
projects optolink-splitter and vcontrold; the code in this file is original.
"""
from __future__ import annotations

import argparse
import sys
import time

import serial

DEFAULT_PORT = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"
EOT, ENQ, ACK, STX = 0x04, 0x05, 0x06, 0x01
KW_READ = 0xF7      # the only KW request function used here
P300_READ = 0x01    # the only 300 request function used here


def hexs(b: bytes) -> str:
    return " ".join(f"{x:02x}" for x in b)


class Link:
    def __init__(self, port: str, verbose: bool = True):
        self.ser = serial.Serial(port, baudrate=4800, bytesize=8, parity="E",
                                 stopbits=2, timeout=0)
        self.verbose = verbose

    def close(self) -> None:
        try:
            self.ser.write(bytes([EOT]))  # return device to idle / re-sync
        finally:
            self.ser.close()

    def tx(self, data: bytes) -> None:
        if self.verbose:
            print(f"  TX {hexs(data)}")
        self.ser.reset_input_buffer()
        self.ser.write(data)

    def rx_until(self, n: int, timeout: float) -> bytes:
        buf = bytearray()
        end = time.monotonic() + timeout
        while time.monotonic() < end and len(buf) < n:
            chunk = self.ser.read_all()
            if chunk:
                buf += chunk
            else:
                time.sleep(0.005)
        if self.verbose:
            print(f"  RX {hexs(buf) if buf else '(nothing)'}")
        return bytes(buf)

    def wait_byte(self, value: int, timeout: float) -> bool:
        end = time.monotonic() + timeout
        seen = bytearray()
        while time.monotonic() < end:
            chunk = self.ser.read_all()
            if chunk:
                seen += chunk
                if value in chunk:
                    if self.verbose:
                        print(f"  RX {hexs(seen)}")
                    return True
            time.sleep(0.01)
        if self.verbose:
            print(f"  RX {hexs(seen) if seen else '(nothing)'} (expected {value:02x})")
        return False


# ---------------------------------------------------------------- KW (VS1)
def kw_init(link: Link) -> bool:
    link.tx(bytes([EOT]))
    return link.wait_byte(ENQ, 3.0)


def kw_read(link: Link, addr: int, length: int, first: bool) -> bytes | None:
    frame = bytes([KW_READ, addr >> 8, addr & 0xFF, length])
    if first:
        frame = bytes([STX]) + frame
    link.tx(frame)
    data = link.rx_until(length, 2.0)
    return data if len(data) == length else None


# ------------------------------------------------------------- 300 (VS2)
def crc300(frame: bytes) -> int:
    return sum(frame[1:]) & 0xFF


def p300_init(link: Link) -> bool:
    link.tx(bytes([EOT]))
    if not link.wait_byte(ENQ, 3.0):
        return False
    link.tx(bytes([0x16, 0x00, 0x00]))
    return link.wait_byte(ACK, 3.0)


def p300_read(link: Link, addr: int, length: int) -> bytes | None:
    body = bytes([0x41, 0x05, 0x00, P300_READ, addr >> 8, addr & 0xFF, length])
    link.tx(body + bytes([crc300(body)]))
    resp = link.rx_until(1 + 8 + length, 2.5)  # ACK + 41 len 01 01 aa aa ll data crc
    if len(resp) < 1 + 8 + length or resp[0] != ACK or resp[1] != 0x41:
        return None
    msg = resp[1:]
    if msg[2] != 0x01 or msg[3] != P300_READ:      # 0x01 = response message
        return None
    if crc300(msg[:-1]) != msg[-1]:
        print("  CRC error")
        return None
    return bytes(msg[7:7 + length])


# --------------------------------------------------------------------- main
def parse_addr(s: str) -> tuple[int, int]:
    """'0x00f8:2' -> (0x00f8, 2)"""
    a, _, n = s.partition(":")
    return int(a, 16), int(n or "2")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--protocol", choices=["auto", "kw", "300"], default="auto")
    ap.add_argument("--read", action="append", default=[],
                    metavar="ADDR[:LEN]", help="hex address, e.g. 0x0800:2 (repeatable)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--repeat", type=int, default=1, help="number of read passes (stability test)")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between passes")
    args = ap.parse_args()

    link = Link(args.port, verbose=not args.quiet)
    proto = None
    try:
        if args.protocol in ("auto", "300"):
            print("Trying 300/VS2 init ...")
            if p300_init(link):
                proto = "300"
        if proto is None and args.protocol in ("auto", "kw"):
            print("Trying KW/VS1 init ...")
            time.sleep(0.5)
            if kw_init(link):
                proto = "kw"
        if proto is None:
            print("RESULT: no protocol answered")
            return 2
        print(f"RESULT: protocol = {proto}")

        first = True

        def read(addr: int, n: int) -> bytes | None:
            nonlocal first
            if proto == "300":
                return p300_read(link, addr, n)
            d = kw_read(link, addr, n, first)
            first = False
            return d

        reqs = [(0x00F8, 2)] + [parse_addr(r) for r in args.read]
        ok = fail = 0
        for p in range(args.repeat):
            for addr, n in reqs:
                print(f"[{time.strftime('%H:%M:%S')}] READ 0x{addr:04x} len {n}")
                data = read(addr, n)
                print(f"  -> {hexs(data) if data else 'FAILED'}")
                if data:
                    ok += 1
                else:
                    fail += 1
                time.sleep(0.2)
            if p + 1 < args.repeat:
                time.sleep(args.interval)
        print(f"SUMMARY: ok={ok} failed={fail}")
        return 0 if fail == 0 else 1
    finally:
        link.close()


if __name__ == "__main__":
    sys.exit(main())
