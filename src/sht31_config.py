"""
SHT31 config file.
"""

import socket

import munch

from src import site_config
from src import sht31_settings

ALIAS = "sht31"

# unit test parameters
UNIT_TEST_ZONE = 99
UNIT_TEST_SEED = 0x7F
UNIT_TEST_ENV_KEY = "SHT31_REMOTE_IP_ADDRESS_" + str(UNIT_TEST_ZONE)
FLASK_PORT = 5000  # note: ports below 1024 require root access on Linux
UNIT_TEST_FLASK_PORT = 5000
FLASK_USE_HTTPS = False  # HTTPS requires a cert to be installed.
FLASK_DEBUG_MODE = False  # True to enable flask debugging mode
if FLASK_USE_HTTPS:
    # Import ssl_certificate module for generating certificates
    from src import ssl_certificate

    # Try to use generated SSL certificate, fallback to adhoc if needed
    FLASK_SSL_CERT = ssl_certificate.get_ssl_context(
        cert_file="sht31_server.crt",
        key_file="sht31_server.key",
        fallback_to_adhoc=True,
    )
    FLASK_KWARGS = {"ssl_context": FLASK_SSL_CERT}
    FLASK_URL_PREFIX = "https://"
else:
    FLASK_SSL_CERT = None  # adhoc
    FLASK_KWARGS = {}
    FLASK_URL_PREFIX = "http://"

# diagnostic parameters
flask_folder = munch.Munch()
flask_folder.production = "/data"
flask_folder.unit_test = "/unit"
flask_folder.diag = "/diag"
flask_folder.clear_diag = "/clear_diag"
flask_folder.enable_heater = "/enable_heater"
flask_folder.disable_heater = "/disable_heater"
flask_folder.soft_reset = "/soft_reset"
flask_folder.reset = "/reset"
flask_folder.i2c_recovery = "/i2c_recovery"
flask_folder.i2c_detect = "/i2c_detect"
flask_folder.i2c_detect_0 = "/i2c_detect/0"
flask_folder.i2c_detect_1 = "/i2c_detect/1"
flask_folder.i2c_logic_levels = "/i2c_logic_levels"
flask_folder.i2c_bus_health = "/i2c_bus_health"
flask_folder.print_block_list = "/print_block_list"
flask_folder.clear_block_list = "/clear_block_list"

# SHT31 API field names
API_MEASUREMENT_CNT = "measurements"
API_TEMPC_MEAN = "Temp(C) mean"
API_TEMPC_STD = "Temp(C) std"
API_TEMPF_MEAN = "Temp(F) mean"
API_TEMPF_STD = "Temp(F) std"
API_HUMIDITY_MEAN = "Humidity(%RH) mean"
API_HUMIDITY_STD = "Humidity(%RH) std"
API_RSSI_MEAN = "rssi(dBm) mean"
API_RSSI_STD = "rssi(dBm) std"

# SHT31D config
I2C_BUS = 1  # 0 = /dev/i2c-0 (port I2C0), 1 = /dev/i2c-1 (port I2C1)
# NOTE: SHT31 address discrepancy explanation:
# - The SHT31 sensor address is controlled by ADDR_PIN (GPIO4)
# - ADDR_PIN LOW (default) = 0x44, ADDR_PIN HIGH = 0x45
# - i2cdetect may show 0x44 if run before GPIO configuration
# - This program sets ADDR_PIN HIGH to use 0x45 during sensor initialization
I2C_ADDRESS = 0x45  # i2c address, 0x44=default/low, 0x45=configured/high
MEASUREMENTS = 10  # number of MEASUREMENTS to average

# pi0 / sht31 connection config, -1 means non-addressible pin
V3_PIN = -1  # 3.3v power pin (red), (pi pin 1)
SDA_PIN = 2  # i2c data signal (brown), GPIO2 (pi pin 3)
SCL_PIN = 3  # i2c clock signal (orange), GPIO3 (pi pin 5)
ADDR_PIN = 4  # i2c address control (white), GPIO4 (pi pin 7)
# Controls SHT31 i2c address: LOW=0x44 (default), HIGH=0x45 (configured)
GND_PIN = -1  # ground wire (black), (pi pin 9)
ALERT_PIN = 17  # i2c alert pint (yellow), GPIO17 (pi pin 11)

