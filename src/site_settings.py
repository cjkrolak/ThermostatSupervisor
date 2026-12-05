"""Load installation-specific thermostat metadata from an INI file.

KumoCloud zone numbers are initial configuration only: discovery can replace
them at runtime.  Loading settings does not perform discovery or other I/O
apart from reading the requested file.

The optional [temperature_policy] section defines global warning thresholds.
Nest, KumoCloud, KumoLocal, and emulator sections and their zone sections
accept max_heat_setpoint and min_cool_setpoint in degrees Fahrenheit. Nest
also accepts safety_heat_temperature and safety_cool_temperature. Zone
values override their brand defaults; omitted keys retain historical defaults.
Control temperatures must be whole degrees: scheduled heat 50–85°F, scheduled
cool 60–89°F, Nest safety heat 40–60°F, and Nest safety cool 70–89°F.
Effective heat values must not exceed the corresponding cool values.
Warning-only thresholds may be fractional and range from -40 to 150°F.
"""

import configparser
import ipaddress
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, Optional, Set, Tuple, Union


_ZONE_KEYS = {"zone_name", "host_name", "ip_address", "zip_code", "serial_number"}
_HOST_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_ZIP_CODE = re.compile(r"[0-9]{5}")
_ZONE_NUMBER = re.compile(r"[0-9]+")
_SCHEDULE_KEYS = {"max_heat_setpoint", "min_cool_setpoint"}
_SAFETY_KEYS = {"safety_heat_temperature", "safety_cool_temperature"}
_WARNING_KEYS = {"max_scheduled_heat_allowed", "min_scheduled_cool_allowed"}
_SHT31_KEYS = {
    "i2c_bus", "i2c_address", "sda_pin", "scl_pin", "addr_pin",
    "alert_pin", "server_port", "server_protocol", "server_cert", "server_key",
    "noip_enabled", "noip_command",
}
_CONTROL_BOUNDS = {
    "max_heat_setpoint": (50, 85),
    "min_cool_setpoint": (60, 89),
    "safety_heat_temperature": (40, 60),
    "safety_cool_temperature": (70, 89),
}
DEFAULT_TEMPERATURE_POLICY = {
    "nest": {
        "max_heat_setpoint": 69.0, "min_cool_setpoint": 70.0,
        "safety_heat_temperature": 45.0, "safety_cool_temperature": 75.0,
    },
    "kumocloud": {"max_heat_setpoint": 68, "min_cool_setpoint": 70},
    "kumolocal": {"max_heat_setpoint": 68, "min_cool_setpoint": 70},
    "emulator": {"max_heat_setpoint": 66.0, "min_cool_setpoint": 78.0},
}


class ZoneSettings(dict):
    """Keep the two-value loader contract while carrying section policy."""

    def __init__(self) -> None:
        """Initialize metadata and optional policy dictionaries."""
        super().__init__()
        self.temperature_policy: Dict[str, float] = {}
        self.warning_policy: Dict[str, float] = {}
        self.section_values: Dict[str, str] = {}


def _policy_keys(alias: str) -> Set[str]:
    """Return policy keys implemented by the thermostat integration."""
    if alias == "nest":
        return _SCHEDULE_KEYS | _SAFETY_KEYS
    if alias in {"kumocloud", "kumolocal", "emulator"}:
        return _SCHEDULE_KEYS
    return set()


def _read_policy(
    values: Dict[str, str], keys: Set[str], path: Path, section: str
) -> Dict[str, float]:
    """Parse and validate control or warning temperatures in Fahrenheit."""
    policy = {}
    for key in keys & values.keys():
        try:
            value = Decimal(values[key])
        except InvalidOperation as exc:
            raise ValueError(
                f"{path}: [{section}] key '{key}' must be a temperature in °F"
            ) from exc
        minimum, maximum = _CONTROL_BOUNDS.get(key, (-40, 150))
        if not value.is_finite() or not minimum <= value <= maximum:
            raise ValueError(
                f"{path}: [{section}] key '{key}' must be between "
                f"{minimum} and {maximum} °F"
            )
        if key in _CONTROL_BOUNDS and value != value.to_integral_value():
            raise ValueError(
                f"{path}: [{section}] key '{key}' must be a whole number of °F"
            )
        policy[key] = float(value)
    return policy


