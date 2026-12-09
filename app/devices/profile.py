"""Device profiles: datapoint definitions live in YAML, never in code."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

DpType = Literal["uint8", "int8", "uint16", "int16", "uint32", "int32", "bool", "hex", "clock", "schedule", "date", "raw"]
Status = Literal["documented", "tested", "tested_doubtful", "untested", "unsupported", "unknown"]

INT_TYPES = {
    "uint8": (1, False),
    "int8": (1, True),
    "uint16": (2, False),
    "int16": (2, True),
    "uint32": (4, False),
    "int32": (4, True),
}


class WriteSpec(BaseModel):
    """Candidate write definition. Inactive until verified AND enabled in the config."""

    model_config = ConfigDict(extra="forbid")
    verified: bool = False
    min: float = 0.0          # not used for schedules (they validate their own structure)
    max: float = 0.0
    step: float | None = None


class Datapoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    label: str
    addr: int = Field(ge=0, le=0xFFFF)
    length: int = Field(ge=1, le=32)
    type: DpType
    scale: float = 1.0
    unit: str = ""
    group: str
    kind: str = "value"
    poll_s: float | None = None
    range: tuple[float, float] | None = None
    status: Status = "unknown"
    source: str = ""
    note: str = ""
    enabled: bool = True
    expose: Literal["value", "diagnostic"] = "value"
    enum: dict[int, str] | None = None
    enum_verified: bool = False
    write: WriteSpec | None = None

    @model_validator(mode="after")
    def _check_length(self) -> Datapoint:
        if self.type in INT_TYPES and INT_TYPES[self.type][0] != self.length:
            raise ValueError(f"{self.name}: type {self.type} needs length {INT_TYPES[self.type][0]}")
        if self.type == "bool" and self.length != 1:
            raise ValueError(f"{self.name}: bool needs length 1")
        if self.type in ("clock", "schedule", "date") and self.length != 8:
            raise ValueError(f"{self.name}: {self.type} needs length 8")
        return self


class ProfileInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    device_id: str
    family: str
    name: str
    description: str = ""
    protocol: str = "300"
    verification: str = ""


class Profile(BaseModel):
    profile: ProfileInfo
    groups: dict[str, float]
    circuits: dict[str, dict[str, str]] = {}
    hot_water: dict[str, str] = {}
    holidays: dict[str, dict[str, str]] = {}   # circuit -> {start, end, status} datapoint names
    schedules: dict[str, list[str]] = {}      # name -> 7 datapoint names, Monday first
    datapoints: list[Datapoint]

    @model_validator(mode="after")
    def _check(self) -> Profile:
        names = [d.name for d in self.datapoints]
        if len(set(names)) != len(names):
            raise ValueError("duplicate datapoint names")
        known = set(names)
        for cid, mapping in self.circuits.items():
            for role, dp in mapping.items():
                if role != "label" and dp not in known:
                    raise ValueError(f"circuit {cid}.{role} references unknown datapoint {dp}")
        for role, dp in self.hot_water.items():
            if dp not in known:
                raise ValueError(f"hot_water.{role} references unknown datapoint {dp}")
        for cid, h in self.holidays.items():
            if any(h.get(k) not in known for k in ("start", "end")):
                raise ValueError(f"holiday {cid} needs known start and end datapoints")
        for sid, days in self.schedules.items():
            if len(days) != 7 or any(d not in known for d in days):
                raise ValueError(f"schedule {sid} needs 7 known datapoints")
        for d in self.datapoints:
            if d.group not in self.groups:
                raise ValueError(f"{d.name}: unknown group {d.group}")
        return self

    # --------------------------------------------------------------- helpers
    def by_name(self) -> dict[str, Datapoint]:
        return {d.name: d for d in self.datapoints}

    def interval(self, dp: Datapoint, overrides: dict[str, float] | None = None) -> float:
        if dp.poll_s is not None:
            return dp.poll_s
        if overrides and dp.group in overrides:
            return float(overrides[dp.group])
        return float(self.groups[dp.group])

    def active(self) -> list[Datapoint]:
        return [d for d in self.datapoints if d.enabled]


def load_profile(path: Path) -> Profile:
    with open(path, encoding="utf-8") as fh:
        data: Any = yaml.safe_load(fh)
    return Profile.model_validate(data)


def find_profile(profiles_dir: Path, device_id: str) -> Profile | None:
    """Return the profile whose device_id matches (case-insensitive), else None."""
    want = device_id.upper()
    for path in sorted(profiles_dir.glob("*.yaml")):
        try:
            prof = load_profile(path)
        except Exception:  # noqa: BLE001 - a broken profile must not hide the others
            continue
        if prof.profile.device_id.upper() == want:
            return prof
    return None
