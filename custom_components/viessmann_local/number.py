"""Writable numbers. Only created when the gateway has writes enabled AND the datapoint is verified."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ViessmannConfigEntry
from .api import GatewayError, GatewayRejected
from .coordinator import ViessmannCoordinator
from .entity import ViessmannEntity


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry, add: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    if not c.capabilities.get("writes_enabled"):
        return
    add([
        ViessmannNumber(c, w)
        for w in c.capabilities.get("writable_datapoints", [])
        if w.get("writable_now") and not w.get("enum") and w["name"] in c.write_targets
    ])


class ViessmannNumber(ViessmannEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: ViessmannCoordinator, spec: dict) -> None:
        super().__init__(coordinator, f"set_{spec['name']}")
        self._name = spec["name"]
        self._attr_name = spec["label"]
        self._attr_translation_key = None
        self._attr_native_min_value = spec["min"]
        self._attr_native_max_value = spec["max"]
        self._attr_native_step = spec.get("step") or 1
        if spec.get("unit") == "°C":
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_device_class = NumberDeviceClass.TEMPERATURE

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.usable(self._name)

    @property
    def native_value(self) -> float | None:
        v = self.coordinator.value(self._name)
        return None if not v else v.get("value")

    async def async_set_native_value(self, value: float) -> None:
        path, field = self.coordinator.write_targets[self._name]
        send = int(value) if float(value).is_integer() and self._attr_native_step >= 1 else value
        try:
            await self.coordinator.client.patch(path, {field: send})
        except GatewayRejected as err:
            raise HomeAssistantError(f"Heizung hat die Änderung abgelehnt: {err}") from err
        except GatewayError as err:
            raise HomeAssistantError(f"Gateway nicht erreichbar: {err}") from err
        await self.coordinator.async_request_refresh()
