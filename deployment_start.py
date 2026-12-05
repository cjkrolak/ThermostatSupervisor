#!/usr/bin/env python3
"""Initialize deployment settings before starting a Python application module."""

import configparser
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def read_settings(path: Path) -> configparser.ConfigParser:
    """Read optional site settings, rejecting unreadable or malformed files."""
    settings = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        with path.open(encoding="utf-8") as source:
            settings.read_file(source, source=str(path))
    except FileNotFoundError:
        return settings
    except (OSError, UnicodeError, configparser.Error) as exc:
        raise ValueError(f"{path}: cannot read settings: {exc}") from exc
    if settings.defaults():
        raise ValueError(f"{path}: [DEFAULT] keys are not supported")
    return settings


def section_values(
    settings: configparser.ConfigParser, section: str, allowed: Set[str]
) -> Dict[str, str]:
    """Return deployment section values after rejecting unknown or blank keys."""
    if not settings.has_section(section):
        return {}
    values = dict(settings.items(section, raw=True))
    for key, value in values.items():
        if key not in allowed or not value.strip():
            raise ValueError(f"[{section}] invalid or blank key '{key}'")
        values[key] = value.strip()
    return values


def validate_timezone(value: str) -> str:
    """Validate an IANA timezone before exporting it to the process."""
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(
            f"invalid timezone {value!r} or IANA timezone data is unavailable"
        ) from exc
    except ValueError as exc:
        raise ValueError(f"invalid timezone {value!r}") from exc
    return value


def resolve_timezone(settings: configparser.ConfigParser) -> Optional[str]:
    """Resolve an explicit timezone or preserve the system default."""
    deployment = section_values(settings, "deployment", {"timezone"})
    timezone = deployment.get("timezone", os.environ.get("TZ"))
    if timezone is None:
        return None
    if not callable(getattr(time, "tzset", None)):
        raise ValueError(
            "explicit timezone settings are unsupported on this platform: "
            "time.tzset() is unavailable"
        )
    return validate_timezone(timezone)


def configure_timezone(project: Path) -> Optional[str]:
    """Apply an explicit timezone before importing application modules."""
    timezone = resolve_timezone(read_settings(project / "site.ini"))
    if timezone is None:
        return None
    os.environ["TZ"] = timezone
    time.tzset()
    return timezone


def noip_settings(
    settings: configparser.ConfigParser, path: Path
) -> Optional[str]:
    """Validate SHT31 No-IP settings and return the enabled executable."""
    if settings.has_section("raspberry_pi"):
        raise ValueError(f"{path}: move [raspberry_pi] No-IP settings to [sht31]")
    command = settings.get("sht31", "noip_command", fallback=None)
    if command is not None:
        command = command.strip()
        if not command or not Path(command).is_absolute() or "\n" in command:
            raise ValueError(f"{path}: [sht31] noip_command must be an absolute path")
    try:
        enabled = settings.getboolean("sht31", "noip_enabled", fallback=False)
    except ValueError as exc:
        raise ValueError(f"{path}: [sht31] noip_enabled must be a boolean") from exc
    if enabled and not command:
        raise ValueError(f"{path}: [sht31] noip_command is required when enabled")
    return command if enabled else None


def deployment_settings(path: Path) -> Tuple[Optional[str], Optional[str]]:
    """Resolve timezone and optional No-IP executable without starting either."""
    settings = read_settings(path)
    timezone = resolve_timezone(settings)
    command = noip_settings(settings, path)
    return timezone, command


def start_noip(command: str) -> None:
    """Start an explicitly configured No-IP client without a shell or sudo."""
    try:
        subprocess.run([command], check=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Warning: No-IP startup failed: {exc}", file=sys.stderr)


def desktop_argument(value: str) -> str:
    """Quote one desktop Exec argument, including desktop field codes."""
    if "\n" in value or "\r" in value:
        raise ValueError("desktop paths must not contain newlines")
    value = value.replace("%", "%%")
    for character in ('\\', '"', '`', '$'):
        value = value.replace(character, "\\" + character)
    # Desktop files decode backslashes once before parsing Exec quoting.
    value = value.replace("\\", "\\\\")
    return f'"{value}"'


def install_desktop(project: Path) -> None:
    """Install a desktop entry using absolute, safely quoted local paths."""
    template = (project / "sht31_autostart_desktop").read_text(encoding="utf-8")
    command = " ".join(
        (
            desktop_argument("/usr/bin/env"),
            desktop_argument(sys.executable),
            desktop_argument(str(project / "deployment_start.py")),
            "--sht31",
        )
    )
    target = Path.home() / ".config" / "autostart" / "lxterm-autostart.desktop"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(template.replace("@EXEC@", command), encoding="utf-8")


def main(args: List[str]) -> int:
    """Initialize the environment and replace this process with the application."""
    if args == ["--install-desktop"]:
        install_desktop(Path(__file__).resolve().parent)
        return 0
    sht31 = args == ["--sht31"]
    project = Path(__file__).resolve().parent if sht31 else Path.cwd()
    timezone, noip_command = deployment_settings(project / "site.ini")
    if timezone is not None:
        os.environ["TZ"] = timezone
    os.chdir(project)
    if sht31 and noip_command:
        start_noip(noip_command)
    modules = ["src.sht31_flask_server"] if sht31 else args
    if not modules:
        raise ValueError("a Python module is required")
    # Keep the launcher importable when a container bind mount hides the copy
    # under the application directory.
    launcher_dir = str(Path(__file__).resolve().parent)
    pythonpath = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = os.pathsep.join(
        [launcher_dir, pythonpath] if pythonpath else [launcher_dir]
    )
    os.execv(sys.executable, [sys.executable, "-m", *modules])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as exc:
        print(f"Deployment startup error: {exc}", file=sys.stderr)
        sys.exit(1)
