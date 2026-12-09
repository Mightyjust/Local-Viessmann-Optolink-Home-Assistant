"""Config flow: host, port and token of the local gateway."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import GatewayAuthError, GatewayClient, GatewayError, GatewayNotReady
from .const import DEFAULT_PORT, DOMAIN


class ViessmannConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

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

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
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
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str,
            vol.Required(CONF_PORT, default=(user_input or {}).get(CONF_PORT, DEFAULT_PORT)): int,
            vol.Required(CONF_TOKEN): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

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
