"""
kumocloud config file for the KumoCloud v3 API.
"""

# built-in imports
from typing import Any, Dict

# third-party imports

# local imports
from src import site_config

ALIAS = "kumocloud"

# constants
MAX_HEAT_SETPOINT = 68
MIN_COOL_SETPOINT = 70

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

# Stable configured zone IDs mapped to the names loaded from site settings.
configured_zone_names = {}


def get_zone_metadata(zone: int | str) -> Dict[str, Any]:
    """Resolve configured zone IDs to metadata keyed by the current API index."""
    configured_name = next(
        (
            name
            for configured_zone, name in configured_zone_names.items()
            if str(configured_zone) == str(zone)
        ),
        None,
    )
    if not configured_name:
        return {}
    return next(
        (
            item
            for item in metadata.values()
            if str(item.get("zone_name", "")).casefold() == configured_name.casefold()
        ),
        {},
    )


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
