"""DataUpdateCoordinator for the ProAir integration."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ControlUnitData, ProAirApiClient, ProAirAuthError, ProAirConnectionError, ProAirError
from .const import CONF_PIN, DEFAULT_PIN, UPDATE_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)


class ProAirDataUpdateCoordinator(DataUpdateCoordinator[dict[str, ControlUnitData]]):
    """Fetches GetHome + GetCUState for every control unit on the account."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry, api: ProAirApiClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name="proair",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_SECONDS),
        )
        self.api = api
        self._pin = config_entry.data.get(CONF_PIN, DEFAULT_PIN)
        self._logged_in = False

    async def _async_update_data(self) -> dict[str, ControlUnitData]:
        try:
            if not self._logged_in:
                await self.api.async_login()
                self._logged_in = True

            try:
                home = await self.api.async_get_home()
            except ProAirAuthError:
                # Token/session no longer valid: try one fresh login before
                # giving up and asking the user to re-authenticate.
                self._logged_in = False
                await self.api.async_login()
                self._logged_in = True
                home = await self.api.async_get_home()

            control_units: dict[str, ControlUnitData] = {}
            for entry in home:
                serial = entry.get("Serial")
                if not serial:
                    continue
                control_units[serial] = await self.api.async_get_cu_state(serial, self._pin)
            return control_units
        except ProAirAuthError as err:
            self._logged_in = False
            raise ConfigEntryAuthFailed("ProAir authentication failed") from err
        except (ProAirConnectionError, ProAirError) as err:
            raise UpdateFailed(f"Error communicating with ProAir API: {err}") from err
