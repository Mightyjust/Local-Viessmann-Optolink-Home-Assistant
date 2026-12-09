"""Binary sensors: burner, pumps, fault and gateway connection."""
from __future__ import annotations

from datetime import date
from typing import Any

import voluptuous as vol
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import ViessmannConfigEntry
from .api import GatewayError, GatewayRejected
from .coordinator import ViessmannCoordinator
from .entity import ViessmannEntity

PUMPS = ("heating_pump_m2", "dhw_charge_pump", "internal_pump")


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry, add: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    known = set((c.data or {}).get("values", {}))
    entities: list[BinarySensorEntity] = [PumpSensor(c, name) for name in PUMPS if name in known]
    entities += [BurnerSensor(c), FaultSensor(c), ConnectionSensor(c)]
    holiday = (c.data or {}).get("holiday") or {}
    entities += [HolidaySensor(c, cid, h.get("label", cid)) for cid, h in holiday.items()]
    add(entities)

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "set_holiday", {vol.Required("start_date"): cv.date, vol.Required("end_date"): cv.date}, "async_set_holiday",
    )
    platform.async_register_entity_service("clear_holiday", {}, "async_clear_holiday")


class PumpSensor(ViessmannEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: ViessmannCoordinator, name: str) -> None:
        super().__init__(coordinator, name)
        self.entity_description = BinarySensorEntityDescription(key=name, translation_key=name)

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.usable(self._key)

    @property
    def is_on(self) -> bool | None:
        v = self.coordinator.value(self._key)
        return None if not v else bool(v.get("value"))


class BurnerSensor(ViessmannEntity, BinarySensorEntity):
    """Derived by the gateway from the burner runtime counter (rises while the burner runs)."""
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: ViessmannCoordinator) -> None:
        super().__init__(coordinator, "burner_active")
        self.entity_description = BinarySensorEntityDescription(key="burner_active", translation_key="burner_active")

    @property
    def _active(self) -> dict:
        return ((self.coordinator.data or {}).get("burner") or {}).get("active") or {}

    @property
    def available(self) -> bool:
        a = self._active
        return super().available and bool(a.get("available") and a.get("valid") and not a.get("stale"))

    @property
    def is_on(self) -> bool | None:
        v = self._active.get("value")
        return None if v is None else bool(v)

    @property
    def extra_state_attributes(self) -> dict:
        b = (self.coordinator.data or {}).get("burner") or {}
        return {"derived": True, "active_for_s": b.get("active_for_s"), "last_cycle_s": b.get("last_cycle_s")}


class FaultSensor(ViessmannEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: ViessmannCoordinator) -> None:
        super().__init__(coordinator, "fault")
        self.entity_description = BinarySensorEntityDescription(key="fault", translation_key="fault")

    @property
    def _faults(self) -> dict:
        return (self.coordinator.data or {}).get("faults") or {}

    @property
    def available(self) -> bool:
        f = self._faults
        return super().available and bool(f.get("available") and not f.get("stale"))

    @property
    def is_on(self) -> bool | None:
        return self._faults.get("active")

    @property
    def extra_state_attributes(self) -> dict:
        return {"note": self._faults.get("note")}


class ConnectionSensor(ViessmannEntity, BinarySensorEntity):
    """Whether the gateway currently talks to the heating (not whether HA reaches the gateway)."""
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: ViessmannCoordinator) -> None:
        super().__init__(coordinator, "heating_link")
        self.entity_description = BinarySensorEntityDescription(key="heating_link", translation_key="heating_link")

    @property
    def is_on(self) -> bool | None:
        conn = ((self.coordinator.data or {}).get("status") or {}).get("connection") or {}
        return conn.get("connected")


class HolidaySensor(ViessmannEntity, BinarySensorEntity):
    """On while the holiday program of the heating circuit is running (start day to return day).

    Set or remove it with the services `viessmann_local.set_holiday` and `viessmann_local.clear_holiday`.
    """

    _attr_icon = "mdi:airplane"

    def __init__(self, coordinator: ViessmannCoordinator, circuit_id: str, label: str) -> None:
        super().__init__(coordinator, f"holiday_{circuit_id}")
        self._cid = circuit_id
        self._attr_name = f"Ferienprogramm {label}"

    @property
    def _h(self) -> dict:
        return ((self.coordinator.data or {}).get("holiday") or {}).get(self._cid) or {}

    @property
    def available(self) -> bool:
        h = self._h
        return super().available and bool(h.get("known") and h.get("valid") and not h.get("stale"))

    @staticmethod
    def _day(text: str | None) -> date | None:
        try:
            return date.fromisoformat(text) if text else None
        except ValueError:
            return None

    @property
    def is_on(self) -> bool | None:
        h = self._h
        if not h.get("known"):
            return None
        start, end = self._day(h.get("start")), self._day(h.get("end"))
        if not h.get("set") or start is None or end is None:
            return False
        return start <= dt_util.now().date() <= end

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        h = self._h
        return {"set": bool(h.get("set")), "start_date": h.get("start"), "end_date": h.get("end")}

    async def _send(self, body: dict) -> None:
        try:
            await self.coordinator.client.put(f"/holiday/{self._cid}", body)
        except GatewayRejected as err:
            raise HomeAssistantError(f"Heizung hat die Änderung abgelehnt: {err}") from err
        except GatewayError as err:
            raise HomeAssistantError(f"Gateway nicht erreichbar: {err}") from err
        finally:
            await self.coordinator.async_request_refresh()

    async def async_set_holiday(self, start_date: date, end_date: date) -> None:
        await self._send({"start": start_date.isoformat(), "end": end_date.isoformat()})

    async def async_clear_holiday(self) -> None:
        await self._send({"clear": True})
