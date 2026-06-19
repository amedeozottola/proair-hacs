"""Switch platform for ProAir: whole-system (control unit) power."""
from __future__ import annotations

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ProAirDataUpdateCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: ProAirDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        ProAirCuPowerSwitch(coordinator, serial) for serial in coordinator.data
    )


class ProAirCuPowerSwitch(CoordinatorEntity[ProAirDataUpdateCoordinator], SwitchEntity):
    """Power switch for an entire ProAir control unit (all zones)."""

    _attr_has_entity_name = True
    _attr_name = "Power"
    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator: ProAirDataUpdateCoordinator, serial: str) -> None:
        super().__init__(coordinator)
        self._serial = serial
        self._attr_unique_id = f"{serial}_power"

    @property
    def _cu(self):
        return self.coordinator.data[self._serial]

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
    def is_on(self) -> bool:
        return not self._cu.is_off

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.api.async_set_cu(self._cu, is_off=False)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.api.async_set_cu(self._cu, is_off=True)
        await self.coordinator.async_request_refresh()
