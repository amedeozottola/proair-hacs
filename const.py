"""Constants for the ProAir integration."""

DOMAIN = "proair"

CONF_DEVICE_ID = "device_id"
CONF_PIN = "pin"

DEFAULT_PIN = "1234"

BASE_URL = "https://ProAir.azurewebsites.net"
URI_LOGIN = "/api/v1/Login"
URI_GET_HOME = "/api/v1/GetHome"
URI_GET_STATE = "/api/v1/GetCUState"
URI_UPD_CU = "/api/v1/UpdateCUData"
URI_UPD_ZONA = "/api/v1/UpdateZonaData"

BASIC_AUTH_FIXED_USR = "UsrProAir"
BASIC_AUTH_FIXED_PWD = "PwdProAir"
FALLBACK_TOKEN = "Ga5mM61KCm5Bk18lhD5J999jC2Mu0Vaf"
AES_SALT = "ns91wr48"
USER_AGENT = "benincapp"

HTTP_TIMEOUT_S = 15

UPDATE_INTERVAL_SECONDS = 45
