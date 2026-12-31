"""Unit tests for installation-specific INI configuration."""

# built-in imports
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

# third-party imports

# local imports
from src import (
    blink_config,
    emulator,
    emulator_config,
    kumocloud_config,
    sht31_config,
    sht31_start,
    site_config,
    site_settings,
)
from src import thermostat_common as tc
from src import utilities as util
from src.site_settings import load_settings


class TestSiteSettings(unittest.TestCase):
    """Validate INI metadata, required values, and malformed settings."""

    def load_text(self, contents: str, alias: str) -> object:
        """Load settings from a temporary INI file."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(contents, encoding="utf-8")
            return load_settings(alias, path)

    def test_loads_zone_metadata_and_zip_codes(self) -> None:
        """Preserve sparse zone IDs, literal percent signs, and leading zeroes."""
        zones, values, policy = self.load_text(
            "[blink]\nzip_code=00123\n"
            "[blink.zone.8]\nzone_name=Camera 100%\nzip_code=00456\n"
            "[blink.zone.12]\nzone_name=Remote Camera\n",
            "blink",
        )
        self.assertEqual(zones[8]["zone_name"], "Camera 100%")
        self.assertEqual(zones[8]["zip_code"], "00456")
        self.assertEqual(set(zones), {8, 12})
        self.assertEqual(values["zip_code"], "00123")
        self.assertEqual(policy, {})

    def test_missing_file_or_integration_section_is_actionable(self) -> None:
        """Include the INI path and missing integration in configuration errors."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.ini"
            with self.assertRaisesRegex(ValueError, "cannot read site settings"):
                load_settings("nest", path)
            path.write_text("[blink]\n", encoding="utf-8")
            message = r"missing required section \[nest\]"
            with self.assertRaisesRegex(ValueError, message):
                load_settings("nest", path)

    def test_parser_error_redacts_malformed_password_value(self) -> None:
        """Do not expose a malformed password line in parser errors or tracebacks."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            marker = "invalid-line-marker"
            path.write_text(f"[honeywell]\nTCC_PASSWORD {marker}\n", encoding="utf-8")
            with self.assertRaises(ValueError) as raised:
                site_settings._read_ini(path)
            self.assertIn("line 2", str(raised.exception))
            self.assertNotIn(marker, str(raised.exception))
            self.assertTrue(raised.exception.__suppress_context__)

    def test_zone_requirements_and_unknown_keys(self) -> None:
        """Require device-specific network settings and reject unknown keys."""
        with self.assertRaisesRegex(ValueError, "requires key 'ip_address'"):
            self.load_text(
                "[kumolocal]\n[kumolocal.zone.0]\nzone_name=Living Room\n",
                "kumolocal",
            )
        with self.assertRaisesRegex(ValueError, "host_name' or 'ip_address"):
            self.load_text(
                "[mmm50]\n[mmm50.zone.0]\nzone_name=Main\n",
                "mmm50",
            )
        with self.assertRaisesRegex(ValueError, "invalid key 'unexpected'"):
            self.load_text(
                "[nest]\n[nest.zone.0]\nzone_name=Upstairs\nunexpected=value\n",
                "nest",
            )

    def test_sht31_zone_endpoint_validation(self) -> None:
        """Validate SHT31 hostnames, port boundaries, and HTTP protocols."""
        for host in ("192.0.2.1", "2001:db8::1", "sensor.example.", "a" * 63):
            with self.subTest(host=host):
                zones, _, _ = self.load_text(
                    f"[sht31]\n[sht31.zone.0]\nzone_name=Sensor\nhost_name={host}\n",
                    "sht31",
                )
                self.assertEqual(zones[0]["host_name"], host)
        for host in ("-sensor", "sensor..example", "a" * 64, "a." * 127 + "aa"):
            with self.subTest(host=host):
                with self.assertRaisesRegex(ValueError, r"\[sht31.zone.0\].*host_name"):
                    self.load_text(
                        f"[sht31]\n[sht31.zone.0]\nzone_name=Sensor\n"
                        f"host_name={host}\n",
                        "sht31",
                    )

        for port, protocol in (("1", "http"), ("65535", "HTTPS")):
            with self.subTest(port=port, protocol=protocol):
                zones, _, _ = self.load_text(
                    "[sht31]\n[sht31.zone.0]\nzone_name=Sensor\n"
                    f"ip_address=192.0.2.1\nport={port}\nprotocol={protocol}\n",
                    "sht31",
                )
                self.assertEqual(zones[0]["port"], port)
                self.assertEqual(zones[0]["protocol"], protocol)
        for port in ("0", "65536", "123456", "abc", "-1"):
            with self.subTest(port=port):
                with self.assertRaisesRegex(ValueError, r"\[sht31.zone.0\].*'port'"):
                    self.load_text(
                        "[sht31]\n[sht31.zone.0]\nzone_name=Sensor\n"
                        f"ip_address=192.0.2.1\nport={port}\n",
                        "sht31",
                    )
        with self.assertRaisesRegex(ValueError, r"\[sht31.zone.0\].*'protocol'"):
            self.load_text(
                "[sht31]\n[sht31.zone.0]\nzone_name=Sensor\n"
                "ip_address=192.0.2.1\nprotocol=ftp\n",
                "sht31",
            )

    def test_zone_validation_order_and_ip_errors(self) -> None:
        """Preserve shared validation and the order of SHT31 zone errors."""
        for alias in ("kumolocal", "mmm50", "sht31"):
            with self.subTest(alias=alias):
                with self.assertRaisesRegex(ValueError, r"site.ini: \[.*\].*IP"):
                    self.load_text(
                        f"[{alias}]\n[{alias}.zone.0]\nzone_name=Room\n"
                        "ip_address=bad\n",
                        alias,
                    )
        zone = {
            "zone_name": "Sensor",
            "host_name": "-bad",
            "zip_code": "1234",
            "port": "0",
            "protocol": "ftp",
        }
        for key in ("zip_code", "host_name", "port", "protocol"):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, f"key '{key}'"):
                    contents = "".join(
                        f"{name}={value}\n" for name, value in zone.items()
                    )
                    self.load_text(f"[sht31]\n[sht31.zone.0]\n{contents}", "sht31")
                del zone[key]
                if key == "host_name":
                    zone["ip_address"] = "192.0.2.1"

    def test_zip_and_duplicate_zone_validation(self) -> None:
        """Reject malformed ZIP codes and numeric duplicate zone identifiers."""
        with self.assertRaisesRegex(ValueError, "five US digits"):
            self.load_text(
                "[nest]\n[nest.zone.0]\nzone_name=Room\nzip_code=1234\n",
                "nest",
            )
        with self.assertRaisesRegex(ValueError, "duplicate zone number"):
            self.load_text(
                "[nest]\n[nest.zone.01]\nzone_name=Room\n"
                "[nest.zone.1]\nzone_name=Other\n",
                "nest",
            )

    def test_sht31_hardware_values_are_checked(self) -> None:
        """Reject invalid GPIO, unsupported keys, and the reserved test zone."""
        with self.assertRaisesRegex(ValueError, "key 'sda_pin'"):
            self.load_text(
                "[sht31]\nsda_pin=31\n" "[sht31.zone.0]\nzone_name=Sensor\n",
                "sht31",
            )
        with self.assertRaisesRegex(ValueError, "invalid key 'noip_command'"):
            self.load_text(
                "[sht31]\nnoip_command=./noip\n" "[sht31.zone.0]\nzone_name=Sensor\n",
                "sht31",
            )
        with self.assertRaisesRegex(ValueError, "requires server_cert and server_key"):
            self.load_text(
                "[sht31]\nserver_protocol=https\n"
                "[sht31.zone.0]\nzone_name=Sensor\nip_address=192.0.2.1\n",
                "sht31",
            )
        with self.assertRaisesRegex(ValueError, "reserved for unit tests"):
            self.load_text(
                "[sht31]\n[sht31.zone.99]\nzone_name=Sensor\n",
                "sht31",
            )

    def test_sht31_integer_ranges_and_formats(self) -> None:
        """Accept inclusive boundaries and reject malformed or out-of-range values."""
        ranges = (
            ("i2c_bus", 0, 255),
            ("i2c_address", 68, 69),
            ("sda_pin", 0, 27),
            ("scl_pin", 0, 27),
            ("addr_pin", 0, 27),
            ("alert_pin", 0, 27),
            ("server_port", 1, 65535),
        )
        for key, minimum, maximum in ranges:
            for value in (minimum, maximum):
                with self.subTest(key=key, value=value):
                    self.load_text(
                        f"[sht31]\n{key}={value}\n"
                        "[sht31.zone.0]\nzone_name=Sensor\nip_address=192.0.2.1\n",
                        "sht31",
                    )
            for value in (minimum - 1, maximum + 1):
                with self.subTest(key=key, value=value):
                    with self.assertRaisesRegex(ValueError, f"key '{key}' must be"):
                        self.load_text(
                            f"[sht31]\n{key}={value}\n"
                            "[sht31.zone.0]\nzone_name=Sensor\nip_address=192.0.2.1\n",
                            "sht31",
                        )
        for value in ("0x44", "0X45"):
            with self.subTest(value=value):
                self.load_text(
                    f"[sht31]\ni2c_address={value}\n"
                    "[sht31.zone.0]\nzone_name=Sensor\nip_address=192.0.2.1\n",
                    "sht31",
                )
        for key, value in (("i2c_address", "0xGG"), ("i2c_bus", "0x44")):
            with self.subTest(key=key, value=value):
                with self.assertRaisesRegex(ValueError, f"invalid integer for '{key}'"):
                    self.load_text(
                        f"[sht31]\n{key}={value}\n"
                        "[sht31.zone.0]\nzone_name=Sensor\nip_address=192.0.2.1\n",
                        "sht31",
                    )

    def test_sht31_validation_error_order(self) -> None:
        """Validate No-IP first, integer settings second, and protocol last."""
        values = {
            "noip_enabled": "invalid",
            "i2c_bus": "invalid",
            "server_protocol": "invalid",
        }
        for key, message in (
            ("noip_enabled", "noip_enabled must be true or false"),
            ("i2c_bus", "invalid integer for 'i2c_bus'"),
            ("server_protocol", "server_protocol' must be http or https"),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                settings = "".join(
                    f"{name}={value}\n" for name, value in values.items()
                )
                self.load_text(
                    f"[sht31]\n{settings}"
                    "[sht31.zone.0]\nzone_name=Sensor\nip_address=192.0.2.1\n",
                    "sht31",
                )
            del values[key]

    def test_temperature_policy_bounds_and_defaults(self) -> None:
        """Parse valid per-brand policies and reject out-of-range controls."""
        zones, _, policy = self.load_text(
            "[nest]\nmax_heat_setpoint=68\nsafety_heat_temperature=46\n"
            "[nest.zone.0]\nzone_name=Upstairs\n",
            "nest",
        )
        self.assertEqual(zones[0]["zone_name"], "Upstairs")
        self.assertEqual(policy["max_heat_setpoint"], 68)
        self.assertEqual(policy["safety_heat_temperature"], 46)
        with self.assertRaisesRegex(ValueError, "whole number"):
            self.load_text(
                "[nest]\nmax_heat_setpoint=86\n" "[nest.zone.0]\nzone_name=Upstairs\n",
                "nest",
            )

    def test_temperature_policy_metadata_hooks(self) -> None:
        """Preserve brand-specific policy keys outside the common module."""
        cases = [
            (kumocloud_config, SimpleNamespace(zone_number=0, zone_name="Kitchen"), 64),
            (kumocloud_config, None, 62),
            (emulator_config, SimpleNamespace(zone_number=0, zone_name=1), 64),
            (emulator_config, None, 62),
            (blink_config, SimpleNamespace(zone_number=1), 64),
        ]
        metadata = {
            0: {"zone_name": "Living Room", "max_heat_setpoint": 62},
            1: {"zone_name": "Kitchen", "max_heat_setpoint": 64},
        }
        for config, thermostat, expected in cases:
            with (
                self.subTest(alias=config.ALIAS, thermostat=thermostat),
                patch.dict(config.metadata, metadata, clear=True),
            ):
                zone = tc.ThermostatCommonZone()
                zone.thermostat_type = config.ALIAS
                zone.zone_number = 0
                zone.Thermostat = thermostat
                self.assertEqual(
                    zone.get_temperature_policy("max_heat_setpoint", 68), expected
                )
        zone.thermostat_type = "unknown"
        self.assertEqual(zone.get_temperature_policy("max_heat_setpoint", 68), 68)

    def test_scheduled_policy_is_loaded_and_used(self) -> None:
        """Use INI warning thresholds and integration overrides in heat/cool modes."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(
                "[temperature_policy]\nmax_scheduled_heat_allowed=72\n"
                "min_scheduled_cool_allowed=69\n"
                "[emulator]\nmax_scheduled_heat_allowed=71\n"
                "max_heat_setpoint=65\n"
                "[emulator.zone.0]\nzone_name=Room\nmax_heat_setpoint=63\n",
                encoding="utf-8",
            )
            zones, _, policy = load_settings("emulator", path)
            self.assertEqual(policy["max_scheduled_heat_allowed"], 71)
            self.assertEqual(policy["min_scheduled_cool_allowed"], 69)
            zone = tc.ThermostatCommonZone()
            zone.thermostat_type = "emulator"
            zone.zone_number = 0
            with (
                patch.object(emulator_config, "metadata", zones),
                patch.object(
                    emulator_config, "temperature_policy", policy, create=True
                ),
                patch.object(zone, "get_heat_setpoint_raw", return_value=70),
                patch.object(zone, "get_schedule_heat_sp", return_value=65),
                patch.object(zone, "get_cool_setpoint_raw", return_value=75),
                patch.object(zone, "get_schedule_cool_sp", return_value=78),
            ):
                self.assertEqual(
                    zone.get_temperature_policy("max_heat_setpoint", 66), 63
                )
                zone._configure_heat_mode()
                self.assertEqual(zone.global_limit, 71)
                zone._configure_cool_mode()
                self.assertEqual(zone.global_limit, 69)
                zone._configure_dry_mode()
                self.assertEqual(zone.global_limit, 69)

    def test_integration_without_zones_reports_missing_configuration(self) -> None:
        """A section without zones must report the missing zone requirement."""
        with self.assertRaisesRegex(ValueError, "requires at least one"):
            self.load_text("[emulator]\nzip_code=12345\n", "emulator")

    def test_invalid_scheduled_policy_is_rejected(self) -> None:
        """Reject invalid or out-of-range global and per-integration limits."""
        for value in ("bad", "nan", "151"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "key"):
                self.load_text(
                    "[temperature_policy]\nmax_scheduled_heat_allowed="
                    f"{value}\n[emulator]\n[emulator.zone.0]\nzone_name=Room\n",
                    "emulator",
                )

    def test_integration_applies_per_zone_temperature_policy(self) -> None:
        """Use per-zone setpoints ahead of thermostat and project defaults."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(
                "[temperature_policy]\nmax_scheduled_heat_allowed=73\n"
                "[emulator]\nmax_heat_setpoint=65\n"
                "[emulator.zone.0]\nzone_name=Room\nmax_heat_setpoint=63\n",
                encoding="utf-8",
            )
            config = {
                "ALIAS": "emulator",
                "metadata": {},
                "supported_configs": {},
                "argv": ["supervise.py", "emulator", "0"],
                "MAX_HEAT_SETPOINT": 66,
                "MIN_COOL_SETPOINT": 78,
            }
            site_config.load_module_settings(config, path)
            self.assertEqual(
                config["temperature_policy"]["max_scheduled_heat_allowed"], 73
            )
            zone = emulator.ThermostatZone.__new__(emulator.ThermostatZone)
            zone.thermostat_type = "emulator"
            zone.zone_number = 0
            zone.Thermostat = SimpleNamespace(zone_name=0)
            with (
                patch.object(emulator_config, "metadata", config["metadata"]),
                patch.object(
                    emulator_config,
                    "temperature_policy",
                    config["temperature_policy"],
                    create=True,
                ),
            ):
                self.assertEqual(zone.get_schedule_heat_sp(), 63)

    def test_kumocloud_policy_follows_zone_name_after_reordering(self) -> None:
        """A remapped cloud index must not select another device's policy."""
        zone = tc.ThermostatCommonZone()
        zone.thermostat_type = "kumocloud"
        zone.zone_number = 0
        zone.Thermostat = SimpleNamespace(zone_number=0, zone_name="Room A")
        metadata = {
            0: {"zone_name": "Room B", "max_heat_setpoint": "60"},
            1: {"zone_name": "Room A", "max_heat_setpoint": "65"},
        }
        with patch.object(kumocloud_config, "metadata", metadata):
            self.assertEqual(zone.get_temperature_policy("max_heat_setpoint", 68), 65)

    @unittest.skipUnless(hasattr(time, "tzset"), "requires Unix timezone support")
    def test_configure_timezone(self) -> None:
        """Apply a valid IANA timezone and reject an invalid configured value."""
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            path = Path(directory) / "site.ini"
            path.write_text("[deployment]\ntimezone=Etc/UTC\n", encoding="utf-8")
            try:
                site_settings.configure_timezone(path)
                self.assertEqual(os.environ["TZ"], "Etc/UTC")
                self.assertEqual(time.localtime(0).tm_hour, 0)
                path.write_text("[deployment]\ntimezone=Not/AZone\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "invalid timezone"):
                    site_settings.configure_timezone(path)
            finally:
                os.environ.pop("TZ", None)
                time.tzset()
        time.tzset()

    def test_timezone_without_tzset_uses_system_timezone(self) -> None:
        """A configured timezone warns without changing TZ when tzset is absent."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(
                "[deployment]\ntimezone=America/Chicago\n", encoding="utf-8"
            )
            with (
                patch.object(site_settings, "time", SimpleNamespace()),
                patch.dict(os.environ, {"TZ": "existing"}),
                self.assertWarnsRegex(RuntimeWarning, "system timezone"),
            ):
                site_settings.configure_timezone(path)
                self.assertEqual(os.environ["TZ"], "existing")

    def test_timezone_may_be_omitted_from_deployment(self) -> None:
        """An empty deployment section leaves the existing timezone unchanged."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text("[deployment]\n# timezone omitted\n", encoding="utf-8")
            with (
                patch.object(site_settings, "time", SimpleNamespace()),
                patch.dict(os.environ, {"TZ": "existing"}),
                patch.object(site_settings.warnings, "warn") as warn,
            ):
                site_settings.configure_timezone(path)
                self.assertEqual(os.environ["TZ"], "existing")
                warn.assert_not_called()

    def test_package_import_without_tzset(self) -> None:
        """Package startup succeeds without tzset for configured or omitted zones."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src"
            source.mkdir()
            for name in ("__init__.py", "site_settings.py"):
                shutil.copy(Path(site_settings.__file__).parent / name, source / name)
            for setting in ("timezone=America/Chicago\n", "# timezone omitted\n"):
                with self.subTest(setting=setting):
                    (root / "site.ini").write_text(
                        "[deployment]\n" + setting, encoding="utf-8"
                    )
                    result = subprocess.run(
                        [
                            sys.executable,
                            "-c",
                            "import time; "
                            "delattr(time, 'tzset') "
                            "if hasattr(time, 'tzset') else None; "
                            "import src",
                        ],
                        cwd=root,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        "system timezone" in result.stderr,
                        setting.startswith("timezone="),
                    )

    def test_noip_flag_and_desktop_startup(self) -> None:
        """Run No-IP only when enabled; always start the SHT31 server."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            self.assertFalse(site_settings.noip_enabled(path))
            for value, enabled in (("true", True), ("false", False)):
                path.write_text(f"[sht31]\nnoip_enabled={value}\n", encoding="utf-8")
                self.assertEqual(site_settings.noip_enabled(path), enabled)
                with (
                    patch.object(
                        sht31_start.site_config, "ensure_module_settings"
                    ) as validate,
                    patch.object(site_settings, "noip_enabled", return_value=enabled),
                    patch.object(sht31_start.subprocess, "run") as run,
                    patch.object(sht31_start.runpy, "run_module") as server,
                ):
                    sht31_start.main()
                    validate.assert_called_once_with(vars(sht31_start.sht31_config))
                    self.assertEqual(run.call_count, int(enabled))
                    server.assert_called_once_with(
                        "src.sht31_flask_server", run_name="__main__"
                    )
            path.write_text("[sht31]\nnoip_enabled=maybe\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "noip_enabled"):
                site_settings.noip_enabled(path)
            with (
                patch.object(site_settings, "noip_enabled", return_value=True),
                patch.object(
                    sht31_start.site_config, "ensure_module_settings"
                ) as validate,
                patch.object(
                    sht31_start.subprocess,
                    "run",
                    side_effect=subprocess.TimeoutExpired("noip2", 15),
                ),
                patch.object(sht31_start.runpy, "run_module") as server,
            ):
                sht31_start.main()
                validate.assert_called_once_with(vars(sht31_start.sht31_config))
                server.assert_called_once()

    def test_sht31_startup_requires_valid_site_settings(self) -> None:
        """Do not start No-IP or Flask when deferred settings validation fails."""
        with (
            patch.object(
                sht31_start.site_config,
                "ensure_module_settings",
                side_effect=ValueError("invalid SHT31 settings"),
            ) as validate,
            patch.object(sht31_start.site_settings, "noip_enabled") as noip_enabled,
            patch.object(sht31_start.runpy, "run_module") as server,
        ):
            with self.assertRaisesRegex(ValueError, "invalid SHT31 settings"):
                sht31_start.main()

        validate.assert_called_once_with(vars(sht31_start.sht31_config))
        noip_enabled.assert_not_called()
        server.assert_not_called()

    def test_sht31_entry_point_rejects_invalid_settings(self) -> None:
        """The standalone entry point must not call app.run for invalid settings."""
        with (
            patch.object(
                site_config,
                "ensure_module_settings",
                side_effect=ValueError("invalid SHT31 settings"),
            ) as validate,
            patch("flask.Flask.run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "invalid SHT31 settings"):
                runpy.run_module("src.sht31_flask_server", run_name="__main__")
        validate.assert_called_once()
        run.assert_not_called()

    def test_sht31_entry_point_runs_with_valid_settings(self) -> None:
        """The standalone entry point must start Flask with configured settings."""
        with (
            patch.object(site_config, "ensure_module_settings") as validate,
            patch.object(util, "log_stdout_to_stderr", False),
            patch("src.environment.get_python_version"),
            patch("src.environment.is_raspberrypi_environment", return_value=True),
            patch.object(sys, "argv", ["src.sht31_flask_server"]),
            patch(
                "src.utilities.UserInputs.get_user_inputs",
                return_value=False,
            ),
            patch("src.flask_generic.schedule_ipban_block_list_report"),
            patch.object(sht31_config, "FLASK_PORT", 9443),
            patch.object(
                sht31_config,
                "FLASK_SSL_CERT",
                ("cert.pem", "key.pem"),
            ),
            patch("flask.Flask.run") as run,
        ):
            runpy.run_module("src.sht31_flask_server", run_name="__main__")

        validate.assert_called_once_with(vars(sht31_config))
        run.assert_called_once_with(
            host="0.0.0.0",
            port=9443,
            debug=False,
            threaded=True,
            ssl_context=("cert.pem", "key.pem"),
        )


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
