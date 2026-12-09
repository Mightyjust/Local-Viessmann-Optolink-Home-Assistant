"""Request/response models of the REST API."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ValueOut(BaseModel):
    """One datapoint value with freshness metadata."""

    model_config = ConfigDict(extra="allow")
    name: str
    label: str
    value: Any = None
    unit: str | None = None
    available: bool = Field(description="A value has been read at least once")
    valid: bool = Field(description="The last read succeeded and the value is plausible")
    stale: bool = Field(description="The value is older than the allowed age and must not be treated as current")
    timestamp: str | None = None
    age_s: float | None = None
    error: str | None = None


class HealthOut(BaseModel):
    status: str
    version: str
    uptime_s: int
    phase: str
    optolink_connected: bool
    auth_required: bool = Field(description="Whether API calls need the token")


class CircuitPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operating_mode: int | None = None
    room_setpoint_normal: float | None = None
    room_setpoint_reduced: float | None = None
    heating_curve_slope: float | None = None
    heating_curve_level: float | None = None


class HotWaterPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    setpoint: float | None = None


class WriteResult(BaseModel):
    name: str
    previous: Any = None
    requested: float
    confirmed: Any = None
    verified: bool
    timestamp: str


class WriteResponse(BaseModel):
    results: list[WriteResult]


class TokenChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_token: str | None = Field(default=None, description="Own token; omit to generate a random one")
