from ipaddress import ip_address
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.viessmann_local.api import GatewayAuthError, GatewayConnectionError
from custom_components.viessmann_local.config_flow import ViessmannConfigFlow

REAL_SCAN = ViessmannConfigFlow._scan

DOMAIN = "viessmann_local"
STATUS = {"device": {"device_id": "20C8", "model": "Vitotronic 200 HO1"}}


def _info(host="192.168.178.50", gid="abc123def456", port=8080):
    return ZeroconfServiceInfo(
        ip_address=ip_address(host), ip_addresses=[ip_address(host)], port=port, hostname="pi.local.",
        type="_viessmann-local._tcp.local.", name="Viessmann Local pi._viessmann-local._tcp.local.",
        properties={"id": gid, "version": "0.1.0", "api": "/api/v1"} if gid else {},
    )


class Gw:
    """Stands in for GatewayClient in the config flow."""
    error = None

    def __init__(self, session, host, port, token):
        self.token = token

    async def get(self, path):
        if Gw.error:
            raise Gw.error
        if self.token != "good":
            raise GatewayAuthError("invalid token")
        return STATUS


SCAN = {"result": []}


@pytest.fixture(autouse=True)
def _gateway():
    Gw.error = None
    SCAN["result"] = []

    async def scan(self):
        return SCAN["result"]

    with patch("custom_components.viessmann_local.config_flow.GatewayClient", Gw), \
         patch("custom_components.viessmann_local.config_flow.ViessmannConfigFlow._scan", scan), \
         patch("custom_components.viessmann_local.async_setup_entry", return_value=True):
        yield


async def _discover(hass, **kw):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_info(**kw))


async def test_discovery_asks_only_for_the_token_and_creates_the_entry(hass):
    result = await _discover(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"] == {"host": "192.168.178.50", "port": "8080"}
    assert list(result["data_schema"].schema) == ["token"]
    done = await hass.config_entries.flow.async_configure(result["flow_id"], {"token": "good"})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert done["data"] == {"host": "192.168.178.50", "port": 8080, "token": "good", "gateway_id": "abc123def456"}
    assert done["title"] == "Heizung (Vitotronic 200 HO1)"


async def test_wrong_token_and_unreachable_gateway_show_errors_then_recover(hass):
    result = await _discover(hass)
    bad = await hass.config_entries.flow.async_configure(result["flow_id"], {"token": "nope"})
    assert bad["type"] is FlowResultType.FORM and bad["errors"] == {"base": "invalid_auth"}
    Gw.error = GatewayConnectionError("down")
    down = await hass.config_entries.flow.async_configure(result["flow_id"], {"token": "good"})
    assert down["errors"] == {"base": "cannot_connect"}
    Gw.error = None
    ok = await hass.config_entries.flow.async_configure(result["flow_id"], {"token": "good"})
    assert ok["type"] is FlowResultType.CREATE_ENTRY


async def test_known_gateway_with_new_ip_updates_the_entry_instead_of_asking_again(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="20C8_192.168.178.50_8080",
                            data={"host": "192.168.178.50", "port": 8080, "token": "good", "gateway_id": "abc123def456"})
    entry.add_to_hass(hass)
    result = await _discover(hass, host="192.168.178.77")
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["host"] == "192.168.178.77"


async def test_manually_added_gateway_is_recognised_by_address_and_gets_its_id(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="20C8_192.168.178.50_8080",
                            data={"host": "192.168.178.50", "port": 8080, "token": "good"})
    entry.add_to_hass(hass)
    result = await _discover(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data["gateway_id"] == "abc123def456" and entry.data["token"] == "good"


async def test_same_gateway_found_twice_opens_only_one_flow(hass):
    first = await _discover(hass)
    second = await _discover(hass)
    assert first["type"] is FlowResultType.FORM
    assert second["type"] is FlowResultType.ABORT


async def test_discovery_without_an_announced_id_still_works(hass):
    result = await _discover(hass, gid=None)
    assert result["type"] is FlowResultType.FORM
    done = await hass.config_entries.flow.async_configure(result["flow_id"], {"token": "good"})
    assert done["type"] is FlowResultType.CREATE_ENTRY and "gateway_id" not in done["data"]


async def test_manual_setup_still_works(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "user"
    done = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "10.0.0.5", "port": 8080, "token": "good"})
    assert done["type"] is FlowResultType.CREATE_ENTRY and done["data"]["host"] == "10.0.0.5"


async def test_manual_form_says_a_gateway_was_found_and_prefills_it(hass):
    SCAN["result"] = [("192.168.178.119", 8080)]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert "192.168.178.119:8080" in result["description_placeholders"]["found"]
    defaults = {str(k): (k.default() if callable(k.default) else k.default) for k in result["data_schema"].schema}
    assert defaults["host"] == "192.168.178.119" and defaults["port"] == 8080


async def test_manual_form_without_a_gateway_in_the_network_has_no_hint(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["description_placeholders"] == {"found": ""}


async def test_manual_form_does_not_offer_a_gateway_that_is_already_set_up(hass):
    MockConfigEntry(domain=DOMAIN, unique_id="x", data={"host": "192.168.178.119", "port": 8080, "token": "good"}).add_to_hass(hass)
    SCAN["result"] = [("192.168.178.119", 8080)]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["description_placeholders"] == {"found": ""}


async def test_a_failing_scan_never_blocks_the_manual_setup(hass):
    flow = ViessmannConfigFlow()
    flow.hass = hass
    with patch("homeassistant.components.zeroconf.async_get_async_instance", side_effect=RuntimeError("no zeroconf")):
        assert await REAL_SCAN(flow) == []
