"""Read standalone SHT31 server settings without requiring thermostat zones."""

import re
import ssl
from pathlib import Path
from typing import Dict, Optional, Union

_INTEGER_SETTINGS = {
    "i2c_bus": (0, 255),
    "i2c_address": (0x44, 0x45),
    "sda_pin": (0, 27),
    "scl_pin": (0, 27),
    "addr_pin": (0, 27),
    "alert_pin": (0, 27),
    "server_port": (1, 65535),
}


def _integer_value(value: str, key: str, path: Path) -> int:
    """Parse a bounded decimal integer, or an SHT31 hexadecimal address."""
    base = 16 if key == "i2c_address" and value.lower().startswith("0x") else 10
    pattern = r"0[xX][0-9a-fA-F]+" if base == 16 else r"[0-9]+"
    minimum, maximum = _INTEGER_SETTINGS[key]
    if not re.fullmatch(pattern, value):
        raise ValueError(f"{path}: [sht31] invalid key '{key}': expected integer")
    try:
        number = int(value, base)
    except ValueError as exc:
        raise ValueError(f"{path}: [sht31] invalid key '{key}': integer too large") \
            from exc
    if not minimum <= number <= maximum:
        raise ValueError(
            f"{path}: [sht31] invalid key '{key}': expected {minimum}..{maximum}"
        )
    return number


def validate_server_values(
    values: Dict[str, str], path: Path
) -> Dict[str, Union[int, str]]:
    """Validate server fields in a parsed SHT31 section and return typed values."""
    result: Dict[str, Union[int, str]] = {}
    for key in _INTEGER_SETTINGS:
        if key in values:
            result[key] = _integer_value(values[key].strip(), key, path)
    if "server_protocol" in values:
        protocol = values["server_protocol"].strip().lower()
        if protocol not in {"http", "https"}:
            raise ValueError(
                f"{path}: [sht31] invalid key 'server_protocol': "
                "expected http or https"
            )
        result["server_protocol"] = protocol
    result.update(_validate_server_cert_values(values, path))
    return result


def _validate_server_cert_values(values: Dict[str, str], path: Path) -> Dict[str, str]:
    """Validate the optional server certificate pair without opening its files."""
    cert, key = values.get("server_cert"), values.get("server_key")
    if cert is None and key is None:
        return {}
    if not cert or not cert.strip() or not key or not key.strip():
        raise ValueError(
            f"{path}: [sht31] server_cert and server_key are both required"
        )
    if values.get("server_protocol", "http").strip().lower() != "https":
        raise ValueError(f"{path}: [sht31] server_cert requires server_protocol=https")
    return {
        "server_cert": str((path.parent / cert.strip()).resolve()),
        "server_key": str((path.parent / key.strip()).resolve()),
    }


def validate_zone_tls(values: Dict[str, str], path: Path, section: str) -> None:
    """Normalize a client CA path, without opening client-only files on a server."""
    if "ca_bundle" not in values:
        return
    value = values["ca_bundle"].strip()
    if not value:
        raise ValueError(f"{path}: [{section}] key 'ca_bundle' must not be blank")
    if values.get("protocol", "http").lower() != "https":
        raise ValueError(f"{path}: [{section}] key 'ca_bundle' requires https")
    values["ca_bundle"] = str((path.parent / value).resolve())


def validate_ca_bundle(path: str, zone: int) -> str:
    """Fail before requests if a configured client CA bundle cannot be loaded."""
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=path)
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"site.ini: [sht31.zone.{zone}] invalid key 'ca_bundle': {exc}"
        ) from exc
    return path


def server_ssl_certificate(settings: Dict[str, Union[int, str]]) -> tuple[str, str]:
    """Load a configured server certificate and key, rejecting invalid pairs."""
    cert, key = str(settings["server_cert"]), str(settings["server_key"])
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"site.ini: [sht31] invalid server_cert/server_key: {exc}"
        ) from exc
    return cert, key


def load_server_settings(
    path: Optional[Union[str, Path]] = None,
) -> Dict[str, Union[int, str]]:
    """Read optional server overrides; reject invalid values with INI context."""
    from src import site_settings

    config_path = Path(path) if path is not None else (
        Path(__file__).parent.parent / "site.ini"
    )
    try:
        config_path.stat()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ValueError(f"{config_path}: cannot read site settings: {exc}") from exc
    parser = site_settings._read_config(config_path)
    from deployment_start import noip_settings

    noip_settings(parser, config_path)
    has_zones = any(
        section == "sht31.zone" or section.startswith("sht31.zone.")
        for section in parser.sections()
    )
    if not parser.has_section("sht31"):
        if has_zones:
            raise ValueError(f"{config_path}: missing required section [sht31]")
        return {}
    values = site_settings._read_values(
        parser, config_path, "sht31", {"zip_code"} | set(_INTEGER_SETTINGS)
        | {"server_protocol", "server_cert", "server_key",
           "noip_enabled", "noip_command"}
    )
    if has_zones:
        site_settings._read_zones(parser, config_path, "sht31")
    return validate_server_values(values, config_path)
