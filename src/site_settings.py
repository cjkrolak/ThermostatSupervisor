"""Load and validate installation-specific settings from ``site.ini``."""

# built-in imports
import configparser
import ipaddress
import os
import re
import time
import warnings
from pathlib import Path
from typing import Dict, Optional, Tuple, Union
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# third-party imports

# local imports


ZONE_KEYS = {"zone_name", "host_name", "ip_address", "zip_code", "serial_number"}
SECTION_KEYS = {
    "zip_code",
    "max_heat_setpoint",
    "min_cool_setpoint",
    "safety_heat_temperature",
    "safety_cool_temperature",
    "max_scheduled_heat_allowed",
    "min_scheduled_cool_allowed",
}
SHT31_KEYS = {
    "i2c_bus",
    "i2c_address",
    "sda_pin",
    "scl_pin",
    "addr_pin",
    "alert_pin",
    "server_port",
    "server_protocol",
    "server_cert",
    "server_key",
    "noip_enabled",
}
CREDENTIAL_SECTIONS: Dict[str, Tuple[str, ...]] = {
    "GMAIL_USERNAME": ("email",),
    "GMAIL_PASSWORD": ("email",),
    "TCC_USERNAME": ("honeywell",),
    "TCC_PASSWORD": ("honeywell",),
    "KUMO_USERNAME": ("kumocloud", "kumolocal"),
    "KUMO_PASSWORD": ("kumocloud", "kumolocal"),
    "BLINK_USERNAME": ("blink",),
    "BLINK_PASSWORD": ("blink",),
    "BLINK_2FA": ("blink",),
    "GCLOUD_CLIENT_ID": ("nest",),
    "GCLOUD_CLIENT_SECRET": ("nest",),
    "DAC_PROJECT_ID": ("nest",),
    "NEST_ACCESS_TOKEN": ("nest",),
    "NEST_REFRESH_TOKEN": ("nest",),
    "NEST_TOKEN_EXPIRES_IN": ("nest",),
    "SECRET_KEY": ("flask",),
    "FLASK_LIMITER_STORAGE_URI": ("flask",),
    "OPENWEATHER_API_KEY": ("weather",),
    "ENABLE_FUNCTIONAL_INTEGRATION_TESTS": ("tests",),
    "ENABLE_PERFORMANCE_INTEGRATION_TESTS": ("tests",),
    "ENABLE_SUPERVISE_INTEGRATION_TESTS": ("tests",),
    "ENABLE_FLASK_INTEGRATION_TESTS": ("tests",),
    "ENABLE_HONEYWELL_TESTS": ("honeywell",),
    "ENABLE_KUMOCLOUD_TESTS": ("kumocloud",),
    "ENABLE_KUMOLOCAL_TESTS": ("kumolocal",),
    "ENABLE_MMM_TESTS": ("mmm50",),
    "ENABLE_SHT31_TESTS": ("sht31",),
    "ENABLE_BLINK_TESTS": ("blink",),
    "ENABLE_NEST_TESTS": ("nest",),
}
CREDENTIAL_KEYS_BY_SECTION: Dict[str, set[str]] = {}
for _key, _sections in CREDENTIAL_SECTIONS.items():
    for _section in _sections:
        CREDENTIAL_KEYS_BY_SECTION.setdefault(_section, set()).add(_key.lower())

CONTROL_RANGES = {
    "max_heat_setpoint": (50, 85),
    "min_cool_setpoint": (60, 89),
    "safety_heat_temperature": (40, 60),
    "safety_cool_temperature": (70, 89),
}
DEFAULT_TEMPERATURE_POLICY = {
    "nest": {
        "max_heat_setpoint": 69.0,
        "min_cool_setpoint": 70.0,
        "safety_heat_temperature": 45.0,
        "safety_cool_temperature": 75.0,
    },
    "kumocloud": {"max_heat_setpoint": 68, "min_cool_setpoint": 70},
    "kumolocal": {"max_heat_setpoint": 68, "min_cool_setpoint": 70},
    "emulator": {"max_heat_setpoint": 66.0, "min_cool_setpoint": 78.0},
}
DEFAULT_SITE_SETTINGS_PATH = Path(__file__).resolve().parent.parent / "site.ini"
WARNING_KEYS = {"max_scheduled_heat_allowed", "min_scheduled_cool_allowed"}


