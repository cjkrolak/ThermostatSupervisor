"""
kumocloud config file for the KumoCloud v3 API.
"""

from src import site_config

ALIAS = "kumocloud"

# Optional compatibility aliases, assigned only when discovery finds the names.
LIVING_ROOM = None
KITCHEN = None
BASEMENT = None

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
    "module": "kumocloud",
    "type": 4,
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

# Per-zone metadata, keyed by the current zone number.
# `zone_name` is required and may be updated from the API at runtime.
# `host_name` is informational; `serial_number` is populated from the API.
metadata = {}


def get_available_zones():
    """
    Return list of available zones.

    Discover once if necessary; configured INI keys are not cloud indices.

    inputs:
        None.
    returns:
        (list) available zones.
    """
    from src import kumocloud

    snapshot = kumocloud.ThermostatClass._current_report_snapshot()
    if snapshot is None:
        snapshot = kumocloud.ThermostatClass._discover_report_zones()
    return list(snapshot)


default_zone = None
default_zone_name = ALIAS

argv = [
    "supervise.py",  # module
    ALIAS,  # thermostat
    str(default_zone),  # zone
    "18",  # poll time in sec
    "358",  # reconnect time in sec
    "2",  # tolerance
    "OFF_MODE",  # thermostat mode
    "2",  # number of measurements
]

# flag to check thermostat response time during basic checkout
check_response_time = False

site_config.initialize_module_settings(globals())
