"""
mmm config file.
"""

# built-in imports

# third-party imports

# local imports


ALIAS = "mmm50"

# 3m50 thermostat IP addresses (on local net)
# user should configure these zones and IP addresses for their application.
MAIN_3M50 = 0  # zone 0
BASEMENT_3M50 = 1  # zone 1

# all environment variables specific to this thermostat type
env_variables = {}

# min required env variables on all runs
required_env_variables = {}

# supported thermostat configs
supported_configs = {
    "module": "mmm",
    "type": 2,
    "zones": [0, 1],
    "modes": ["OFF_MODE", "HEAT_MODE", "COOL_MODE", "UNKNOWN_MODE"],
    "zip_code": "55760",  # Zip code for outdoor weather data
}

# Per-zone metadata, keyed by the configured zone number.
# `zone_name` is required. `host_name` is used for DNS lookup; optional
# `ip_address` values can override DNS resolution with a fixed address.
metadata = {
    MAIN_3M50: {
        "zone_name": "Main Level",
        "host_name": "thermostat-fd-b3-be.lan",
    },
    BASEMENT_3M50: {
        "zone_name": "Basement",
        "host_name": "thermostat-27-67-11.lan",
    },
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


default_zone = supported_configs["zones"][0]
default_zone_name = metadata[default_zone]["zone_name"]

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
