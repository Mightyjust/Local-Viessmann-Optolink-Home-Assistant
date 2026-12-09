"""REST API v1."""
from __future__ import annotations

import time

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import __version__
from ..optolink import decoder
from ..optolink.exceptions import (
    NotConnectedError,
    OptolinkError,
    OptolinkTimeout,
    ValidationError,
    WriteNotAllowed,
)
from ..services.gateway import Gateway
from ..services.heating_service import HeatingService, WriteFailed
from .dependencies import get_gateway, get_heating, require_auth
from ..core.security import generate_token, validate_token, write_token
from .schemas import CircuitPatch, HealthOut, HolidayPatch, HotWaterPatch, SchedulePatch, TokenChange, ValueOut, WriteResponse

import logging

log = logging.getLogger("api")

public = APIRouter(prefix="/api/v1", tags=["system"])
router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_auth)])


# ------------------------------------------------------------------ public
@public.get("/health", response_model=HealthOut, summary="Application health (no authentication, no data)")
async def health(gw: Gateway = Depends(get_gateway)) -> HealthOut:
    return HealthOut(
        status="ok" if gw.phase == "running" and gw.client.connected else "degraded",
        version=__version__,
        uptime_s=int(time.time() - gw.started_at),
        phase=gw.phase,
        optolink_connected=gw.client.connected,
        auth_required=gw.token is not None,
    )


# ------------------------------------------------------------ authenticated
@router.get("/status", tags=["system"], summary="Overall status")
async def status(gw: Gateway = Depends(get_gateway)) -> dict:
    out = {
        "phase": gw.phase,
        "detail": gw.phase_detail,
        "version": __version__,
        "uptime_s": int(time.time() - gw.started_at),
        "device": gw.device_info(),
        "connection": gw.connection(),
        "writes_enabled": gw.settings.writes.enabled,
        "websocket_clients": gw.hub.clients,
    }
    if gw.heating:
        out["burner"] = gw.heating.burner()
        out["faults"] = gw.heating.faults()
    return out


@router.get("/device", tags=["device"], summary="Device information")
async def device(gw: Gateway = Depends(get_gateway)) -> dict:
    return gw.device_info()


@router.get("/capabilities", tags=["device"], summary="Supported functions")
async def capabilities(h: HeatingService = Depends(get_heating)) -> dict:
    return h.capabilities()


@router.get("/datapoints", tags=["device"], summary="Datapoint catalog with verification status")
async def datapoints(h: HeatingService = Depends(get_heating)) -> dict:
    return {"datapoints": h.catalog(), "by_status": h.status_counts()}


@router.get("/values", tags=["values"], response_model=dict[str, ValueOut], summary="All current values (from cache)")
async def values(
    diagnostic: bool = Query(False, description="include raw/diagnostic datapoints"),
    h: HeatingService = Depends(get_heating),
) -> dict:
    return h.values(diagnostic=diagnostic)


@router.get("/temperatures", tags=["values"], response_model=dict[str, ValueOut])
async def temperatures(h: HeatingService = Depends(get_heating)) -> dict:
    return h.temperatures()


@router.get("/burner", tags=["values"], summary="Burner state, runtime and starts")
async def burner(h: HeatingService = Depends(get_heating)) -> dict:
    return h.burner()


@router.get("/heating-circuits", tags=["values"])
async def heating_circuits(h: HeatingService = Depends(get_heating)) -> dict:
    return h.circuits()


@router.get("/hot-water", tags=["values"])
async def hot_water(h: HeatingService = Depends(get_heating)) -> dict:
    return h.hot_water()


@router.get("/consumption", tags=["values"], summary="Calculated oil consumption (estimate)")
async def consumption(h: HeatingService = Depends(get_heating)) -> dict:
    if h.consumption is None:
        raise HTTPException(404, "consumption tracking disabled")
    return h.consumption.snapshot()


@router.get("/schedules", tags=["values"], summary="Time programs (read only)")
async def schedules(h: HeatingService = Depends(get_heating)) -> dict:
    return h.schedules()


