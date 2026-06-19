"""Async client for the ProAir / Tecnosystemi cloud API.

Protocol details (AES scheme, token rotation, write-command envelope,
numeric conversions) are documented and verified against the real
backend in PROAIR_API_NOTES.md at the root of the project.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from dataclasses import dataclass, field

from aiohttp import ClientSession, ClientTimeout
from cryptography.hazmat.primitives import padding as sympadding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import (
    AES_SALT,
    BASIC_AUTH_FIXED_PWD,
    BASIC_AUTH_FIXED_USR,
    BASE_URL,
    FALLBACK_TOKEN,
    HTTP_TIMEOUT_S,
    URI_GET_HOME,
    URI_GET_STATE,
    URI_LOGIN,
    URI_UPD_CU,
    URI_UPD_ZONA,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)

_IV_ZERO = bytes(16)


class ProAirError(Exception):
    """Base error for the ProAir API client."""


class ProAirAuthError(ProAirError):
    """Raised when login fails or the session can no longer be authenticated."""


class ProAirConnectionError(ProAirError):
    """Raised on network-level failures."""


def _aes_key(seed: str) -> bytes:
    return hashlib.sha256(seed.encode("utf-8")).digest()


def _aes_encrypt(plaintext: str, seed: str) -> str:
    key = _aes_key(seed)
    padder = sympadding.PKCS7(128).padder()
    padded = padder.update(plaintext.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(_IV_ZERO)).encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(ciphertext).decode("utf-8")


def _aes_decrypt(b64_ciphertext: str, seed: str) -> str:
    key = _aes_key(seed)
    ciphertext = base64.b64decode(b64_ciphertext)
    decryptor = Cipher(algorithms.AES(key), modes.CBC(_IV_ZERO)).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = sympadding.PKCS7(128).unpadder()
    return (unpadder.update(padded) + unpadder.finalize()).decode("utf-8")


def _rotate_token_value(current_token: str, seed: str) -> str:
    """Decrypt -> increment counter -> re-encrypt. See PROAIR_API_NOTES.md 8.2."""
    decrypted = _aes_decrypt(current_token, seed)
    prefix, _, counter_str = decrypted.rpartition("_")
    if not prefix:
        raise ProAirAuthError(f"Unexpected token format after decrypt: {decrypted!r}")
    new_counter = int(counter_str) + 1
    return _aes_encrypt(f"{prefix}_{new_counter}", seed)


def _raw_to_celsius(value) -> float | None:
    """Convert a 'temperature * 10' field (str or int) to real degrees."""
    if value is None:
        return None
    return float(value) / 10.0


@dataclass
class ZoneData:
    """A single zone of a ProAir control unit."""

    zone_id: int
    name: str
    is_master: bool
    is_off: bool
    current_temperature: float | None
    target_temperature: float | None
    current_humidity: float | None
    serranda: int
    serranda_set: int
    fancoil: int
    fancoil_set: int
    is_crono_mode: bool
    errors: int

    @classmethod
    def from_json(cls, data: dict) -> "ZoneData":
        return cls(
            zone_id=data["ZoneId"],
            name=data.get("Name", ""),
            is_master=bool(data.get("IsMaster", False)),
            is_off=bool(data.get("IsOFF", False)),
            current_temperature=_raw_to_celsius(data.get("Temp")),
            target_temperature=_raw_to_celsius(data.get("SetTemp")),
            current_humidity=_raw_to_celsius(data.get("Umd")),
            serranda=data.get("Serranda", -1),
            serranda_set=data.get("SerrandaSet", -1),
            fancoil=data.get("Fancoil", -1),
            fancoil_set=data.get("FancoilSet", -1),
            is_crono_mode=bool(data.get("IsCronoMode", False)),
            errors=data.get("Errors", 0),
        )


@dataclass
class ControlUnitData:
    """A ProAir control unit (centralina) and its zones."""

    serial: str
    name: str
    fw_version: str
    is_off: bool
    is_cooling: bool
    operating_mode_cooling: int
    num_errors: int
    f_inv: int
    f_est: int
    temp_can: float | None
    zones: dict[int, ZoneData] = field(default_factory=dict)
    pin: str = ""

    @classmethod
    def from_json(cls, data: dict, pin: str) -> "ControlUnitData":
        zones = {
            z["ZoneId"]: ZoneData.from_json(z) for z in data.get("Zones", []) or []
        }
        return cls(
            serial=data["Serial"],
            name=data.get("Name", ""),
            fw_version=data.get("FWVer", ""),
            is_off=bool(data.get("IsOFF", False)),
            is_cooling=bool(data.get("IsCooling", False)),
            operating_mode_cooling=data.get("OperatingModeCooling", 0),
            num_errors=data.get("NumErrors", 0),
            f_inv=data.get("FInv", -1),
            f_est=data.get("FEst", -1),
            temp_can=_raw_to_celsius(data.get("TempCan")),
            zones=zones,
            pin=pin,
        )


class ProAirApiClient:
    """Async client for the ProAir cloud API.

    One instance per account. Reuses the Home Assistant shared aiohttp
    ClientSession (must be passed in, never created locally).
    """

    def __init__(self, session: ClientSession, email: str, password: str, device_id: str) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._device_id = device_id
        self._token: str | None = None
        self._timeout = ClientTimeout(total=HTTP_TIMEOUT_S)

    @property
    def _key_seed(self) -> str:
        return self._device_id[:8] + AES_SALT

    def _rotate_token(self) -> None:
        if not self._token:
            raise ProAirAuthError("No token available: login first")
        self._token = _rotate_token_value(self._token, self._key_seed)

    def _basic_auth_header(self, *, fixed: bool) -> str:
        if fixed:
            raw = f"{BASIC_AUTH_FIXED_USR}:{BASIC_AUTH_FIXED_PWD}"
        else:
            raw = f"{self._email}:{BASIC_AUTH_FIXED_PWD}"
        return "Basic " + base64.b64encode(raw.encode("utf-8")).decode("utf-8")

    def _headers(self, token: str, *, fixed_auth: bool) -> dict:
        return {
            "Authorization": self._basic_auth_header(fixed=fixed_auth),
            "Token": token,
            "Content-Type": "application/json",
            "UserObj-Agent": USER_AGENT,
        }

    async def _request(self, method: str, path: str, token: str, body: dict | None, *, fixed_auth: bool):
        url = f"{BASE_URL}{path}"
        headers = self._headers(token, fixed_auth=fixed_auth)
        try:
            async with self._session.request(
                method, url, headers=headers, json=body, timeout=self._timeout
            ) as resp:
                status = resp.status
                try:
                    payload = await resp.json(content_type=None)
                except (json.JSONDecodeError, ValueError):
                    payload = None
                return status, payload
        except TimeoutError as err:
            raise ProAirConnectionError(f"Timeout calling {path}") from err
        except OSError as err:
            raise ProAirConnectionError(f"Network error calling {path}: {err}") from err

    async def async_login(self) -> None:
        """Authenticate and store the initial (not yet rotated) token."""
        encrypted_pwd = _aes_encrypt(self._password, self._key_seed)
        body = {
            "Username": self._email,
            "Password": encrypted_pwd,
            "DeviceId": self._device_id,
            "Platform": "gcm",
        }
        status, payload = await self._request(
            "POST", URI_LOGIN, FALLBACK_TOKEN, body, fixed_auth=True
        )
        if status != 200 or not payload or "Token" not in payload:
            _LOGGER.debug("Login failed: status=%s payload_keys=%s", status, list(payload or {}))
            raise ProAirAuthError("Login failed: invalid credentials or unexpected response")
        self._token = payload["Token"]

    async def _authenticated_request(self, method: str, path: str, body: dict | None = None, max_retries: int = 3):
        if not self._token:
            raise ProAirAuthError("No token available: login first")

        self._rotate_token()
        attempt = 0
        while True:
            status, payload = await self._request(method, path, self._token, body, fixed_auth=False)
            if status != 401:
                if status != 200:
                    raise ProAirError(f"Unexpected status {status} from {path}: {payload}")
                return payload
            attempt += 1
            if attempt > max_retries:
                raise ProAirAuthError(f"Still 401 after {max_retries} token rotations on {path}")
            self._rotate_token()

    async def async_get_home(self) -> list[dict]:
        """Return the raw list of control units for the account."""
        payload = await self._authenticated_request("GET", URI_GET_HOME)
        if not isinstance(payload, list):
            raise ProAirError(f"Unexpected GetHome response shape: {payload!r}")
        return payload

    async def async_get_cu_state(self, serial: str, pin: str) -> ControlUnitData:
        path = f"{URI_GET_STATE}?cuSerial={serial}&PIN={pin}"
        payload = await self._authenticated_request("GET", path)
        if not isinstance(payload, dict):
            raise ProAirError(f"Unexpected GetCUState response shape: {payload!r}")
        return ControlUnitData.from_json(payload, pin)

    async def async_set_zone(
        self,
        cu: ControlUnitData,
        zone: ZoneData,
        *,
        is_off: bool | None = None,
        target_temperature: float | None = None,
    ) -> None:
        """Send UpdateZonaData. Always echoes the zone's full current state,
        overriding only the fields the caller wants to change (the backend
        has no concept of a partial patch, see PROAIR_API_NOTES.md 8.8.2)."""
        new_is_off = zone.is_off if is_off is None else is_off
        if target_temperature is not None:
            t_set_raw = round(target_temperature * 10)
        else:
            t_set_raw = round((zone.target_temperature or 0) * 10)

        inner_cmd = {
            "c": "upd_zona",
            "id_zona": zone.zone_id,
            "name": zone.name,
            "is_off": 1 if new_is_off else 0,
            "t_set": str(t_set_raw),
            "shu_set": zone.serranda_set,
            "fan_set": zone.fancoil_set,
            "is_crono": 1 if zone.is_crono_mode else 0,
            "pin": cu.pin,
        }
        body = {
            "Serial": cu.serial,
            "Name": cu.name,
            "Pin": cu.pin,
            "ZoneId": zone.zone_id,
            "Cmd": json.dumps(inner_cmd),
        }
        await self._authenticated_request("POST", URI_UPD_ZONA, body)

    async def async_set_cu(self, cu: ControlUnitData, *, is_off: bool | None = None) -> None:
        """Send UpdateCUData. Always echoes the CU's full current state,
        overriding only the fields the caller wants to change."""
        new_is_off = cu.is_off if is_off is None else is_off

        inner_cmd = {
            "c": "upd_cu",
            "pin": cu.pin,
            "is_off": 1 if new_is_off else 0,
            "is_cool": 1 if cu.is_cooling else 0,
            "cool_mod": cu.operating_mode_cooling,
            "t_can": round((cu.temp_can or 0) * 10),
            "f_inv": cu.f_inv,
            "f_est": cu.f_est,
        }
        body = {
            "Serial": cu.serial,
            "Name": cu.name,
            "Pin": cu.pin,
            "Cmd": json.dumps(inner_cmd),
        }
        await self._authenticated_request("POST", URI_UPD_CU, body)
