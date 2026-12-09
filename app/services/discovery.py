"""Announce the gateway on the local network (mDNS / Zeroconf) so Home Assistant can find it.

Only the address, port and version are announced, never the token or any heating data. Home Assistant still asks the
user for the token before anything is read. Failing to announce never stops the gateway.
"""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import socket
from pathlib import Path

from ..core.config import Settings

log = logging.getLogger("discovery")

SERVICE_TYPE = "_viessmann-local._tcp.local."


def gateway_id() -> str:
    """Stable, anonymous id of this gateway (a hash, the machine id itself is never published)."""
    try:
        raw = Path("/etc/machine-id").read_text().strip()
    except OSError:
        raw = socket.gethostname()
    return hashlib.sha256(("viessmann-local:" + raw).encode()).hexdigest()[:12]


def local_ipv4() -> list[str]:
    """Reachable IPv4 addresses of this host: no loopback, no link-local."""
    import ifaddr

    found: list[str] = []
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if not ip.is_IPv4:
                continue
            addr = ipaddress.ip_address(ip.ip)
            if addr.is_loopback or addr.is_link_local:
                continue
            found.append(str(addr))
    return found


class Discovery:
    def __init__(self, settings: Settings, version: str) -> None:
        self._settings = settings
        self._version = version
        self._zc = None
        self._info = None

    def _addresses(self) -> list[str]:
        host = self._settings.server.host
        if host in ("0.0.0.0", "::", ""):
            return local_ipv4()
        try:
            return [] if ipaddress.ip_address(host).is_loopback else [host]
        except ValueError:
            return []

    async def start(self) -> None:
        cfg = self._settings.discovery
        if not cfg.enabled:
            return
        if self._settings.optolink.transport == "mock":
            log.info("discovery: not announced in demo mode")
            return
        addresses = self._addresses()
        if not addresses:
            log.info("discovery: no network address to announce (server.host=%s)", self._settings.server.host)
            return
        try:
            from zeroconf import ServiceInfo
            from zeroconf.asyncio import AsyncZeroconf

            hostname = socket.gethostname().split(".")[0]
            name = cfg.name or f"Viessmann Local {hostname}"
            self._info = ServiceInfo(
                SERVICE_TYPE,
                f"{name}.{SERVICE_TYPE}",
                port=self._settings.server.port,
                addresses=[socket.inet_aton(a) for a in addresses],
                properties={"id": gateway_id(), "version": self._version, "api": "/api/v1"},
                server=f"{hostname}.local.",
            )
            self._zc = AsyncZeroconf()
            await self._zc.async_register_service(self._info)
            log.info("discovery: announced %s on %s:%s", name, ", ".join(addresses), self._settings.server.port)
        except Exception as err:   # discovery is a convenience, not a requirement
            log.warning("discovery: could not announce the gateway (%s). Add it by hand in Home Assistant.", err)
            self._zc = None

    async def stop(self) -> None:
        if self._zc is None:
            return
        try:
            if self._info is not None:
                await self._zc.async_unregister_service(self._info)
            await self._zc.async_close()
        except Exception as err:
            log.debug("discovery: stop failed: %s", err)
        self._zc = None
