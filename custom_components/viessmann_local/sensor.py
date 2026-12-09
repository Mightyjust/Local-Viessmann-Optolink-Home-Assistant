"""Sensors: temperatures, counters, settings and the calculated consumption."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfTemperature, UnitOfTime, UnitOfVolume
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.util import dt as dt_util

from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ViessmannConfigEntry
from .api import GatewayError, GatewayRejected
from .const import DAYS
from .coordinator import ViessmannCoordinator
from .entity import ViessmannEntity


@dataclass(frozen=True, kw_only=True)
class ViessmannSensorDescription(SensorEntityDescription):
    """`key` is the datapoint name of the gateway profile."""
    scale: float = 1.0
    precision: int | None = None


TEMP = dict(device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            state_class=SensorStateClass.MEASUREMENT)

SENSORS: tuple[ViessmannSensorDescription, ...] = (
    ViessmannSensorDescription(key="outside_temp", translation_key="outside_temp", suggested_display_precision=1, **TEMP),
    ViessmannSensorDescription(key="boiler_temp", translation_key="boiler_temp", suggested_display_precision=1, **TEMP),
    ViessmannSensorDescription(key="boiler_setpoint", translation_key="boiler_setpoint", suggested_display_precision=1, **TEMP),
    ViessmannSensorDescription(key="flow_temp_m2", translation_key="flow_temp_m2", suggested_display_precision=1, **TEMP),
    ViessmannSensorDescription(key="dhw_temp", translation_key="dhw_temp", suggested_display_precision=1, **TEMP),
    ViessmannSensorDescription(key="flue_gas_temp", translation_key="flue_gas_temp", suggested_display_precision=1, **TEMP),
    ViessmannSensorDescription(key="dhw_setpoint", translation_key="dhw_setpoint", entity_category=EntityCategory.DIAGNOSTIC,
                               device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS),
    ViessmannSensorDescription(key="room_setpoint_normal_m2", translation_key="room_setpoint_normal_m2", entity_category=EntityCategory.DIAGNOSTIC,
                               device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS),
    ViessmannSensorDescription(key="room_setpoint_reduced_m2", translation_key="room_setpoint_reduced_m2", entity_category=EntityCategory.DIAGNOSTIC,
                               entity_registry_enabled_default=False,
                               device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS),
    ViessmannSensorDescription(key="heating_curve_slope_m2", translation_key="heating_curve_slope_m2",
                               entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False),
    ViessmannSensorDescription(key="heating_curve_level_m2", translation_key="heating_curve_level_m2",
                               entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False),
    ViessmannSensorDescription(key="operating_mode_m2", translation_key="operating_mode_m2", entity_category=EntityCategory.DIAGNOSTIC),
    ViessmannSensorDescription(key="burner_runtime_s", translation_key="burner_runtime", scale=1 / 3600, precision=1,
                               device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.HOURS,
                               state_class=SensorStateClass.TOTAL_INCREASING),
    # The meaning of this counter on this device is not confirmed at the display yet: off by default.
    ViessmannSensorDescription(key="burner_starts", translation_key="burner_starts", entity_registry_enabled_default=False,
                               state_class=SensorStateClass.TOTAL_INCREASING),
)


@dataclass(frozen=True, kw_only=True)
class ConsumptionDescription(SensorEntityDescription):
    field: str


CONSUMPTION: tuple[ConsumptionDescription, ...] = (
    ConsumptionDescription(key="oil_total", translation_key="oil_total", field="liters", suggested_display_precision=1,
                           device_class=SensorDeviceClass.VOLUME, native_unit_of_measurement=UnitOfVolume.LITERS,
                           state_class=SensorStateClass.TOTAL_INCREASING),
    ConsumptionDescription(key="energy_total", translation_key="energy_total", field="kwh", suggested_display_precision=0,
                           device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                           state_class=SensorStateClass.TOTAL_INCREASING),
)


async def async_setup_entry(hass: HomeAssistant, entry: ViessmannConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known = set((coordinator.data or {}).get("values", {}))
    entities: list[SensorEntity] = [ViessmannSensor(coordinator, d) for d in SENSORS if d.key in known]
    if coordinator.capabilities.get("consumption_litres_configured"):
        entities += [ConsumptionSensor(coordinator, d) for d in CONSUMPTION]
    schedules = (coordinator.data or {}).get("schedules") or {}
    entities += [ScheduleSensor(coordinator, pid, prog.get("label", pid)) for pid, prog in schedules.items()]
    add(entities)

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "set_schedule",
        {
            vol.Required("days"): vol.All(cv.ensure_list, [vol.In(DAYS)], vol.Length(min=1)),
            vol.Required("slots"): vol.All(
                cv.ensure_list,
                [vol.Schema({vol.Required("on"): cv.string, vol.Required("off"): cv.string})],
                vol.Length(max=4),
            ),
        },
        "async_set_schedule",
    )


class ViessmannSensor(ViessmannEntity, SensorEntity):
    entity_description: ViessmannSensorDescription

    def __init__(self, coordinator: ViessmannCoordinator, description: ViessmannSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.usable(self._key)

    @property
    def native_value(self) -> Any:
        v = self.coordinator.value(self._key)
        if not v or v.get("value") is None:
            return None
        if self._key == "operating_mode_m2":
            return v.get("value_label") or str(v["value"])
        value = v["value"]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = value * self.entity_description.scale
            if self.entity_description.precision is not None:
                value = round(value, self.entity_description.precision)
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        v = self.coordinator.value(self._key)
        if not v:
            return None
        attrs = {"verification_status": v.get("status")}
        if v.get("label_verified") is False:
            attrs["label_verified"] = False
        return attrs


class ConsumptionSensor(ViessmannEntity, SensorEntity):
    """Calculated from the burner runtime and the configured nozzle flow. An estimate, not a measurement."""
    entity_description: ConsumptionDescription

    def __init__(self, coordinator: ViessmannCoordinator, description: ConsumptionDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        cons = (self.coordinator.data or {}).get("consumption") or {}
        return (cons.get("total") or {}).get(self.entity_description.field)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"calculated": True, "basis": "Brennerlaufzeit x Öldurchsatz (Schätzung)"}


class ScheduleSensor(ViessmannEntity, SensorEntity):
    """Today's switching windows of one weekly program. The whole week is in the attributes.

    Change it with the `viessmann_local.set_schedule` service (the gateway validates, writes and reads back).
    """

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: ViessmannCoordinator, program_id: str, label: str) -> None:
        super().__init__(coordinator, f"schedule_{program_id}")
        self._pid = program_id
        self._attr_name = f"Zeitprogramm {label}"

    @property
    def _program(self) -> dict:
        return ((self.coordinator.data or {}).get("schedules") or {}).get(self._pid) or {}

    @staticmethod
    def _text(slots: list[dict] | None) -> str | None:
        if slots is None:
            return None
        return ", ".join(f"{s['on']}-{s['off']}" for s in slots) if slots else "aus"

    @property
    def available(self) -> bool:
        return super().available and bool(self._program)

    @property
    def native_value(self) -> str | None:
        day = DAYS[dt_util.now().weekday()]
        return self._text(((self._program.get("days") or {}).get(day) or {}).get("slots"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        days = self._program.get("days") or {}
        attrs: dict[str, Any] = {d: self._text((days.get(d) or {}).get("slots")) for d in DAYS}
        attrs["writable"] = bool(self._program.get("writable"))
        attrs["verification_status"] = self._program.get("status")
        return attrs

    async def async_set_schedule(self, days: list[str], slots: list[dict[str, str]]) -> None:
        """Write the same switching windows to the given days. Each day is verified by reading it back."""
        done: list[str] = []
        try:
            for day in DAYS:                       # keep a stable Monday-first order whatever the caller sent
                if day in days:
                    await self.coordinator.client.put(f"/schedules/{self._pid}/{day}", {"slots": slots})
                    done.append(day)
        except GatewayRejected as err:
            note = f" Bereits geschrieben: {', '.join(done)}." if done else ""
            raise HomeAssistantError(f"Heizung hat die Änderung abgelehnt: {err}.{note}") from err
        except GatewayError as err:
            raise HomeAssistantError(f"Gateway nicht erreichbar: {err}") from err
        finally:
            await self.coordinator.async_request_refresh()
