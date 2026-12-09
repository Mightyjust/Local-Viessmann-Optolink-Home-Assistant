"""Hot water as a water heater: actual temperature and setpoint.

Hot-water charging stays under the control of the controller and its time program. There is deliberately no on/off here:
on this plant "off" would be the operating mode of the whole heating circuit.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.water_heater import WaterHeaterEntity, WaterHeaterEntityFeature
from homeassistant.const import ATTR_TEMPERATURE, STATE_OFF, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ViessmannConfigEntry
from .const import HW_PATH
from .coordinator import ViessmannCoordinator
from .entity import ViessmannEntity

STATE_HEATING = "heating"
STATE_IDLE = "idle"


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry, add: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    roles = {role: name for name, (path, role) in c.write_targets.items() if path == HW_PATH}
    if "temperature" in roles and "setpoint" in roles:
        add([ViessmannWaterHeater(c, roles)])


class ViessmannWaterHeater(ViessmannEntity, WaterHeaterEntity):
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 1
    _attr_name = "Warmwasser"

    def __init__(self, coordinator: ViessmannCoordinator, roles: dict[str, str]) -> None:
        super().__init__(coordinator, "water_heater")
        self._roles = roles
        spec = self._spec(roles["setpoint"])
        self._attr_min_temp = spec.get("min", 30)
        self._attr_max_temp = spec.get("max", 60)
        self._attr_supported_features = (
            WaterHeaterEntityFeature.TARGET_TEMPERATURE if self._writable(roles["setpoint"]) else WaterHeaterEntityFeature(0)
        )

    def _num(self, role: str) -> float | None:
        name = self._roles.get(role)
        v = self.coordinator.value(name) if name else None
        return v.get("value") if v and v.get("valid") and not v.get("stale") else None

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.usable(self._roles["temperature"])

    @property
    def current_temperature(self) -> float | None:
        return self._num("temperature")

    @property
    def target_temperature(self) -> float | None:
        return self._num("setpoint")

    @property
    def current_operation(self) -> str | None:
        circuit_mode = next((v for k, v in self.coordinator.data.get("values", {}).items() if k.startswith("operating_mode_")), None)
        if circuit_mode and circuit_mode.get("valid") and circuit_mode.get("value") == 0:
            return STATE_OFF                 # "Abschaltbetrieb": no hot water either
        pump = self._num("charge_pump")
        if pump is None:
            return None
        return STATE_HEATING if pump else STATE_IDLE

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        await self._write(HW_PATH, {"setpoint": int(temp) if float(temp).is_integer() else temp})
