"""
Site configuration for managing multiple thermostats.

This module defines site configurations that can supervise multiple
thermostats simultaneously with independent settings for each.
"""

import configparser
from pathlib import Path
from typing import Any, Dict, Optional

from src import site_settings

ALIAS = "site"

# all environment variables specific to site operations
env_variables = {}

# min required env variables on all runs
required_env_variables = {}


def load_module_settings(config: Dict[str, Any]) -> None:
    """Load a thermostat's site metadata, updating existing shared containers."""
    alias = config["ALIAS"]
    metadata, zip_code = site_settings.load_settings(alias)
    config["temperature_policy"] = getattr(metadata, "temperature_policy", {})
    config["warning_policy"] = getattr(metadata, "warning_policy", {})
    config["site_section_values"] = getattr(metadata, "section_values", {})
    if alias == "mmm50":
        for zone in metadata.values():
            zone.setdefault("host_name", "")
    if alias == "sht31":
        metadata.setdefault(99, {"zone_name": "unittest"})
        for zone in metadata:
            config["env_variables"].setdefault(
                f"SHT31_REMOTE_IP_ADDRESS_{zone}", None
            )
    config["metadata"].clear()
    config["metadata"].update(metadata)
    supported = config["supported_configs"]
    supported["zones"] = list(metadata)
    supported["zip_code"] = zip_code
    if alias == "sht31":
        default_zone = int(config["get_preferred_zone"]())
    elif alias == "kumocloud":
        default_zone = 0  # Cloud discovery assigns indices independently.
    else:
        default_zone = next(iter(metadata))
    config["default_zone"] = default_zone
    config["default_zone_name"] = metadata.get(default_zone, {}).get(
        "zone_name", f"{alias}_{default_zone}"
    )
    config["argv"][2] = str(config["default_zone"])
    config["_site_settings_loaded"] = True


def initialize_module_settings(config: Dict[str, Any]) -> None:
    """Load available settings without preventing unrelated module imports."""
    config["_site_settings_loaded"] = False
    try:
        load_module_settings(config)
    except (ValueError, OSError):
        pass


def initialize_emulator_settings(config: Dict[str, Any]) -> None:
    """Use optional emulator settings when an emulator section is present."""
    path = Path(__file__).parent.parent / "site.ini"
    if not path.exists():
        return
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8") as file:
            parser.read_file(file)
    except (OSError, UnicodeError, configparser.Error):
        config["_require_site_settings"] = True
        initialize_module_settings(config)
        return
    if parser.has_section("emulator"):
        config["_require_site_settings"] = True
        initialize_module_settings(config)
    elif parser.has_section("temperature_policy"):
        config["_require_site_settings"] = True
        config["_emulator_global_only"] = True
        config["_site_settings_loaded"] = False
        try:
            config["warning_policy"] = site_settings.read_warning_policy(parser, path)
            config["_site_settings_loaded"] = True
        except ValueError:
            pass


def ensure_module_settings(config: Dict[str, Any], zone: Optional[int] = None) -> None:
    """Require valid settings when selecting a real thermostat or sensor."""
    if config["ALIAS"] == "sht31" and zone == 99:
        return
    if not config.get("_site_settings_loaded", False):
        if config.get("_emulator_global_only"):
            path = Path(__file__).parent.parent / "site.ini"
            parser = site_settings._read_config(path)
            config["warning_policy"] = site_settings.read_warning_policy(parser, path)
            config["_site_settings_loaded"] = True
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
