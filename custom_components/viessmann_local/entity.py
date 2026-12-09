"""Shared entity base."""
from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import GatewayError, GatewayRejected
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

    async def _write(self, path: str, body: dict) -> None:
        """PATCH the gateway (it validates, writes and reads back) and refresh. Errors reach the user as such."""
        try:
            await self.coordinator.client.patch(path, body)
        except GatewayRejected as err:
            raise HomeAssistantError(f"Heizung hat die Änderung abgelehnt: {err}") from err
        except GatewayError as err:
            raise HomeAssistantError(f"Gateway nicht erreichbar: {err}") from err
        await self.coordinator.async_request_refresh()

    def _writable(self, name: str | None) -> bool:
        """True when writes are on at the gateway and this datapoint is released for writing."""
        if not name or not self.coordinator.capabilities.get("writes_enabled"):
            return False
        return any(w["name"] == name and w.get("writable_now") for w in self.coordinator.capabilities.get("writable_datapoints", []))

    def _spec(self, name: str) -> dict:
        return next((w for w in self.coordinator.capabilities.get("writable_datapoints", []) if w["name"] == name), {})
