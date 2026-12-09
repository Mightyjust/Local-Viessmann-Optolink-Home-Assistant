"""Data coordinator: one cheap request set against the gateway cache every 15 s."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import GatewayAuthError, GatewayClient, GatewayError
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


class ViessmannCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: GatewayClient,
                 device: dict, capabilities: dict, targets: dict) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self.device = device
        self.capabilities = capabilities
        self.write_targets = targets          # datapoint name -> (patch path, field)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.client.fetch_all()
        except GatewayAuthError as err:
            raise ConfigEntryAuthFailed from err
        except GatewayError as err:
            raise UpdateFailed(str(err)) from err

    def value(self, name: str) -> dict | None:
        return (self.data or {}).get("values", {}).get(name)

    def usable(self, name: str) -> bool:
        """A value is shown only if it is present, valid and fresh. Stale data becomes 'unavailable'."""
        v = self.value(name)
        return bool(v and v.get("available") and v.get("valid") and not v.get("stale"))
