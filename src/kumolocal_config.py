"""
kumolocal config file.
"""

from src import site_config

ALIAS = "kumolocal"

# constants
MAX_HEAT_SETPOINT = site_config.site_settings.DEFAULT_TEMPERATURE_POLICY[ALIAS][
    "max_heat_setpoint"
]
MIN_COOL_SETPOINT = site_config.site_settings.DEFAULT_TEMPERATURE_POLICY[ALIAS][
    "min_cool_setpoint"
]

# all environment variables specific to this thermostat type
env_variables = {
    "KUMO_USERNAME": None,
    "KUMO_PASSWORD": None,
}

# supported thermostat configs
supported_configs = {
    "module": "kumolocal",
    "type": 5,
    "zones": [],
    "modes": [
        "OFF_MODE",
        "HEAT_MODE",
        "COOL_MODE",
        "DRY_MODE",
        "AUTO_MODE",
        "UNKNOWN_MODE",
    ],
    "zip_code": None,
}

metadata = {}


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
    "16",  # poll time in sec
    "356",  # reconnect time in sec
    "4",  # tolerance
    "OFF_MODE",  # thermostat mode
    "2",  # number of measurements
]

# flag to check thermostat response time during basic checkout
check_response_time = False

site_config.initialize_module_settings(globals())