def _read_ini(path: Path) -> configparser.ConfigParser:
    """Read an INI file without interpolation and report file-specific errors."""
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        with path.open(encoding="utf-8") as settings_file:
            parser.read_file(settings_file, source=str(path))
    except configparser.Error as exc:
        line_number = getattr(exc, "lineno", None)
        if line_number is None and getattr(exc, "errors", None):
            line_number = exc.errors[0][0]
        location = f" at line {line_number}" if line_number is not None else ""
        raise ValueError(f"{path}: cannot parse site settings{location}") from None
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"{path}: cannot read site settings: {exc}") from exc
    if parser.defaults():
        raise ValueError(f"{path}: [DEFAULT] values are not supported")
    return parser


def configure_timezone(path: Optional[Union[str, Path]] = None) -> None:
    """Apply the optional deployment timezone before application startup."""
    config_path = Path(path) if path is not None else DEFAULT_SITE_SETTINGS_PATH
    if not config_path.exists():
        return
    parser = _read_ini(config_path)
    if not parser.has_section("deployment"):
        return
    values = _section_values(parser, config_path, "deployment", {"timezone"})
    timezone = values.get("timezone")
    if timezone is None:
        return
    if not hasattr(time, "tzset"):
        warnings.warn(
            f"{config_path}: [deployment] timezone cannot be applied on this "
            "platform; using the system timezone instead",
            RuntimeWarning,
            stacklevel=2,
        )
        return
    try:
        ZoneInfo(timezone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError(f"{config_path}: invalid timezone {timezone!r}") from exc
    os.environ["TZ"] = timezone
    time.tzset()


def noip_enabled(path: Optional[Union[str, Path]] = None) -> bool:
    """Read the optional SHT31 No-IP flag without requiring client zones."""
    config_path = Path(path) if path is not None else DEFAULT_SITE_SETTINGS_PATH
    if not config_path.exists():
        return False
    parser = _read_ini(config_path)
    if not parser.has_section("sht31"):
        return False
    value = parser.get("sht31", "noip_enabled", fallback="false").strip().lower()
    if value not in {"true", "false"}:
        raise ValueError(f"{config_path}: [sht31] noip_enabled must be true or false")
    return value == "true"


def _validate_zip(value: str, path: Path, section: str) -> None:
    """Reject ZIP codes that are not five ASCII digits."""
    if not re.fullmatch(r"[0-9]{5}", value):
        raise ValueError(
            f"{path}: [{section}] key 'zip_code' must contain five US digits"
        )


def _validate_sht31_host(host: str, path: Path, section: str) -> None:
    """Validate an SHT31 host as an IP address or DNS hostname."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if (
            len(host) > 253
            or not host
            or any(
                not re.fullmatch(
                    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",
                    label,
                )
                for label in host.removesuffix(".").split(".")
            )
        ):
            raise ValueError(
                f"{path}: [{section}] key 'host_name' is invalid"
            ) from None


def _validate_sht31_zone(zone: Dict[str, str], path: Path, section: str) -> None:
    """Validate optional SHT31 host, port, and protocol values."""
    if zone.get("host_name"):
        _validate_sht31_host(zone["host_name"], path, section)
    port = zone.get("port")
    if port is not None and (
        not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535
    ):
        raise ValueError(f"{path}: [{section}] key 'port' must be from 1 to 65535")
    protocol = zone.get("protocol", "http").lower()
    if protocol not in {"http", "https"}:
        raise ValueError(f"{path}: [{section}] key 'protocol' must be http or https")


def _validate_zone(alias: str, zone: Dict[str, str], path: Path, section: str) -> None:
    """Validate metadata fields required by each thermostat integration."""
    if not zone.get("zone_name"):
        raise ValueError(f"{path}: [{section}] missing required key 'zone_name'")
    if alias == "kumolocal" and not zone.get("ip_address"):
        raise ValueError(f"{path}: [{section}] requires key 'ip_address'")
    if alias in {"kumolocal", "mmm50", "sht31"} and zone.get("ip_address"):
        try:
            ipaddress.ip_address(zone["ip_address"])
        except ValueError as exc:
            raise ValueError(
                f"{path}: [{section}] key 'ip_address' must be an IP address"
            ) from exc
    if alias == "mmm50" and not (zone.get("host_name") or zone.get("ip_address")):
        raise ValueError(f"{path}: [{section}] requires 'host_name' or 'ip_address'")
    if alias == "sht31" and not (zone.get("ip_address") or zone.get("host_name")):
        raise ValueError(f"{path}: [{section}] requires 'host_name' or 'ip_address'")
    if "zip_code" in zone:
        _validate_zip(zone["zip_code"], path, section)
    if alias == "sht31":
        _validate_sht31_zone(zone, path, section)


def _section_values(
    parser: configparser.ConfigParser,
    path: Path,
    section: str,
    allowed_keys: set[str],
) -> Dict[str, str]:
    """Return trimmed values and reject unsupported or blank keys."""
    values = {}
    for key, raw_value in parser.items(section, raw=True):
        value = raw_value.strip()
        if key not in allowed_keys:
            raise ValueError(f"{path}: [{section}] invalid key '{key}'")
        if not value:
            raise ValueError(f"{path}: [{section}] key '{key}' must not be blank")
        values[key] = value
    if "zip_code" in values:
        _validate_zip(values["zip_code"], path, section)
    return values


def _read_policy(
    alias: str, section_values: Dict[str, str], path: Path, section: str
) -> Dict[str, float]:
    """Parse and bound temperatures configured for an integration."""
    allowed = set(DEFAULT_TEMPERATURE_POLICY.get(alias, {})) | WARNING_KEYS
    if alias == "nest":
        allowed.update({"safety_heat_temperature", "safety_cool_temperature"})
    policy = {}
    for key in allowed.intersection(section_values):
        try:
            value = float(section_values[key])
        except ValueError as exc:
            raise ValueError(
                f"{path}: [{section}] key '{key}' must be a temperature"
            ) from exc
        if key in CONTROL_RANGES:
            minimum, maximum = CONTROL_RANGES[key]
            if not minimum <= value <= maximum or not value.is_integer():
                raise ValueError(
                    f"{path}: [{section}] key '{key}' must be a whole number "
                    f"from {minimum} to {maximum} °F"
                )
        elif not -40 <= value <= 150:
            raise ValueError(
                f"{path}: [{section}] key '{key}' must be from -40 to 150 °F"
            )
        policy[key] = value
    return policy


def _validate_sht31_integers(values: Dict[str, str], path: Path) -> None:
    """Validate optional integer settings and their inclusive ranges."""
    integer_ranges = {
        "i2c_bus": (0, 255),
        "i2c_address": (0x44, 0x45),
        "sda_pin": (0, 27),
        "scl_pin": (0, 27),
        "addr_pin": (0, 27),
        "alert_pin": (0, 27),
        "server_port": (1, 65535),
    }
    for key, (minimum, maximum) in integer_ranges.items():
        if key not in values:
            continue
        raw_value = values[key]
        base = 16 if key == "i2c_address" and raw_value.lower().startswith("0x") else 10
        try:
            value = int(raw_value, base)
        except ValueError as exc:
            raise ValueError(f"{path}: [sht31] invalid integer for '{key}'") from exc
        if not minimum <= value <= maximum:
            raise ValueError(
                f"{path}: [sht31] key '{key}' must be from {minimum} to {maximum}"
            )


def _validate_sht31_values(values: Dict[str, str], path: Path) -> None:
    """Check optional Raspberry Pi and SHT31 service settings."""
    if values.get("noip_enabled", "false").lower() not in {"true", "false"}:
        raise ValueError(f"{path}: [sht31] noip_enabled must be true or false")
    _validate_sht31_integers(values, path)
    if values.get("server_protocol", "http").lower() not in {"http", "https"}:
        raise ValueError(f"{path}: [sht31] key 'server_protocol' must be http or https")
    if ("server_cert" in values) != ("server_key" in values):
        raise ValueError(
            f"{path}: [sht31] server_cert and server_key are both required"
        )
    server_protocol = values.get("server_protocol", "http").lower()
    if "server_cert" in values and server_protocol != "https":
        raise ValueError(f"{path}: [sht31] certificates require server_protocol=https")
    if server_protocol == "https" and "server_cert" not in values:
        raise ValueError(
            f"{path}: [sht31] server_protocol=https requires server_cert and server_key"
        )


def _zone_number(section: str, alias: str, config_path: Path) -> Optional[int]:
    """Validate a zone section and return its number, or None for other sections."""
    zone_prefix = f"{alias}.zone."
    if section == f"{alias}.zone":
        raise ValueError(f"{config_path}: [{section}] is missing a zone number")
    if not section.startswith(zone_prefix):
        return None
    zone_text = section[len(zone_prefix) :]
    if not re.fullmatch(r"[0-9]+", zone_text):
        raise ValueError(f"{config_path}: [{section}] zone number must be nonnegative")
    zone_number = int(zone_text)
    if alias == "sht31" and zone_number == 99:
        raise ValueError(f"{config_path}: [sht31.zone.99] is reserved for unit tests")
    return zone_number


def _read_zones(
    parser: configparser.ConfigParser, config_path: Path, alias: str
) -> Dict[int, Dict[str, str]]:
    """Read and validate each numbered zone for an integration."""
    zones: Dict[int, Dict[str, str]] = {}
    allowed_zone_keys = ZONE_KEYS | set(DEFAULT_TEMPERATURE_POLICY.get(alias, {}))
    if alias == "nest":
        allowed_zone_keys.update({"safety_heat_temperature", "safety_cool_temperature"})
    if alias == "sht31":
        allowed_zone_keys.update({"port", "protocol"})
    for section in parser.sections():
        zone_number = _zone_number(section, alias, config_path)
        if zone_number is None:
            continue
        if zone_number in zones:
            raise ValueError(f"{config_path}: [{section}] duplicate zone number")
        zone = _section_values(parser, config_path, section, allowed_zone_keys)
        if alias == "sht31":
            _validate_sht31_values(zone, config_path)
        _validate_zone(alias, zone, config_path, section)
        _read_policy(alias, zone, config_path, section)
        zones[zone_number] = zone
    if not zones:
        raise ValueError(
            f"{config_path}: [{alias}] requires at least one [{alias}.zone.<number>]"
        )
    return zones


def load_settings(
    alias: str, path: Optional[Union[str, Path]] = None
) -> Tuple[Dict[int, Dict[str, str]], Dict[str, str], Dict[str, float]]:
    """Load one thermostat's zone metadata and policy from the installation INI."""
    config_path = Path(path) if path is not None else DEFAULT_SITE_SETTINGS_PATH
    parser = _read_ini(config_path)
    if not parser.has_section(alias):
        raise ValueError(f"{config_path}: missing required section [{alias}]")

    section_allowed = SECTION_KEYS | CREDENTIAL_KEYS_BY_SECTION.get(alias, set())
    if alias == "sht31":
        section_allowed |= SHT31_KEYS
    section_values = _section_values(parser, config_path, alias, section_allowed)
    if alias == "sht31":
        _validate_sht31_values(section_values, config_path)
    policy = _read_policy(alias, section_values, config_path, alias)
    if parser.has_section("temperature_policy"):
        values = _section_values(
            parser, config_path, "temperature_policy", WARNING_KEYS
        )
        policy = {
            **_read_policy(alias, values, config_path, "temperature_policy"),
            **policy,
        }
    zones = _read_zones(parser, config_path, alias)
    return zones, section_values, policy
