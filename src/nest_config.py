"""
nest config file.
"""

from src import site_config

ALIAS = "nest"

# constants
MAX_HEAT_SETPOINT = site_config.site_settings.DEFAULT_TEMPERATURE_POLICY[ALIAS][
    "max_heat_setpoint"
]
MIN_COOL_SETPOINT = site_config.site_settings.DEFAULT_TEMPERATURE_POLICY[ALIAS][
    "min_cool_setpoint"
]

# Safety temperature settings
# Used when normal setpoints are unavailable; site.ini can override these.
SAFETY_HEAT_TEMPERATURE = site_config.site_settings.DEFAULT_TEMPERATURE_POLICY[ALIAS][
    "safety_heat_temperature"
]
SAFETY_COOL_TEMPERATURE = site_config.site_settings.DEFAULT_TEMPERATURE_POLICY[ALIAS][
    "safety_cool_temperature"
]

# all environment variables specific to this thermostat type
env_variables = {
    "GCLOUD_CLIENT_ID": None,
    "GCLOUD_CLIENT_SECRET": None,
    "DAC_PROJECT_ID": None,
    "NEST_ACCESS_TOKEN": None,
    "NEST_REFRESH_TOKEN": None,
    "NEST_TOKEN_EXPIRES_IN": None,
}

# min required env variables on all runs
required_env_variables = {}

# supported thermostat configs
supported_configs = {
    "module": "nest",
    "type": 7,
    "zones": [],
    "modes": [
        "OFF_MODE",
        "HEAT_MODE",
        "COOL_MODE",
        "DRY_MODE",
        "AUTO_MODE",
        "UNKNOWN_MODE",
        "MANUAL_ECO",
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

# force use of credentials.json file for credentials
use_credentials_file = False
credentials_file_location = "./credentials.json"

# data caching parameters
# 20 sec. cache period needed to avoid spamming nest server.
cache_period_sec = 20.0  # cache period for data, min 5 sec.
cache_file_location = "./token_cache.json"  # oauth credentials

# flag to check thermostat response time during basic checkout
check_response_time = False

site_config.initialize_module_settings(globals())
