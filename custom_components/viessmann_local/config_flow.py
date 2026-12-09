"""Config flow: host, port and token of the local gateway."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import asyncio
import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import GatewayAuthError, GatewayClient, GatewayError, GatewayNotReady
from .const import CONF_GATEWAY_ID, DEFAULT_PORT, DOMAIN, SERVICE_TYPE

_LOGGER = logging.getLogger(__name__)
SCAN_SECONDS = 3


class ViessmannConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._discovered: dict[str, Any] = {}

    async def _check(self, host: str, port: int, token: str) -> tuple[dict | None, str | None]:
        client = GatewayClient(async_get_clientsession(self.hass), host, port, token)
        try:
            status = await client.get("/status")
        except GatewayAuthError:
            return None, "invalid_auth"
        except GatewayNotReady:
            return None, "not_ready"
        except GatewayError:
            return None, "cannot_connect"
        if not (status.get("device") or {}).get("device_id"):
            return None, "not_ready"
        return status, None

    async def _scan(self) -> list[tuple[str, int]]:
        """Look for gateways on the network for a moment, so the manual form can say that it found one."""
        try:
            from homeassistant.components import zeroconf
            from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo

            aiozc = await zeroconf.async_get_async_instance(self.hass)
            names: set[str] = set()

            def on_change(zeroconf, service_type, name, state_change) -> None:
                names.add(name)

            browser = AsyncServiceBrowser(aiozc.zeroconf, SERVICE_TYPE, handlers=[on_change])
            try:
                await asyncio.sleep(SCAN_SECONDS)
            finally:
                await browser.async_cancel()
            found: list[tuple[str, int]] = []
            for name in names:
                info = AsyncServiceInfo(SERVICE_TYPE, name)
                if await info.async_request(aiozc.zeroconf, 2000) and info.parsed_addresses():
                    found.append((info.parsed_addresses()[0], int(info.port or DEFAULT_PORT)))
            return found
        except Exception:   # a convenience only: never block the manual setup
            _LOGGER.debug("Scan for gateways failed", exc_info=True)
            return []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        found: list[tuple[str, int]] = []
        if user_input is None:
            configured = {(e.data.get(CONF_HOST), e.data.get(CONF_PORT)) for e in self._async_current_entries()}
            found = [f for f in await self._scan() if f not in configured]
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            status, err = await self._check(host, user_input[CONF_PORT], user_input[CONF_TOKEN].strip())
            if err:
                errors["base"] = err
            else:
                dev = status["device"]
                await self.async_set_unique_id(f"{dev['device_id']}_{host}_{user_input[CONF_PORT]}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Heizung ({dev.get('model') or dev['device_id']})",
                    data={CONF_HOST: host, CONF_PORT: user_input[CONF_PORT], CONF_TOKEN: user_input[CONF_TOKEN].strip()},
                )
        host_default, port_default = (found[0] if found else ("", DEFAULT_PORT))
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, host_default)): str,
            vol.Required(CONF_PORT, default=(user_input or {}).get(CONF_PORT, port_default)): int,
            vol.Required(CONF_TOKEN): str,
        })
        hint = ", ".join(f"{h}:{p}" for h, p in found)
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors,
            description_placeholders={"found": f"Gateway gefunden: {hint}. Adresse und Port sind schon eingetragen." if found else ""},
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        """The gateway announced itself on the network. Only the token is still needed."""
        host, port = str(discovery_info.host), int(discovery_info.port or DEFAULT_PORT)
        gateway_id = discovery_info.properties.get("id")
        # Already set up? Match by the announced id first (survives a changed IP address), then by address.
        for entry in self._async_current_entries():
            if (gateway_id and entry.data.get(CONF_GATEWAY_ID) == gateway_id) or (
                entry.data.get(CONF_HOST) == host and entry.data.get(CONF_PORT) == port
            ):
                updates = {CONF_HOST: host, CONF_PORT: port}
                if gateway_id:
                    updates[CONF_GATEWAY_ID] = gateway_id
                if any(entry.data.get(k) != v for k, v in updates.items()):
                    return self.async_update_reload_and_abort(entry, data_updates=updates, reason="already_configured")
                return self.async_abort(reason="already_configured")
        if gateway_id:
            await self.async_set_unique_id(f"gateway_{gateway_id}")     # one open discovery flow per gateway
            self._abort_if_unique_id_configured()
        self._discovered = {CONF_HOST: host, CONF_PORT: port, CONF_GATEWAY_ID: gateway_id}
        self.context["title_placeholders"] = {"name": discovery_info.name.split(".")[0], "host": host}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        host, port = self._discovered[CONF_HOST], self._discovered[CONF_PORT]
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            status, err = await self._check(host, port, token)
            if err:
                errors["base"] = err
            else:
                dev = status["device"]
                await self.async_set_unique_id(f"{dev['device_id']}_{host}_{port}")
                self._abort_if_unique_id_configured()
                data = {CONF_HOST: host, CONF_PORT: port, CONF_TOKEN: token}
                if self._discovered.get(CONF_GATEWAY_ID):
                    data[CONF_GATEWAY_ID] = self._discovered[CONF_GATEWAY_ID]
                return self.async_create_entry(title=f"Heizung ({dev.get('model') or dev['device_id']})", data=data)
        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): str}),
            description_placeholders={"host": host, "port": str(port)},
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            _, err = await self._check(entry.data[CONF_HOST], entry.data[CONF_PORT], user_input[CONF_TOKEN].strip())
            if err:
                errors["base"] = err
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_TOKEN: user_input[CONF_TOKEN].strip()})
        return self.async_show_form(step_id="reauth_confirm", data_schema=vol.Schema({vol.Required(CONF_TOKEN): str}), errors=errors)
