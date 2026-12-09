"""Shared entity base."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ViessmannCoordinator


class ViessmannEntity(CoordinatorEntity[ViessmannCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: ViessmannCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        dev = coordinator.device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            manufacturer=dev.get("manufacturer", "Viessmann"),
            model=dev.get("model"),
            name="Heizung",
            sw_version=(coordinator.data or {}).get("status", {}).get("version"),
            configuration_url=coordinator.client.base_url,
        )