@router.get("/holiday", tags=["values"], summary="Holiday program (dates)")
async def holiday(h: HeatingService = Depends(get_heating)) -> dict:
    return h.holidays()


@router.put("/holiday/{circuit_id}", tags=["control"], response_model=WriteResponse,
            summary="Set or clear the holiday program (disabled unless writes are enabled and verified)")
async def put_holiday(circuit_id: str, body: HolidayPatch, h: HeatingService = Depends(get_heating)) -> WriteResponse:
    from datetime import date, timedelta

    m = h.profile.holidays.get(circuit_id)
    if m is None:
        raise HTTPException(404, f"no holiday program for circuit {circuit_id}")
    if body.clear:
        if body.start or body.end:
            raise HTTPException(422, "clear cannot be combined with start or end")
        # end first: while end < start the program stays inactive at every intermediate step
        targets = [(m["end"], decoder.HOLIDAY_UNSET), (m["start"], decoder.HOLIDAY_UNSET)]
    else:
        if not body.start or not body.end:
            raise HTTPException(422, "start and end are required (or clear)")
        try:
            a, b = date.fromisoformat(body.start), date.fromisoformat(body.end)
        except ValueError as exc:
            raise HTTPException(422, {"code": "invalid_value", "message": "dates must look like YYYY-MM-DD"}) from exc
        if a < date.today():
            raise HTTPException(422, {"code": "invalid_value", "message": "the first day must not be in the past"})
        if b < a:
            raise HTTPException(422, {"code": "invalid_value", "message": "the return day must not be before the first day"})
        if (b - a) > timedelta(days=366):
            raise HTTPException(422, {"code": "invalid_value", "message": "a holiday program may last at most 366 days"})
        # start first: while end is still 'unset' (before start) the program stays inactive
        targets = [(m["start"], body.start), (m["end"], body.end)]
    return await _apply(h, targets, f"api:holiday:{circuit_id}")


_DAYS = ("mo", "di", "mi", "do", "fr", "sa", "so")


@router.put("/schedules/{schedule_id}/{day}", tags=["control"], response_model=WriteResponse,
            summary="Replace one day of a time program (disabled unless writes are enabled and verified)")
async def put_schedule_day(schedule_id: str, day: str, body: SchedulePatch,
                           h: HeatingService = Depends(get_heating)) -> WriteResponse:
    names = h.profile.schedules.get(schedule_id)
    if names is None:
        raise HTTPException(404, f"unknown schedule {schedule_id}")
    if day not in _DAYS:
        raise HTTPException(422, f"day must be one of {', '.join(_DAYS)}")
    slots = [s.model_dump() for s in body.slots]
    return await _apply(h, [(names[_DAYS.index(day)], slots)], f"api:schedule:{schedule_id}:{day}")


@router.get("/faults", tags=["values"])
async def faults(h: HeatingService = Depends(get_heating)) -> dict:
    return h.faults()


@router.get("/diagnostics", tags=["system"], summary="Communication diagnostics")
async def diagnostics(gw: Gateway = Depends(get_gateway)) -> dict:
    out = {
        "phase": gw.phase,
        "optolink": gw.client.snapshot(),
        "transport": gw.settings.optolink.transport,
        "port": gw.settings.optolink.port if gw.settings.optolink.transport == "serial" else None,
        "websocket_clients": gw.hub.clients,
        "polling_cycles": gw.polling.cycles if gw.polling else 0,
    }
    if gw.heating:
        out["datapoints_by_status"] = gw.heating.status_counts()
        out["invalid_values"] = [
            n for n, v in gw.heating.cache.views(diagnostic=True).items() if v["available"] and not v["valid"]
        ]
    return out


