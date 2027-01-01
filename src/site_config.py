# built-in imports
from pathlib import Path
from typing import Any, Dict, Optional, Union

# third-party imports

# local imports
from src import site_settings

ALIAS = "site"

# all environment variables specific to site operations
env_variables = {}

# min required env variables on all runs
required_env_variables = {}


def load_module_settings(
    config: Dict[str, Any], path: Optional[Union[str, Path]] = None
) -> None:
    """Load metadata and policies for a selected thermostat config module."""
    alias = config["ALIAS"]
    metadata, values, policy = site_settings.load_settings(alias, path)
    if alias == "sht31":
        metadata[99] = {"zone_name": "unittest", "host_name": "none"}
    if alias == "kumocloud":
        metadata = {
            index: zone
            for index, zone in enumerate(metadata[key] for key in sorted(metadata))
        }
        config["configured_zone_names"].clear()
        config["configured_zone_names"].update(
            {
                index: zone["zone_name"]
                for index, zone in metadata.items()
                if zone.get("zone_name")
            }
        )
    config["metadata"].clear()
    config["metadata"].update(metadata)
    if alias == "mmm50":
        for zone in config["metadata"].values():
            zone.setdefault("host_name", zone.get("ip_address", ""))
    if alias == "kumolocal":
        for zone in config["metadata"].values():
            zone.setdefault("local_net_available", None)
    supported = config["supported_configs"]
    supported["zones"] = (
        list(range(len(metadata))) if alias == "kumocloud" else list(metadata)
    )
    supported["zip_code"] = values.get("zip_code")
    config["site_section_values"] = values
    config["temperature_policy"] = policy

    defaults = site_settings.DEFAULT_TEMPERATURE_POLICY.get(alias, {})
    effective_policy = {**defaults, **policy}
    for key, value in effective_policy.items():
        config_key = key.upper()
        if config_key in config:
            config[config_key] = value
    if alias == "sht31":
        _apply_sht31_settings(config, values)

    default_zone = 0 if alias == "kumocloud" else next(iter(metadata))
    config["default_zone"] = default_zone
    config["default_zone_name"] = metadata.get(default_zone, {}).get(
        "zone_name", f"{alias}_{default_zone}"
    )
    config["argv"][2] = str(default_zone)
    config["_site_settings_loaded"] = True


def _apply_sht31_settings(config: Dict[str, Any], values: Dict[str, str]) -> None:
    """Apply validated SHT31 service and Raspberry Pi settings."""
    for key in (
        "i2c_bus",
        "i2c_address",
        "sda_pin",
        "scl_pin",
        "addr_pin",
        "alert_pin",
        "server_port",
    ):
        if key in values:
            base = (
                16
                if key == "i2c_address" and values[key].lower().startswith("0x")
                else 10
            )
            config[{"server_port": "FLASK_PORT"}.get(key, key.upper())] = int(
                values[key], base
            )
    if "server_protocol" in values:
        config["FLASK_URL_PREFIX"] = values["server_protocol"].lower() + "://"
    if "server_cert" in values:
        config["FLASK_SSL_CERT"] = (values["server_cert"], values["server_key"])
        config["FLASK_KWARGS"] = {"ssl_context": config["FLASK_SSL_CERT"]}
    config["site_zone_metadata"] = config["metadata"].copy()


def initialize_module_settings(config: Dict[str, Any]) -> None:
    """Load an available INI section without disrupting unrelated imports."""
    config["_site_settings_loaded"] = False
    try:
        load_module_settings(config)
    except (ValueError, OSError):
        if config["ALIAS"] == "emulator":
            config["_site_settings_loaded"] = True


def ensure_module_settings(config: Dict[str, Any]) -> None:
    """Require valid installation settings before using a configured device."""
    if config.get("_site_settings_loaded"):
        return
    load_module_settings(config)


def get_default_site_config():
    """
    Get the default site configuration.

    Returns:
        dict: Default site configuration with sample thermostats.
    """
    return {
        "site_name": "default_site",
        "thermostats": [
            {
                "thermostat_type": "emulator",
                "zone": 0,
                "enabled": True,
                "poll_time": 60,
                "connection_time": 300,
                "tolerance": 2,
                "target_mode": "OFF_MODE",
                "measurements": 2,
            },
            {
                "thermostat_type": "emulator",
                "zone": 1,
                "enabled": True,
                "poll_time": 60,
                "connection_time": 300,
                "tolerance": 2,
                "target_mode": "OFF_MODE",
                "measurements": 2,
            },
        ],
    }


# supported site configs
supported_configs = {
    "module": "site",
    "type": 100,  # unique type ID for site
    "sites": ["default_site"],
}
