"""Config flow for the ProAir integration."""
from __future__ import annotations

import logging
import uuid
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ProAirApiClient, ProAirAuthError, ProAirConnectionError
from .const import CONF_DEVICE_ID, CONF_PIN, DEFAULT_PIN, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


class ProAirConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the ProAir config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._email: str | None = None
        self._password: str | None = None
        self._device_id: str | None = None
        self._first_cu_serial: str | None = None
        self._reauth_entry: ConfigEntry | None = None

    async def _async_validate_login(self, email: str, password: str, device_id: str) -> ProAirApiClient:
        session = async_get_clientsession(self.hass)
        api = ProAirApiClient(session, email, password, device_id)
        await api.async_login()
        return api

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]
            device_id = uuid.uuid4().hex

            await self.async_set_unique_id(email.lower())
            self._abort_if_unique_id_configured()

            try:
                api = await self._async_validate_login(email, password, device_id)
                home = await api.async_get_home()
            except ProAirAuthError:
                errors["base"] = "invalid_auth"
            except ProAirConnectionError:
                errors["base"] = "cannot_connect"
            else:
                if not home:
                    errors["base"] = "no_control_units"
                else:
                    self._email = email
                    self._password = password
                    self._device_id = device_id
                    self._first_cu_serial = home[0]["Serial"]
                    return await self.async_step_pin()

        return self.async_show_form(step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors)

    async def async_step_pin(self, user_input: dict[str, Any] | None = None) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            pin = user_input[CONF_PIN]
            session = async_get_clientsession(self.hass)
            api = ProAirApiClient(session, self._email, self._password, self._device_id)
            try:
                await api.async_login()
                await api.async_get_cu_state(self._first_cu_serial, pin)
            except ProAirAuthError:
                errors["base"] = "invalid_pin"
            except ProAirConnectionError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=self._email,
                    data={
                        CONF_EMAIL: self._email,
                        CONF_PASSWORD: self._password,
                        CONF_DEVICE_ID: self._device_id,
                        CONF_PIN: pin,
                    },
                )

        schema = vol.Schema({vol.Required(CONF_PIN, default=DEFAULT_PIN): str})
        return self.async_show_form(step_id="pin", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> Any:
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        self._email = entry_data[CONF_EMAIL]
        self._device_id = entry_data[CONF_DEVICE_ID]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            try:
                await self._async_validate_login(self._email, password, self._device_id)
            except ProAirAuthError:
                errors["base"] = "invalid_auth"
            except ProAirConnectionError:
                errors["base"] = "cannot_connect"
            else:
                assert self._reauth_entry is not None
                new_data = {**self._reauth_entry.data, CONF_PASSWORD: password}
                return self.async_update_reload_and_abort(self._reauth_entry, data=new_data)

        schema = vol.Schema({vol.Required(CONF_PASSWORD): str})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"email": self._email or ""},
        )