def _validate_policy_order(
    policy: Dict[str, float], path: Path, section: str
) -> None:
    """Reject inverted effective heat and cool settings."""
    for heat, cool in (
        ("max_heat_setpoint", "min_cool_setpoint"),
        ("safety_heat_temperature", "safety_cool_temperature"),
    ):
        if heat in policy and cool in policy and policy[heat] > policy[cool]:
            raise ValueError(
                f"{path}: [{section}] effective '{heat}' must not exceed '{cool}'"
            )


def read_warning_policy(
    config: configparser.ConfigParser, path: Path
) -> Dict[str, float]:
    """Read optional global schedule-warning thresholds."""
    section = "temperature_policy"
    if not config.has_section(section):
        return {}
    values = _read_values(config, path, section, _WARNING_KEYS)
    return _read_policy(values, _WARNING_KEYS, path, section)


def _read_config(path: Path) -> configparser.ConfigParser:
    """Read an INI file without interpolation, reporting file and syntax errors."""
    config = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        with path.open("r", encoding="utf-8") as file:
            config.read_file(file, source=str(path))
    except (OSError, UnicodeError, configparser.Error) as exc:
        raise ValueError(f"{path}: cannot read site settings: {exc}") from exc
    if config.defaults():
        raise ValueError(f"{path}: [DEFAULT] keys are not supported")
    return config


def _read_values(
    config: configparser.ConfigParser,
    path: Path,
    section: str,
    allowed: Set[str],
) -> Dict[str, str]:
    """Validate keys, nonblank values, and any ZIP code in a section."""
    values = {}
    for key, raw_value in config.items(section, raw=True):
        if key not in allowed:
            raise ValueError(f"{path}: [{section}] invalid key '{key}'")
        value = raw_value.strip()
        if not value:
            raise ValueError(f"{path}: [{section}] key '{key}' must not be blank")
        if key == "zip_code" and not _ZIP_CODE.fullmatch(value):
            raise ValueError(
                f"{path}: [{section}] key 'zip_code' must contain five US digits"
            )
        values[key] = value
    return values


def _valid_host(host: str) -> bool:
    """Return whether a sensor host is a valid IP address or DNS hostname."""
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    hostname = host.removesuffix(".")
    return (
        len(hostname) <= 253
        and bool(hostname)
        and all(_HOST_LABEL.fullmatch(label) for label in hostname.split("."))
    )


def _validate_zone(
    alias: str, values: Dict[str, str], path: Path, section: str
) -> None:
    """Check the required zone fields for the selected thermostat type."""
    if "zone_name" not in values:
        raise ValueError(f"{path}: [{section}] missing required key 'zone_name'")
    if alias == "mmm50" and not ({"host_name", "ip_address"} & values.keys()):
        raise ValueError(
            f"{path}: [{section}] requires key 'host_name' or 'ip_address'"
        )
    if alias == "kumolocal" and "ip_address" not in values:
        raise ValueError(f"{path}: [{section}] missing required key 'ip_address'")
    if alias == "sht31" and "host_name" in values:
        if not _valid_host(values["host_name"]):
            raise ValueError(f"{path}: [{section}] key 'host_name' is invalid")
    if alias == "sht31":
        _validate_sht31_network(values, path, section)
        from src import sht31_settings

        sht31_settings.validate_zone_tls(values, path, section)


def _validate_sht31_network(
    values: Dict[str, str], path: Path, section: str
) -> None:
    """Validate optional sensor network overrides."""
    port = values.get("port")
    if port is not None and (
        not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535
    ):
        raise ValueError(f"{path}: [{section}] key 'port' must be from 1 to 65535")
    if "protocol" in values:
        values["protocol"] = values["protocol"].lower()
        if values["protocol"] not in {"http", "https"}:
            raise ValueError(
                f"{path}: [{section}] key 'protocol' must be http or https"
            )


