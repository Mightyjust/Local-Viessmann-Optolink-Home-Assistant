"""FastAPI dependencies: gateway access, token authentication, readiness."""
from __future__ import annotations

import asyncio

from fastapi import Depends, HTTPException, Request

from ..core.security import token_matches
from ..services.gateway import Gateway
from ..services.heating_service import HeatingService


def get_gateway(request: Request) -> Gateway:
    return request.app.state.gateway


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-api-token")


async def require_auth(request: Request, gw: Gateway = Depends(get_gateway)) -> None:
    if gw.token is None:
        return
    if not token_matches(gw.token, _bearer(request)):
        await asyncio.sleep(0.5)  # slows down brute force attempts
        raise HTTPException(401, "invalid or missing API token", headers={"WWW-Authenticate": "Bearer"})


def get_heating(gw: Gateway = Depends(get_gateway)) -> HeatingService:
    if gw.heating is None:
        raise HTTPException(
            503,
            detail={"code": "not_ready", "phase": gw.phase, "message": gw.phase_detail or "gateway is starting"},
        )
    return gw.heating
