from datetime import date, timedelta
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.viessmann_local.api import GatewayRejected


def _val(name, value, label=None):
    v = {"name": name, "value": value, "available": True, "valid": True, "stale": False, "status": "tested"}
    if label:
        v["value_label"] = label
    return v


def _slots(*pairs):
    return {"slots": [{"on": a, "off": b} for a, b in pairs], "valid": True, "stale": False, "status": "tested"}


def _program(label, slots, writable=True):
    return {"label": label, "writable": writable, "status": "tested", "days": {d: _slots(*slots) for d in ("mo", "di", "mi", "do", "fr", "sa", "so")}}


class FakeClient:
    base_url = "http://gateway.test:8080"

    def __init__(self, *a, **k):
        self.calls = []
        self.reject = False
        self.values_override = {}
        self.holiday = {"m2": {"label": "Heizkreis M2", "start": None, "end": None, "set": False, "known": True, "valid": True, "stale": False}}

    async def get(self, path):
        return {
            "/device": {"model": "Vitotronic 200 HO1", "manufacturer": "Viessmann"},
            "/capabilities": {
                "writes_enabled": True,
                "consumption_litres_configured": True,
                "writable_datapoints": [
                    {"name": "party_m2", "label": "Partybetrieb M2", "min": 0, "max": 1, "step": 1, "writable_now": True, "enum": {"0": "Aus", "1": "Ein"}},
                    {"name": "economy_m2", "label": "Sparbetrieb M2", "min": 0, "max": 1, "step": 1, "writable_now": True, "enum": {"0": "Aus", "1": "Ein"}},
                    {"name": "operating_mode_m2", "label": "Betriebsart M2", "min": 0, "max": 2, "step": 1, "writable_now": True,
                     "enum": {"0": "Abschaltbetrieb", "1": "Nur Warmwasser", "2": "Heizen und Warmwasser"}},
                    {"name": "party_setpoint_m2", "label": "Party-Raumtemperatur Soll M2", "unit": "°C", "min": 10, "max": 30, "step": 1, "writable_now": True, "enum": None},
                    {"name": "room_setpoint_normal_m2", "label": "Raum-Solltemperatur normal M2", "unit": "°C", "min": 10, "max": 30, "step": 1, "writable_now": True, "enum": None},
                    {"name": "dhw_setpoint", "label": "Warmwasser-Solltemperatur", "unit": "°C", "min": 30, "max": 60, "step": 1, "writable_now": True, "enum": None},
                ],
            },
            "/heating-circuits": {"m2": {"party": {"name": "party_m2"}, "economy": {"name": "economy_m2"},
                                         "operating_mode": {"name": "operating_mode_m2"}, "party_setpoint": {"name": "party_setpoint_m2"},
                                         "room_setpoint_normal": {"name": "room_setpoint_normal_m2"}, "pump": {"name": "heating_pump_m2"}}},
            "/hot-water": {"temperature": {"name": "dhw_temp"}, "setpoint": {"name": "dhw_setpoint"}, "charge_pump": {"name": "dhw_charge_pump"}},
        }[path]

    async def fetch_all(self):
        data = self._data()
        data["values"].update(self.values_override)
        return data

    def _data(self):
        return {
            "values": {"outside_temp": _val("outside_temp", 1.0), "party_m2": _val("party_m2", 0, "Aus"),
                       "economy_m2": _val("economy_m2", 0, "Aus"), "operating_mode_m2": _val("operating_mode_m2", 2, "Heizen und Warmwasser"),
                       "party_setpoint_m2": _val("party_setpoint_m2", 24), "room_setpoint_normal_m2": _val("room_setpoint_normal_m2", 21),
                       "heating_pump_m2": _val("heating_pump_m2", 1), "dhw_temp": _val("dhw_temp", 48.5),
                       "dhw_setpoint": _val("dhw_setpoint", 55), "dhw_charge_pump": _val("dhw_charge_pump", 0)},
            "burner": {"active": {"available": True, "valid": True, "stale": False, "value": False}},
            "faults": {"available": True, "stale": False, "active": False},
            "status": {"version": "0.1.0", "connection": {"connected": True}},
            "consumption": {"total": {"liters": 1.5, "kwh": 15}},
            "schedules": {"m2_heating": _program("Heizung M2", [("06:00", "08:00"), ("17:00", "22:00")]),
                          "hot_water": _program("Warmwasser", [("02:30", "08:00")])},
            "holiday": self.holiday,
        }

    async def patch(self, path, body):
        self.calls.append(("PATCH", path, body))
        if self.reject:
            raise GatewayRejected("nicht erlaubt")

    async def put(self, path, body):
        self.calls.append(("PUT", path, body))
        if self.reject:
            raise GatewayRejected("nicht erlaubt")


