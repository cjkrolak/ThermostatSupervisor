"""Load installation-specific thermostat metadata from an INI file.

KumoCloud zone numbers are initial configuration only: discovery can replace
them at runtime.  Loading settings does not perform discovery or other I/O
apart from reading the requested file.
"""

import configparser
import ipaddress
import re
from pathlib import Path
from typing import Dict, Optional, Set, Tuple, Union


_ZONE_KEYS = {"zone_name", "host_name", "ip_address", "zip_code", "serial_number"}
_HOST_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_ZIP_CODE = re.compile(r"[0-9]{5}")
_ZONE_NUMBER = re.compile(r"[0-9]+")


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
    config: configparser.ConfigParser, path: Path, alias: str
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
        values = _read_values(config, path, section, _ZONE_KEYS)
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
    """
    config_path = (
        Path(path) if path is not None else Path(__file__).parent.parent / "site.ini"
    )
    config = _read_config(config_path)
    if not config.has_section(alias):
        raise ValueError(f"{config_path}: missing required section [{alias}]")
    values = _read_values(config, config_path, alias, {"zip_code"})
    return _read_zones(config, config_path, alias), values.get("zip_code")
