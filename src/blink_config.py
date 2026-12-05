"""
blink config file.
"""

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
    "zones": list(metadata.keys()),
    "modes": ["OFF_MODE"],
    # Keep one default for thermostat types or zones without a specific value.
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


default_zone = None
default_zone_name = ALIAS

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