@pytest.fixture
async def setup(hass: HomeAssistant):
    client = FakeClient()
    entry = MockConfigEntry(domain="viessmann_local", unique_id="20C8", data={"host": "gateway.test", "port": 8080, "token": "t"})
    entry.add_to_hass(hass)
    with patch("custom_components.viessmann_local.GatewayClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield hass, client


def _id(hass, domain, name_part):
    ids = [s.entity_id for s in hass.states.async_all(domain) if name_part in s.entity_id]
    assert len(ids) == 1, (domain, name_part, ids)
    return ids[0]


async def test_party_and_economy_are_switches_not_selects(setup):
    hass, client = setup
    assert _id(hass, "switch", "partybetrieb") and _id(hass, "switch", "sparbetrieb")
    assert not [s for s in hass.states.async_all("select") if "party" in s.entity_id or "spar" in s.entity_id]
    assert _id(hass, "select", "betriebsart")            # the operating mode stays a select
    party = _id(hass, "switch", "partybetrieb")
    assert hass.states.get(party).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": party}, blocking=True)
    assert ("PATCH", "/heating-circuits/m2", {"party": 1}) in client.calls
    await hass.services.async_call("switch", "turn_off", {"entity_id": party}, blocking=True)
    assert ("PATCH", "/heating-circuits/m2", {"party": 0}) in client.calls


async def test_rejected_switch_write_raises(setup):
    hass, client = setup
    client.reject = True
    with pytest.raises(HomeAssistantError, match="abgelehnt"):
        await hass.services.async_call("switch", "turn_on", {"entity_id": _id(hass, "switch", "sparbetrieb")}, blocking=True)


async def test_schedule_sensor_shows_today_and_week(setup):
    hass, _ = setup
    state = hass.states.get(_id(hass, "sensor", "zeitprogramm_heizung"))
    assert state.state == "06:00-08:00, 17:00-22:00"
    assert state.attributes["mo"] == "06:00-08:00, 17:00-22:00" and state.attributes["writable"] is True
    assert hass.states.get(_id(hass, "sensor", "zeitprogramm_warmwasser")).state == "02:30-08:00"


async def test_set_schedule_service_writes_each_day_in_order(setup):
    hass, client = setup
    entity = _id(hass, "sensor", "zeitprogramm_heizung")
    await hass.services.async_call(
        "viessmann_local", "set_schedule",
        {"entity_id": entity, "days": ["fr", "mo", "sa"], "slots": [{"on": "07:00", "off": "09:00"}]}, blocking=True)
    puts = [c for c in client.calls if c[0] == "PUT"]
    assert [c[1] for c in puts] == ["/schedules/m2_heating/mo", "/schedules/m2_heating/fr", "/schedules/m2_heating/sa"]
    assert all(c[2] == {"slots": [{"on": "07:00", "off": "09:00"}]} for c in puts)


async def test_set_schedule_rejects_more_than_four_windows(setup):
    hass, client = setup
    five = [{"on": f"0{i}:00", "off": f"0{i}:30"} for i in range(5)]
    with pytest.raises(Exception):
        await hass.services.async_call("viessmann_local", "set_schedule",
                                       {"entity_id": _id(hass, "sensor", "zeitprogramm_heizung"), "days": ["mo"], "slots": five}, blocking=True)
    assert not client.calls


async def test_set_schedule_reports_partial_progress(setup):
    hass, client = setup
    original = client.put

    async def fail_on_second(path, body):
        if path.endswith("/di"):
            raise GatewayRejected("Zeitfenster ungültig")
        await original(path, body)

    client.put = fail_on_second
    with pytest.raises(HomeAssistantError, match="Bereits geschrieben: mo"):
        await hass.services.async_call("viessmann_local", "set_schedule",
                                       {"entity_id": _id(hass, "sensor", "zeitprogramm_heizung"), "days": ["mo", "di"], "slots": []}, blocking=True)


async def test_holiday_entity_state_and_services(setup):
    hass, client = setup
    entity = _id(hass, "binary_sensor", "ferienprogramm")
    assert hass.states.get(entity).state == "off"
    await hass.services.async_call("viessmann_local", "set_holiday",
                                   {"entity_id": entity, "start_date": "2026-12-20", "end_date": "2026-12-22"}, blocking=True)
    assert ("PUT", "/holiday/m2", {"start": "2026-12-20", "end": "2026-12-22"}) in client.calls
    await hass.services.async_call("viessmann_local", "clear_holiday", {"entity_id": entity}, blocking=True)
    assert ("PUT", "/holiday/m2", {"clear": True}) in client.calls


async def test_holiday_is_on_only_between_departure_and_return(setup):
    hass, client = setup
    today = dt_util.now().date()
    entity = _id(hass, "binary_sensor", "ferienprogramm")
    for start, end, expected in (
        (today - timedelta(days=1), today + timedelta(days=1), "on"),
        (today, today, "on"),
        (today + timedelta(days=2), today + timedelta(days=4), "off"),
        (today - timedelta(days=4), today - timedelta(days=2), "off"),
    ):
        client.holiday["m2"].update({"set": True, "start": start.isoformat(), "end": end.isoformat()})
        entry = hass.config_entries.async_entries("viessmann_local")[0]
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
        state = hass.states.get(entity)
        assert state.state == expected, (start, end)
        assert state.attributes["start_date"] == start.isoformat()


async def test_climate_shows_state_and_has_no_room_temperature(setup):
    hass, _ = setup
    state = hass.states.get(_id(hass, "climate", "heizkreis_m2"))
    assert state.state == "heat"
    assert state.attributes["temperature"] == 21
    assert state.attributes["hvac_action"] == "heating"          # heating pump runs
    assert state.attributes["preset_mode"] == "none"
    assert state.attributes.get("current_temperature") is None    # the plant has no room sensor
    assert (state.attributes["min_temp"], state.attributes["max_temp"]) == (10, 30)


async def test_climate_writes_setpoint_mode_and_presets(setup):
    hass, client = setup
    cid = _id(hass, "climate", "heizkreis_m2")
    call = lambda svc, **d: hass.services.async_call("climate", svc, {"entity_id": cid, **d}, blocking=True)
    await call("set_temperature", temperature=22)
    await call("set_hvac_mode", hvac_mode="off")
    await call("set_hvac_mode", hvac_mode="heat")
    await call("set_preset_mode", preset_mode="party")
    await call("set_preset_mode", preset_mode="eco")
    assert [c for c in client.calls if c[0] == "PATCH"] == [
        ("PATCH", "/heating-circuits/m2", {"room_setpoint_normal": 22}),
        ("PATCH", "/heating-circuits/m2", {"operating_mode": 1}),      # off = "Nur Warmwasser": hot water keeps running
        ("PATCH", "/heating-circuits/m2", {"operating_mode": 2}),
        ("PATCH", "/heating-circuits/m2", {"party": 1}),
        ("PATCH", "/heating-circuits/m2", {"economy": 1}),
    ]


async def test_climate_during_party_shows_and_changes_the_party_setpoint_and_can_end_it(setup):
    hass, client = setup
    client.values_override = {"party_m2": _val("party_m2", 1, "Ein")}
    cid = _id(hass, "climate", "heizkreis_m2")
    await hass.config_entries.async_entries("viessmann_local")[0].runtime_data.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(cid)
    assert state.attributes["preset_mode"] == "party" and state.attributes["temperature"] == 24
    await hass.services.async_call("climate", "set_temperature", {"entity_id": cid, "temperature": 25}, blocking=True)
    await hass.services.async_call("climate", "set_preset_mode", {"entity_id": cid, "preset_mode": "none"}, blocking=True)
    assert ("PATCH", "/heating-circuits/m2", {"party_setpoint": 25}) in client.calls
    assert ("PATCH", "/heating-circuits/m2", {"party": 0}) in client.calls


async def test_climate_mode_off_and_external_program(setup):
    hass, client = setup
    cid = _id(hass, "climate", "heizkreis_m2")
    entry = hass.config_entries.async_entries("viessmann_local")[0]
    for code, label, expected in ((1, "Nur Warmwasser", "off"), (0, "Abschaltbetrieb", "off"), (3, "Externes Programm (Code 3)", "unknown")):
        client.values_override = {"operating_mode_m2": _val("operating_mode_m2", code, label)}
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get(cid).state == expected, code


async def test_climate_rejected_write_raises(setup):
    hass, client = setup
    client.reject = True
    with pytest.raises(HomeAssistantError, match="abgelehnt"):
        await hass.services.async_call("climate", "set_temperature", {"entity_id": _id(hass, "climate", "heizkreis_m2"), "temperature": 23}, blocking=True)


async def test_water_heater_shows_temperatures_and_sets_the_target_only(setup):
    hass, client = setup
    wh = _id(hass, "water_heater", "warmwasser")
    state = hass.states.get(wh)
    assert state.attributes["current_temperature"] == 48.5 and state.attributes["temperature"] == 55
    assert state.state == "idle"                                  # charge pump is off
    assert (state.attributes["min_temp"], state.attributes["max_temp"]) == (30, 60)
    assert "operation_list" not in state.attributes or not state.attributes["operation_list"]
    await hass.services.async_call("water_heater", "set_temperature", {"entity_id": wh, "temperature": 52}, blocking=True)
    assert ("PATCH", "/hot-water", {"setpoint": 52}) in client.calls
    client.values_override = {"dhw_charge_pump": _val("dhw_charge_pump", 1)}
    await hass.config_entries.async_entries("viessmann_local")[0].runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(wh).state == "heating"


async def test_read_only_gateway_gives_read_only_climate(hass):
    client = FakeClient()
    orig = client.get

    async def get(path):
        d = await orig(path)
        return {**d, "writes_enabled": False} if path == "/capabilities" else d
    client.get = get
    entry = MockConfigEntry(domain="viessmann_local", unique_id="20C8", data={"host": "gateway.test", "port": 8080, "token": "t"})
    entry.add_to_hass(hass)
    with patch("custom_components.viessmann_local.GatewayClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    cid = _id(hass, "climate", "heizkreis_m2")
    assert hass.states.get(cid).attributes["supported_features"] == 0
    assert hass.states.get(_id(hass, "water_heater", "warmwasser")).attributes["supported_features"] == 0


async def test_climate_action_is_idle_when_the_pump_stands_still(setup):
    hass, client = setup
    client.values_override = {"heating_pump_m2": _val("heating_pump_m2", 0)}
    await hass.config_entries.async_entries("viessmann_local")[0].runtime_data.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(_id(hass, "climate", "heizkreis_m2"))
    assert state.state == "heat" and state.attributes["hvac_action"] == "idle"
