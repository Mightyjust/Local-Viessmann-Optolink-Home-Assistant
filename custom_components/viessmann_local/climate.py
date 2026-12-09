"""Heating circuit as a thermostat: operating mode, room setpoint and party/economy presets.

The plant has no room sensor, so there is no current temperature. The controller decides about the heating on its own:
these entities only change its setpoints and modes, the same as the display does.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
    PRESET_ECO,
    PRESET_NONE,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ViessmannConfigEntry
from .coordinator import ViessmannCoordinator
from .entity import ViessmannEntity

PRESET_PARTY = "party"
MODE_OFF_HEATING = 1        # "Nur Warmwasser": heating off, hot water and frost protection keep running
MODE_HEATING = 2            # "Heizen und Warmwasser"


def circuit_roles(coordinator: ViessmannCoordinator) -> dict[str, dict[str, str]]:
    """circuit id -> {role: datapoint name}, from the gateway's own description."""
    out: dict[str, dict[str, str]] = {}
    for name, (path, role) in coordinator.write_targets.items():
        if path.startswith("/heating-circuits/"):
            out.setdefault(path.rsplit("/", 1)[1], {})[role] = name
    return out


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry, add: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    add([
        ViessmannClimate(c, cid, roles)
        for cid, roles in circuit_roles(c).items()
        if "operating_mode" in roles and "room_setpoint_normal" in roles
    ])


class ViessmannClimate(ViessmannEntity, ClimateEntity):
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = [PRESET_NONE, PRESET_ECO, PRESET_PARTY]
    _attr_target_temperature_step = 1
    _attr_translation_key = "circuit"

    def __init__(self, coordinator: ViessmannCoordinator, cid: str, roles: dict[str, str]) -> None:
        super().__init__(coordinator, f"climate_{cid}")
        self._cid = cid
        self._roles = roles
        self._path = f"/heating-circuits/{cid}"
        self._attr_name = f"Heizkreis {cid.upper()}"
        normal = self._spec(roles["room_setpoint_normal"])
        self._attr_min_temp = normal.get("min", 10)
        self._attr_max_temp = normal.get("max", 30)
        features = ClimateEntityFeature(0)
        if self._writable(roles["room_setpoint_normal"]):
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        if self._writable(roles["operating_mode"]):
            features |= ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
        if self._writable(roles.get("party")) or self._writable(roles.get("economy")):
            features |= ClimateEntityFeature.PRESET_MODE
        self._attr_supported_features = features
        if not features & ClimateEntityFeature.PRESET_MODE:
            self._attr_preset_modes = None

    def _v(self, role: str):
        name = self._roles.get(role)
        return self.coordinator.value(name) if name else None

    def _num(self, role: str) -> float | None:
        v = self._v(role)
        return v.get("value") if v and v.get("valid") and not v.get("stale") else None

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.usable(self._roles["operating_mode"])

    @property
    def hvac_mode(self) -> HVACMode | None:
        mode = self._num("operating_mode")
        if mode == MODE_HEATING:
            return HVACMode.HEAT
        if mode in (0, MODE_OFF_HEATING):
            return HVACMode.OFF
        return None                          # external program (3/4) is not ours to interpret

    @property
    def hvac_action(self) -> HVACAction | None:
        if self.hvac_mode is HVACMode.OFF:
            return HVACAction.OFF
        pump = self._num("pump")
        if pump is None:
            return None
        return HVACAction.HEATING if pump else HVACAction.IDLE

    @property
    def preset_mode(self) -> str | None:
        if self._attr_preset_modes is None:
            return None
        if self._num("party"):
            return PRESET_PARTY
        if self._num("economy"):
            return PRESET_ECO
        return PRESET_NONE

    @property
    def target_temperature(self) -> float | None:
        if self._num("party") and self._num("party_setpoint") is not None:
            return self._num("party_setpoint")
        return self._num("room_setpoint_normal")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        v = self._v("operating_mode") or {}
        return {
            "operating_mode": v.get("value_label"),
            "setpoint_reduced": self._num("room_setpoint_reduced"),
            "setpoint_party": self._num("party_setpoint"),
            "heating_curve_slope": self._num("heating_curve_slope"),
            "heating_curve_level": self._num("heating_curve_level"),
            "flow_temperature": self._num("flow_temp"),
        }

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        role = "party_setpoint" if self._num("party") and self._writable(self._roles.get("party_setpoint")) else "room_setpoint_normal"
        await self._write(self._path, {role: int(temp) if float(temp).is_integer() else temp})

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        await self._write(self._path, {"operating_mode": MODE_HEATING if hvac_mode is HVACMode.HEAT else MODE_OFF_HEATING})

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if preset_mode == PRESET_PARTY:
            body = {"party": 1}
        elif preset_mode == PRESET_ECO:
            body = {"economy": 1}
        else:
            body = {role: 0 for role in ("party", "economy") if self._num(role) and self._writable(self._roles.get(role))}
            if not body:
                return
        if not all(self._writable(self._roles.get(role)) for role in body):
            raise HomeAssistantError("Dieser Modus ist am Gateway nicht zum Schreiben freigegeben.")
        await self._write(self._path, body)