@router.get("/history", tags=["values"], summary="Recent history for charts (in memory, max 24 h)")
async def history(
    names: str = Query("outside_temp,boiler_temp,dhw_temp,flow_temp_m2"),
    hours: float = Query(6, ge=0.1, le=24),
    h: HeatingService = Depends(get_heating),
) -> dict:
    if h.history is None:
        raise HTTPException(404, "history disabled")
    series = {n: h.history.series(n, hours * 3600) for n in names.split(",") if n.strip()}
    return {"hours": hours, "series": series}


# ------------------------------------------------------------------ writes
def _write_error(exc: Exception) -> HTTPException:
    if isinstance(exc, WriteNotAllowed):
        return HTTPException(403, {"code": "write_not_allowed", "message": str(exc)})
    if isinstance(exc, ValidationError):
        return HTTPException(422, {"code": "invalid_value", "message": str(exc)})
    if isinstance(exc, WriteFailed):
        return HTTPException(502, {"code": "readback_mismatch", "message": str(exc)})
    if isinstance(exc, NotConnectedError):
        return HTTPException(503, {"code": "not_connected", "message": str(exc)})
    if isinstance(exc, OptolinkTimeout):
        return HTTPException(504, {"code": "timeout", "message": str(exc)})
    return HTTPException(500, {"code": "error", "message": str(exc)})


async def _apply(h: HeatingService, targets: list[tuple[str, Any]], source: str) -> WriteResponse:
    by = h.profile.by_name()
    # validate everything first, so a bad value never results in a partial update
    for name, value in targets:
        try:
            if not h.writes_enabled:
                raise WriteNotAllowed("writes are disabled in the configuration")
            dp = by[name]
            if dp.write is None or not dp.write.verified:
                raise WriteNotAllowed(f"{name} is not released for writing (profile)")
            decoder.encode(dp, value)
            if dp.enum is not None and int(value) not in dp.enum:
                raise ValidationError(f"{name}: {value} is not a known mode")
        except OptolinkError as exc:
            raise _write_error(exc) from exc
    results = []
    for name, value in targets:
        try:
            results.append(await h.write(name, value, source=source))
        except OptolinkError as exc:
            raise _write_error(exc) from exc
    return WriteResponse(results=results)  # type: ignore[arg-type]


@router.patch("/heating-circuits/{circuit_id}", tags=["control"], response_model=WriteResponse,
              summary="Change heating circuit settings (disabled unless writes are enabled and verified)")
async def patch_circuit(circuit_id: str, body: CircuitPatch, h: HeatingService = Depends(get_heating)) -> WriteResponse:
    mapping = h.profile.circuits.get(circuit_id)
    if mapping is None:
        raise HTTPException(404, f"unknown heating circuit {circuit_id}")
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, "no field given")
    targets = []
    for role, value in fields.items():
        dp = mapping.get(role)
        if dp is None:
            raise HTTPException(422, f"{role} is not supported for circuit {circuit_id}")
        targets.append((dp, value))
    return await _apply(h, targets, f"api:circuit:{circuit_id}")


@router.patch("/hot-water", tags=["control"], response_model=WriteResponse,
              summary="Change hot water settings (disabled unless writes are enabled and verified)")
async def patch_hot_water(body: HotWaterPatch, h: HeatingService = Depends(get_heating)) -> WriteResponse:
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, "no field given")
    dp = h.profile.hot_water.get("setpoint")
    if dp is None:
        raise HTTPException(422, "hot water setpoint not supported")
    return await _apply(h, [(dp, fields["setpoint"])], "api:hot-water")


@router.post("/token", tags=["system"], summary="Replace the API token (all other sessions are logged out)")
async def change_token(body: TokenChange, gw: Gateway = Depends(get_gateway)) -> dict:
    if gw.token is None:
        raise HTTPException(409, "authentication is disabled")
    new = body.new_token if body.new_token is not None else generate_token()
    problem = validate_token(new)
    if problem:
        raise HTTPException(422, problem)
    write_token(gw.settings.path(gw.settings.auth.token_file), new)
    gw.token = new
    gw.hub.publish({"type": "token_changed"})
    log.warning("API token replaced")           # never logs the token itself
    return {"changed": True, "token": new if body.new_token is None else None}
