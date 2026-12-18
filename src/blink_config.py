"""
blink config file.
"""

# built-in imports

# third-party imports

# local imports
from src import site_config

ALIAS = "blink"

# constants
MAX_HEAT_SETPOINT = 68
MIN_COOL_SETPOINT = 70

MEASUREMENTS = 1  # number of MEASUREMENTS to average

# API field names
API_TEMPF_MEAN = "temperature_calibrated"
API_WIFI_STRENGTH = "wifi_strength"
API_BATTERY_VOLTAGE = "battery_voltage"
API_BATTERY_STATUS = "battery"

# camera "signals" data: the homescreen response reports a "signals" dict per
# device with lfr (sync module signal, 1-5), wifi (1-5), temp (°F) and battery
# (0-3) values.  blinkpy maps all but wifi onto the camera attributes below,
# which are used when the homescreen data is unavailable.
API_SIGNALS = "signals"
HOMESCREEN_DEVICE_KEYS = ("cameras", "owls", "doorbells")
API_SYNC_SIGNAL_STRENGTH = "sync_signal_strength"  # signals lfr
API_BATTERY_LEVEL = "battery_level"  # signals battery
API_TEMPF_RAW = "temperature"  # signals temp

# camera "signals" data keys and scales, see blink.ThermostatClass.get_signals().
SIGNAL_LFR = "lfr"  # sync module (low frequency radio) signal strength
SIGNAL_WIFI = "wifi"  # wifi signal strength
SIGNAL_TEMP = "temp"  # raw ambient temperature in °F
SIGNAL_BATTERY = "battery"  # battery health level
SIGNAL_KEYS = (SIGNAL_LFR, SIGNAL_WIFI, SIGNAL_TEMP, SIGNAL_BATTERY)
SIGNAL_STRENGTH_MAX = 5  # lfr and wifi range from 1 to 5, 5 is strongest
SIGNAL_BATTERY_MAX = 3  # battery health ranges from 0 to 3, 3 is full
SIGNAL_BATTERY_DISPLAY = {
    3: "ok",
    2: "replace",
    1: "low",
    0: "dead",
}


# all environment variables specific to this thermostat type
env_variables = {
    "BLINK_USERNAME": None,
    "BLINK_PASSWORD": None,
    "BLINK_2FA": None,
}

# BLINK_2FA is optional and loaded through runtime fallback logic.
required_env_variables = {
    "BLINK_USERNAME": None,
    "BLINK_PASSWORD": None,
}

metadata = {}

# supported thermostat configs
supported_configs = {
    "module": "blink",
    "type": 6,
    "zones": [],
    "modes": ["OFF_MODE"],
    "zip_code": None,
}


def get_available_zones():
    """
    Return list of available zones.

    for this thermostat type, available zones is all zones.

    inputs:
        None.
    returns:
        (list) available zones.
    """
    return supported_configs["zones"]


default_zone = 0
default_zone_name = ALIAS + "_" + str(default_zone)

argv = [
    "supervise.py",  # module
    ALIAS,  # thermostat
    str(default_zone),  # zone
    "300",  # poll time in sec (5 minutes to reduce server load)
    "7200",  # reconnect time in sec (2 hours)
    "4",  # tolerance
    "OFF_MODE",  # thermostat mode
    "2",  # number of measurements
]

# flag to check thermostat response time during basic checkout
check_response_time = False

site_config.initialize_module_settings(globals())
