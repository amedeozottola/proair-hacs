"""Climate platform for ProAir: one entity per zone."""
from __future__ import annotations

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ProAirDataUpdateCoordinator

_SUPPORTED_FEATURES = (
    ClimateEntityFeature.TARGET_TEMPERATURE
    | ClimateEntityFeature.TURN_ON
    | ClimateEntityFeature.TURN_OFF
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: ProAirDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        ProAirZoneClimate(coordinator, serial, zone_id)
        for serial, cu in coordinator.data.items()
        for zone_id in cu.zones
    ]
    async_add_entities(entities)


class ProAirZoneClimate(CoordinatorEntity[ProAirDataUpdateCoordinator], ClimateEntity):
    """Climate entity for a single ProAir zone.

    The zone itself only supports on/off and a setpoint: whether the
    terminal is actually heating or cooling is decided at the control
    unit level (IsCooling/OperatingModeCooling), not per zone. So the
    only user-selectable modes are OFF and HEAT_COOL (run whatever the
    control unit is currently configured for).
    """

    _attr_has_entity_name = True
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT_COOL]
    _attr_supported_features = _SUPPORTED_FEATURES
    _attr_target_temperature_step = 0.5
    _attr_min_temp = 15.0
    _attr_max_temp = 30.0

    def __init__(self, coordinator: ProAirDataUpdateCoordinator, serial: str, zone_id: int) -> None:
        super().__init__(coordinator)
        self._serial = serial
        self._zone_id = zone_id
        self._attr_unique_id = f"{serial}_zone_{zone_id}"

    @property
    def _cu(self):
        return self.coordinator.data[self._serial]

    @property
    def _zone(self):
        return self._cu.zones[self._zone_id]

    @property
    def device_info(self) -> DeviceInfo:
        cu = self._cu
        return DeviceInfo(
            identifiers={(DOMAIN, cu.serial)},
            name=cu.name,
            manufacturer="Tecnosystemi",
            model="ProAir",
            sw_version=cu.fw_version,
        )

    @property
    def name(self) -> str | None:
        return self._zone.name

    @property
    def current_temperature(self) -> float | None:
        return self._zone.current_temperature

    @property
    def current_humidity(self) -> float | None:
        return self._zone.current_humidity

    @property
    def target_temperature(self) -> float | None:
        return self._zone.target_temperature

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode.OFF if self._zone.is_off else HVACMode.HEAT_COOL

    async def async_set_temperature(self, **kwargs) -> None:
        temperature = kwargs.get("temperature")
        if temperature is None:
            return
        await self.coordinator.api.async_set_zone(
            self._cu, self._zone, target_temperature=temperature
        )
        await self.coordinator.async_request_refresh()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        await self.coordinator.api.async_set_zone(
            self._cu, self._zone, is_off=(hvac_mode == HVACMode.OFF)
        )
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.HEAT_COOL)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)