_SERVER_DEFAULTS = {
    "I2C_BUS": I2C_BUS,
    "I2C_ADDRESS": I2C_ADDRESS,
    "SDA_PIN": SDA_PIN,
    "SCL_PIN": SCL_PIN,
    "ADDR_PIN": ADDR_PIN,
    "ALERT_PIN": ALERT_PIN,
    "FLASK_PORT": FLASK_PORT,
}


def load_server_settings() -> None:
    """Apply validated standalone hardware and server settings from site.ini."""
    settings = sht31_settings.load_server_settings()
    updates = dict(_SERVER_DEFAULTS)
    for key in ("i2c_bus", "i2c_address", "sda_pin", "scl_pin", "addr_pin",
                "alert_pin"):
        if key in settings:
            updates[key.upper()] = settings[key]
    updates["FLASK_PORT"] = settings.get("server_port", _SERVER_DEFAULTS["FLASK_PORT"])
    protocol = settings.get("server_protocol", "http")
    ssl_context = None
    if protocol == "https":
        if "server_cert" in settings:
            ssl_context = sht31_settings.server_ssl_certificate(settings)
        else:
            from src import ssl_certificate

            ssl_context = ssl_certificate.get_ssl_context(
                cert_file="sht31_server.crt",
                key_file="sht31_server.key",
                fallback_to_adhoc=True,
            )
        if ssl_context is None:
            raise ValueError("[sht31] key 'server_protocol': SSL is unavailable")
    updates.update({
        "FLASK_USE_HTTPS": protocol == "https",
        "FLASK_SSL_CERT": ssl_context,
        "FLASK_KWARGS": {"ssl_context": ssl_context} if ssl_context else {},
        "FLASK_URL_PREFIX": f"{protocol}://",
    })
    globals().update(updates)


# all environment variables specific to this thermostat type
env_variables = {
    UNIT_TEST_ENV_KEY: None,
}

# SHT31 performs zone-specific env var validation in runtime logic.
required_env_variables = {}

# supported thermostat configs
supported_configs = {
    "module": "sht31",
    "type": 3,
    "zones": [UNIT_TEST_ZONE],
    "modes": ["OFF_MODE", "UNKNOWN_MODE"],
}

# Per-zone metadata, keyed by the configured zone number.
# `zone_name` is required. `host_name` is used to determine whether the
# sensor is available on the current network.
metadata = {UNIT_TEST_ZONE: {"zone_name": "unittest"}}


def get_zone_endpoint(zone: int) -> dict:
    """Return a zone's remote endpoint, preserving the isolated test server."""
    settings = {} if zone == UNIT_TEST_ZONE else metadata.get(zone, {})
    endpoint = {
        "port": settings.get("port", UNIT_TEST_FLASK_PORT),
        "protocol": settings.get("protocol", "http"),
    }
    if "ca_bundle" in settings:
        endpoint["ca_bundle"] = settings["ca_bundle"]
    return endpoint


def get_available_zones():
    """
    Return list of available zones.

    for this thermostat type, available zone is the current zone only.

    inputs:
        None.
    returns:
        (list) available zones.
    """
    return [get_preferred_zone()]


def is_configured_host_available(host: str) -> bool:
    """Check DNS resolution for either IPv4 or IPv6 without opening a socket."""
    try:
        return bool(
            socket.getaddrinfo(host, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
        )
    except OSError:
        return False


def get_preferred_zone() -> str:
    """Prefer a resolvable host, then a hostless remote or first sensor."""
    zones = [zone for zone in metadata if zone != UNIT_TEST_ZONE]
    for zone in zones:
        host = metadata[zone].get("host_name")
        if host and is_configured_host_available(host):
            return str(zone)
    for zone in zones:
        if not metadata[zone].get("host_name"):
            return str(zone)
    return str(zones[0] if zones else UNIT_TEST_ZONE)


default_zone = None
default_zone_name = ALIAS

argv = [
    "supervise.py",  # module
    ALIAS,  # thermostat
    str(default_zone),  # zone
    "17",  # poll time in sec
    "357",  # reconnect time in sec
    "2",  # tolerance
    "OFF_MODE",  # thermostat mode
    "2",  # number of measurements
]

# flag to check thermostat response time during basic checkout
check_response_time = False

site_config.initialize_module_settings(globals())
