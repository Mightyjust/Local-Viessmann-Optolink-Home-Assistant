"""Small client for the local gateway REST API. No cloud, no third-party library."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .const import REQUEST_TIMEOUT


class GatewayError(Exception):
    """Base error."""


class GatewayConnectionError(GatewayError):
    """Gateway not reachable or timed out."""


class GatewayAuthError(GatewayError):
    """Token rejected."""


class GatewayNotReady(GatewayError):
    """Gateway runs but the heating is not connected or identified yet."""


class GatewayRejected(GatewayError):
    """A write was refused. The message is meant for the user."""


class GatewayClient:
    def __init__(self, session: aiohttp.ClientSession, host: str, port: int, token: str) -> None:
        self._session = session
        self.host = host
        self.port = port
        self._token = token

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    async def _request(self, method: str, path: str, json: Any = None) -> Any:
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                resp = await self._session.request(
                    method, f"{self.base_url}/api/v1{path}", json=json,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
                if resp.status == 401:
                    raise GatewayAuthError("invalid token")
                if resp.status == 503:
                    raise GatewayNotReady("heating not ready")
                if method != "GET" and resp.status >= 400:
                    raise GatewayRejected(await _detail(resp))
                if resp.status >= 400:
                    raise GatewayError(f"HTTP {resp.status}")
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GatewayConnectionError(str(err)) from err

    async def get(self, path: str) -> Any:
        return await self._request("GET", path)

    async def patch(self, path: str, body: dict) -> Any:
        return await self._request("PATCH", path, body)

    async def put(self, path: str, body: dict) -> Any:
        return await self._request("PUT", path, body)

    async def fetch_all(self) -> dict[str, Any]:
        values, burner, faults, status = await asyncio.gather(
            self.get("/values"), self.get("/burner"), self.get("/faults"), self.get("/status"),
        )
        try:
            consumption = await self.get("/consumption")
        except GatewayError:
            consumption = None
        # Older gateways may not have these endpoints: the integration then simply has no schedule or holiday entities.
        try:
            schedules = await self.get("/schedules")
        except GatewayError:
            schedules = None
        try:
            holiday = await self.get("/holiday")
        except GatewayError:
            holiday = None
        return {"values": values, "burner": burner, "faults": faults, "status": status, "consumption": consumption,
                "schedules": schedules, "holiday": holiday}


async def _detail(resp: aiohttp.ClientResponse) -> str:
    try:
        body = await resp.json()
        detail = body.get("detail")
        if isinstance(detail, dict):
            return str(detail.get("message") or detail.get("code") or resp.status)
        return str(detail or resp.status)
    except (aiohttp.ClientError, ValueError):
        return f"HTTP {resp.status}"
