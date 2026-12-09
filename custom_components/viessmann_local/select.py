"""Operating mode selector. Only created when writes are enabled and the datapoint is verified."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
        ViessmannSelect(c, w)
        for w in c.capabilities.get("writable_datapoints", [])
        if w.get("writable_now") and w.get("enum") and w["name"] in c.write_targets
        and c.write_targets[w["name"]][1] not in SWITCH_ROLES
    ])


class ViessmannSelect(ViessmannEntity, SelectEntity):
    def __init__(self, coordinator: ViessmannCoordinator, spec: dict) -> None:
        super().__init__(coordinator, f"set_{spec['name']}")
        self._name = spec["name"]
        self._attr_name = spec["label"]
        self._by_label = {label: int(code) for code, label in spec["enum"].items() if spec["min"] <= int(code) <= spec["max"]}
        self._attr_options = list(self._by_label)

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.usable(self._name)

    @property
    def current_option(self) -> str | None:
        v = self.coordinator.value(self._name)
        label = v.get("value_label") if v else None
        return label if label in self._by_label else None

    async def async_select_option(self, option: str) -> None:
        path, field = self.coordinator.write_targets[self._name]
        try:
            await self.coordinator.client.patch(path, {field: self._by_label[option]})
        except GatewayRejected as err:
            raise HomeAssistantError(f"Heizung hat die Änderung abgelehnt: {err}") from err
        except GatewayError as err:
            raise HomeAssistantError(f"Gateway nicht erreichbar: {err}") from err
        await self.coordinator.async_request_refresh()
