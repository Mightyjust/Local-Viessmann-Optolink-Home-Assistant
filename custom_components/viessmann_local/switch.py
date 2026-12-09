"""Party and economy mode as switches. Only created when writes are enabled and the datapoint is verified."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ViessmannConfigEntry
from .api import GatewayError, GatewayRejected
from .const import SWITCH_ROLES
from .coordinator import ViessmannCoordinator
from .entity import ViessmannEntity


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry, add: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    if not c.capabilities.get("writes_enabled"):
        return
    add([
        ViessmannSwitch(c, w)
        for w in c.capabilities.get("writable_datapoints", [])
        if w.get("writable_now") and w["name"] in c.write_targets and c.write_targets[w["name"]][1] in SWITCH_ROLES
    ])


class ViessmannSwitch(ViessmannEntity, SwitchEntity):
    """Party and economy exclude each other in the controller: switching one on switches the other off there."""

    def __init__(self, coordinator: ViessmannCoordinator, spec: dict) -> None:
        super().__init__(coordinator, f"switch_{spec['name']}")
        self._name = spec["name"]
        self._attr_name = spec["label"]

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.usable(self._name)

    @property
    def is_on(self) -> bool | None:
        v = self.coordinator.value(self._name)
        if not v or v.get("value") is None:
            return None
        return bool(v["value"])

    async def _set(self, on: bool) -> None:
        path, field = self.coordinator.write_targets[self._name]
        try:
            await self.coordinator.client.patch(path, {field: 1 if on else 0})
        except GatewayRejected as err:
            raise HomeAssistantError(f"Heizung hat die Änderung abgelehnt: {err}") from err
        except GatewayError as err:
            raise HomeAssistantError(f"Gateway nicht erreichbar: {err}") from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
