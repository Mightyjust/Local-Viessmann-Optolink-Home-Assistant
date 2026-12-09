"""Binary sensors: burner, pumps, fault and gateway connection."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ViessmannConfigEntry
from .coordinator import ViessmannCoordinator
from .entity import ViessmannEntity

PUMPS = ("heating_pump_m2", "dhw_charge_pump", "circulation_pump", "internal_pump")


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry, add: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    known = set((c.data or {}).get("values", {}))
    entities: list[BinarySensorEntity] = [PumpSensor(c, name) for name in PUMPS if name in known]
    entities += [BurnerSensor(c), FaultSensor(c), ConnectionSensor(c)]
    add(entities)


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
