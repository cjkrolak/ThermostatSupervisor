"""
mmm config file.
"""

# built-in imports

# third-party imports

# local imports
from src import site_config


ALIAS = "mmm50"

# all environment variables specific to this thermostat type
env_variables = {}

# min required env variables on all runs
required_env_variables = {}

# supported thermostat configs
supported_configs = {
    "module": "mmm",
    "type": 2,
    "zones": [],
    "modes": ["OFF_MODE", "HEAT_MODE", "COOL_MODE", "UNKNOWN_MODE"],
    "zip_code": None,
}

# Per-zone metadata, keyed by the configured zone number.
# `zone_name` is required. `host_name` is used for DNS lookup; optional
# `ip_address` values can override DNS resolution with a fixed address.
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