def _validate_zone_name(
    alias: str, name: str, path: Path, section: str, seen: Dict[str, str]
) -> None:
    """Prevent ambiguous Kumo name mappings within an installation."""
    if alias not in {"kumocloud", "kumolocal"}:
        return
    names = {"casefold:" + name.casefold()}
    if alias == "kumolocal":
        # KumoLocal maps device names using lowercase alphanumeric characters.
        names.add("normalized:" + "".join(c.lower() for c in name if c.isalnum()))
    for normalized in names:
        if normalized in seen:
            raise ValueError(
                f"{path}: [{section}] key 'zone_name' conflicts with "
                f"[{seen[normalized]}] key 'zone_name'"
            )
        seen[normalized] = section


def _validate_zone_number(alias: str, number: int, path: Path, section: str) -> None:
    """Prevent installation settings from selecting the SHT31 test server."""
    if alias == "sht31" and number == 99:
        raise ValueError(
            f"{path}: [{section}] zone number 99 is reserved for SHT31 unit tests; "
            "choose another zone number"
        )


def _read_zones(
    config: configparser.ConfigParser, path: Path, alias: str,
    brand_policy: Optional[Dict[str, float]] = None,
) -> Dict[int, Dict[str, str]]:
    """Collect and validate zones, detecting equivalent numeric section IDs."""
    zones: Dict[int, Dict[str, str]] = {}
    seen_names: Dict[str, str] = {}
    prefix = f"{alias}.zone."
    for section in config.sections():
        if section == f"{alias}.zone":
            raise ValueError(f"{path}: [{section}] missing zone number")
        if not section.startswith(prefix):
            continue
        number_text = section[len(prefix) :]
        if not _ZONE_NUMBER.fullmatch(number_text):
            raise ValueError(f"{path}: [{section}] zone number must be nonnegative")
        try:
            number = int(number_text)
        except ValueError as exc:
            raise ValueError(f"{path}: [{section}] zone number is too large") from exc
        _validate_zone_number(alias, number, path, section)
        if number in zones:
            raise ValueError(f"{path}: [{section}] duplicate zone number {number}")
        allowed = _ZONE_KEYS | _policy_keys(alias)
        if alias == "sht31":
            allowed |= {"port", "protocol", "ca_bundle"}
        values = _read_values(config, path, section, allowed)
        override = _read_policy(values, _policy_keys(alias), path, section)
        effective = {**DEFAULT_TEMPERATURE_POLICY.get(alias, {}),
                     **(brand_policy or {}), **override}
        _validate_policy_order(effective, path, section)
        _validate_zone(alias, values, path, section)
        _validate_zone_name(alias, values["zone_name"], path, section, seen_names)
        zones[number] = values
    if not zones:
        raise ValueError(f"{path}: [{alias}] requires at least one [{prefix}NUMBER]")
    return zones


def load_settings(
    alias: str, path: Optional[Union[str, Path]] = None
) -> Tuple[Dict[int, Dict[str, str]], Optional[str]]:
    """Return per-zone metadata, including ZIP codes, and the optional fallback.

    The default path is ``site.ini`` in the project root.  Invalid settings
    and unreadable files raise ValueError with the relevant path and context.
    The returned metadata dict also exposes temperature_policy, warning_policy,
    and section_values attributes for callers needing section-level settings.
    """
    config_path = (
        Path(path) if path is not None else Path(__file__).parent.parent / "site.ini"
    )
    config = _read_config(config_path)
    if not config.has_section(alias):
        raise ValueError(f"{config_path}: missing required section [{alias}]")
    keys = _policy_keys(alias)
    allowed = {"zip_code"} | keys
    if alias == "sht31":
        allowed |= _SHT31_KEYS
    values = _read_values(config, config_path, alias, allowed)
    if alias == "sht31":
        from deployment_start import noip_settings
        from src import sht31_settings

        noip_settings(config, config_path)
        sht31_settings.validate_server_values(values, config_path)
    policy = _read_policy(values, keys, config_path, alias)
    effective = {**DEFAULT_TEMPERATURE_POLICY.get(alias, {}), **policy}
    _validate_policy_order(effective, config_path, alias)
    warning_policy = read_warning_policy(config, config_path)
    zones = ZoneSettings()
    zones.update(_read_zones(config, config_path, alias, policy))
    zones.temperature_policy = policy
    zones.warning_policy = warning_policy
    zones.section_values = values
    return zones, values.get("zip_code")
