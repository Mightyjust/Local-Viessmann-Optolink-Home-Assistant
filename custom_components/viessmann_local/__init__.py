"""Viessmann Local Heating Integration: local gateway for Viessmann Optolink heating systems."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import GatewayAuthError, GatewayClient, GatewayError
from .coordinator import ViessmannCoordinator

PLATFORMS = [
    Platform.SENSOR, Platform.BINARY_SENSOR, Platform.NUMBER, Platform.SELECT, Platform.SWITCH,
    Platform.CLIMATE, Platform.WATER_HEATER,
]

type ViessmannConfigEntry = ConfigEntry[ViessmannCoordinator]


def _write_targets(circuits: dict, hot_water: dict) -> dict[str, tuple[str, str]]:
    """Map datapoint name -> (PATCH path, field) from the gateway's own description."""
    out: dict[str, tuple[str, str]] = {}
    for cid, roles in circuits.items():
        for role, v in roles.items():
            if isinstance(v, dict) and v.get("name"):
                out[v["name"]] = (f"/heating-circuits/{cid}", role)
    for role, v in hot_water.items():
        if isinstance(v, dict) and v.get("name"):
            out[v["name"]] = ("/hot-water", role)
    return out


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry) -> bool:
    client = GatewayClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT], entry.data[CONF_TOKEN])
    try:
        device = await client.get("/device")
        capabilities = await client.get("/capabilities")
        targets = _write_targets(await client.get("/heating-circuits"), await client.get("/hot-water"))
    except GatewayAuthError as err:
        raise ConfigEntryAuthFailed from err
    except GatewayError as err:
        raise ConfigEntryNotReady(f"Gateway not ready: {err}") from err

    coordinator = ViessmannCoordinator(hass, entry, client, device, capabilities, targets)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ViessmannConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
