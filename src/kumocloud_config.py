"""
kumocloud config file for the KumoCloud v3 API.
"""

# built-in imports
from typing import Any, Dict, Union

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


def get_zone_metadata(zone: Union[int, str]) -> Dict[str, Any]:
    """Resolve a configured zone ID without using a reordered API position."""
    configured_zone_name = configured_zone_names.get(zone)
    if configured_zone_name is None:
        configured_zone_name = next(
            (
                name
                for configured_zone, name in configured_zone_names.items()
                if str(configured_zone) == str(zone)
            ),
            None,
        )
    if configured_zone_name:
        configured_name = configured_zone_name.strip().casefold()
        # A missing configured name must not select another zone by API position.
        return next(
            (
                zone_data
                for zone_data in metadata.values()
                if (zone_data.get("zone_name") or "").strip().casefold()
                == configured_name
            ),
            {},
        )
    return metadata.get(zone, {}) or next(
        (
            zone_data
            for metadata_zone, zone_data in metadata.items()
            if str(metadata_zone) == str(zone)
        ),
        {},
    )


def get_temperature_policy_metadata(
    thermostat: Any, zone: Union[int, str]
) -> Dict[str, Any]:
    """Resolve policy metadata by the thermostat's current zone name."""
    if thermostat is None:
        return metadata.get(zone, {})
    name = getattr(thermostat, "zone_name", None)
    return next(
        (entry for entry in metadata.values() if entry.get("zone_name") == name),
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
