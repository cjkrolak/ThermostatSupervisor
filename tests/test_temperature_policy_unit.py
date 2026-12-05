"""Tests for INI-backed temperature policy without thermostat hardware."""

import io
import itertools
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src import (
    emulator, emulator_config, kumocloud, kumocloud_config, kumolocal,
    kumolocal_config, nest, nest_config, site_config, site_settings,
    thermostat_common,
)


class TemperaturePolicyTests(unittest.TestCase):
    """Exercise validation, fallback, overrides, and runtime consumers."""

    def load(self, text: str, alias: str = "nest"):
        """Parse a mocked site file through the normal configuration loader."""
        with patch.object(Path, "open", return_value=io.StringIO(text)):
            return site_settings.load_settings(alias, "site.ini")

    def test_loader_contract_and_policy(self) -> None:
        """Retain the two-item contract and expose configured policy."""
        zones, zipcode = self.load(
            "[temperature_policy]\nmax_scheduled_heat_allowed=73.5\n"
            "min_scheduled_cool_allowed=67\n[nest]\n"
            "max_heat_setpoint=68\nsafety_heat_temperature=43\n"
            "[nest.zone.7]\nzone_name=Room\nmax_heat_setpoint=65\n"
        )
        self.assertIsNone(zipcode)
        self.assertEqual(zones[7]["max_heat_setpoint"], "65")
        self.assertEqual(zones.temperature_policy["max_heat_setpoint"], 68)
        self.assertEqual(zones.warning_policy["max_scheduled_heat_allowed"], 73.5)
        self.assertEqual(zones.warning_policy["min_scheduled_cool_allowed"], 67)

    def test_invalid_temperatures_report_context(self) -> None:
        """Reject blank, nonfinite, malformed, and out-of-range values."""
        for value in ("", "NaN", "inf", "hot", "-41", "151"):
            for section, key in (
                ("nest", "max_heat_setpoint"),
                ("nest.zone.7", "safety_cool_temperature"),
                ("temperature_policy", "min_scheduled_cool_allowed"),
            ):
                with self.subTest(section=section, value=value):
                    sections = {
                        "nest": "",
                        "nest.zone.7": "zone_name=Room\n",
                        "temperature_policy": "",
                    }
                    sections[section] += f"{key}={value}\n"
                    text = "".join(f"[{s}]\n{v}" for s, v in sections.items())
                    with self.assertRaises(ValueError) as raised:
                        self.load(text)
                    for part in ("site.ini", f"[{section}]", key):
                        self.assertIn(part, str(raised.exception))

    def test_control_temperature_bounds(self) -> None:
        """All brands accept inclusive bounds and equal setpoints."""
        for alias in ("nest", "kumocloud", "kumolocal", "emulator"):
            zone_field = "ip_address=192.0.2.1\n" if alias == "kumolocal" else ""
            for heat, cool in ((50, 60), (85, 89), (70, 70)):
                text = (
                    f"[{alias}]\nmax_heat_setpoint={heat}\n"
                    f"min_cool_setpoint={cool}\n"
                    f"[{alias}.zone.0]\nzone_name=Room\n{zone_field}"
                )
                with self.subTest(alias=alias, heat=heat, cool=cool):
                    self.load(text, alias)

    def test_invalid_control_temperatures(self) -> None:
        """Reject out-of-range and fractional controls at either policy level."""
        aliases = ("nest", "kumocloud", "kumolocal", "emulator")
        cases = (
            ("max_heat_setpoint", "49"), ("max_heat_setpoint", "86"),
            ("min_cool_setpoint", "59"), ("min_cool_setpoint", "90"),
            ("max_heat_setpoint", "68.5"),
            ("max_heat_setpoint", "68.0000000000000001"),
        )
        for alias, (key, value), at_zone in itertools.product(
            aliases, cases, (False, True)
        ):
            section = f"{alias}.zone.0" if at_zone else alias
            zone_field = "ip_address=192.0.2.1\n" if alias == "kumolocal" else ""
            brand = "" if at_zone else f"{key}={value}\n"
            zone = f"{key}={value}\n" if at_zone else ""
            text = (f"[{alias}]\n{brand}[{alias}.zone.0]\n"
                    f"zone_name=Room\n{zone_field}{zone}")
            with self.subTest(alias=alias, key=key, value=value, section=section):
                with self.assertRaises(ValueError) as raised:
                    self.load(text, alias)
                self.assertIn(f"[{section}]", str(raised.exception))
                self.assertIn(key, str(raised.exception))

    def test_nest_safety_bounds_and_precision(self) -> None:
        """Validate Nest safety values before their integer conversion."""
        for key, good, bad_values in (
            ("safety_heat_temperature", ("40", "60"), ("39", "61", "45.5")),
            ("safety_cool_temperature", ("70", "89"), ("69", "90", "75.5")),
        ):
            for value in good:
                self.load(f"[nest]\n{key}={value}\n[nest.zone.0]\nzone_name=R\n")
            for value in bad_values:
                with self.subTest(key=key, value=value):
                    with self.assertRaises(ValueError) as raised:
                        self.load(
                            f"[nest]\n[nest.zone.0]\nzone_name=R\n{key}={value}\n"
                        )
                    self.assertIn(key, str(raised.exception))

    def test_effective_heat_cool_order(self) -> None:
        """Reject inversions at brand and zone level, including inherited defaults."""
        for alias, field in (
            ("nest", ""), ("kumocloud", ""),
            ("kumolocal", "ip_address=192.0.2.1\n"), ("emulator", ""),
        ):
            for brand, override, section in (
                ("max_heat_setpoint=80\n", "", alias),
                ("", "max_heat_setpoint=80\n", f"{alias}.zone.0"),
                ("max_heat_setpoint=70\nmin_cool_setpoint=80\n",
                 "min_cool_setpoint=65\n", f"{alias}.zone.0"),
            ):
                with self.subTest(alias=alias, section=section):
                    text = (f"[{alias}]\n{brand}[{alias}.zone.0]\n"
                            f"zone_name=Room\n{field}{override}")
                    with self.assertRaises(ValueError) as raised:
                        self.load(text, alias)
                    for part in ("site.ini", f"[{section}]", "max_heat_setpoint",
                                 "min_cool_setpoint"):
                        self.assertIn(part, str(raised.exception))

    def test_consumers_use_brand_and_zone_values(self) -> None:
        """Each policy consumer uses zone, brand, then historical defaults."""
        for module, integration in (
            (nest_config, nest), (kumocloud_config, kumocloud),
            (kumolocal_config, kumolocal), (emulator_config, emulator),
        ):
            with self.subTest(alias=module.ALIAS):
                zone = integration.ThermostatZone.__new__(integration.ThermostatZone)
                zone.thermostat_type = module.ALIAS
                zone.zone_number = 7
                zone.Thermostat = SimpleNamespace(zone_name=7, _bound_zone_name=None)
                metadata = {7: {"zone_name": "Room", "max_heat_setpoint": "64"}}
                with patch.object(module, "metadata", metadata), patch.object(
                    module, "temperature_policy", {"min_cool_setpoint": 76},
                    create=True,
                ):
                    self.assertEqual(zone.get_schedule_heat_sp(), 64)
                    self.assertEqual(zone.get_schedule_cool_sp(), 76)
                    del metadata[7]["max_heat_setpoint"]
                    self.assertEqual(
                        zone.get_schedule_heat_sp(), float(module.MAX_HEAT_SETPOINT)
                    )

    def test_cloud_reorders_follow_bound_name(self) -> None:
        """Cloud overrides follow discovered identity rather than old index."""
        zone = kumocloud.ThermostatZone.__new__(kumocloud.ThermostatZone)
        zone.thermostat_type = "kumocloud"
        zone.zone_number = 0
        zone.Thermostat = SimpleNamespace(_bound_zone_name="Room")
        metadata = {
            0: {"zone_name": "Other", "max_heat_setpoint": "62"},
            4: {"zone_name": "ROOM", "max_heat_setpoint": "67"},
        }
        with patch.object(kumocloud_config, "metadata", metadata):
            self.assertEqual(zone.get_schedule_heat_sp(), 67)

    def test_nest_safety_values(self) -> None:
        """Nest safety readings use configured zone and thermostat values."""
        zone = nest.ThermostatZone.__new__(nest.ThermostatZone)
        zone.thermostat_type = "nest"
        zone.zone_number = 3
        with patch.object(
            nest_config, "metadata", {3: {"safety_heat_temperature": "42"}}
        ), patch.object(
            nest_config, "temperature_policy", {"safety_cool_temperature": 80},
            create=True,
        ), patch.object(zone, "is_heat_mode", return_value=True), patch.object(
            zone, "is_auto_mode", return_value=False
        ):
            self.assertEqual(zone.get_safety_temperature(), 42)
            zone.is_heat_mode.return_value = False
            self.assertEqual(zone.get_safety_temperature(), 80)

    def test_module_load_applies_policy(self) -> None:
        """Real loading propagates brand, zone and warning policy to consumers."""
        text = (
            "[temperature_policy]\nmax_scheduled_heat_allowed=72\n"
            "[nest]\nmax_heat_setpoint=68\n"
            "[nest.zone.7]\nzone_name=Room\nmin_cool_setpoint=77\n"
        )
        replacements = {
            "metadata": {},
            "supported_configs": dict(nest_config.supported_configs),
            "argv": list(nest_config.argv),
        }
        with patch.dict(vars(nest_config), replacements), patch.object(
            Path, "open", return_value=io.StringIO(text)
        ):
            site_config.load_module_settings(vars(nest_config))
            zone = nest.ThermostatZone.__new__(nest.ThermostatZone)
            zone.thermostat_type = "nest"
            zone.zone_number = 7
            self.assertEqual(zone.get_schedule_heat_sp(), 68)
            self.assertEqual(zone.get_schedule_cool_sp(), 77)
            self.assertEqual(zone.get_warning_limit("max_scheduled_heat_allowed", 74),
                             72)

    def test_warning_limits_applied_in_modes(self) -> None:
        """Heat, cool and dry modes use INI thresholds when configuring warnings."""
        zone = thermostat_common.ThermostatCommonZone()
        zone.thermostat_type = "nest"
        with patch.object(
            nest_config, "warning_policy",
            {"max_scheduled_heat_allowed": 71, "min_scheduled_cool_allowed": 69},
            create=True,
        ), patch.object(zone, "get_heat_setpoint_raw", return_value=65), patch.object(
            zone, "get_schedule_heat_sp", return_value=65
        ), patch.object(zone, "get_cool_setpoint_raw", return_value=75), patch.object(
            zone, "get_schedule_cool_sp", return_value=75
        ):
            zone._configure_heat_mode()
            self.assertEqual(zone.global_limit, 71)
            zone._configure_cool_mode()
            self.assertEqual(zone.global_limit, 69)
            zone._configure_dry_mode()
            self.assertEqual(zone.global_limit, 69)

    def test_warning_limits_and_emulator_without_section(self) -> None:
        """Global thresholds apply even when emulator metadata is omitted."""
        config = {
            "ALIAS": "emulator",
            "metadata": {0: {"zone_name": "Emulator"}},
            "supported_configs": {"zones": [0]},
        }
        text = "[temperature_policy]\nmax_scheduled_heat_allowed=71\n"
        with patch.object(Path, "exists", return_value=True), patch.object(
            Path, "open", return_value=io.StringIO(text)
        ):
            site_config.initialize_emulator_settings(config)
        self.assertEqual(config["warning_policy"]["max_scheduled_heat_allowed"], 71)
        zone = thermostat_common.ThermostatCommonZone()
        zone.thermostat_type = "emulator"
        with patch.object(emulator_config, "warning_policy", config["warning_policy"],
                          create=True):
            self.assertEqual(zone.get_warning_limit("max_scheduled_heat_allowed", 74),
                             71)
            self.assertEqual(zone.get_warning_limit("min_scheduled_cool_allowed", 68),
                             68)

    def test_invalid_emulator_global_policy_fails_on_selection(self) -> None:
        """Defer import errors but report invalid policy when emulator is selected."""
        config = {"ALIAS": "emulator"}
        text = "[temperature_policy]\nmax_scheduled_heat_allowed=bad\n"
        with patch.object(Path, "exists", return_value=True), patch.object(
            Path, "open", side_effect=lambda *args, **kwargs: io.StringIO(text)
        ):
            site_config.initialize_emulator_settings(config)
            with self.assertRaisesRegex(ValueError, "max_scheduled_heat_allowed"):
                site_config.ensure_module_settings(config)

    def test_sensor_network_validation(self) -> None:
        """Reject invalid sensor ports and protocols with contextual errors."""
        base = "[sht31]\n[sht31.zone.0]\nzone_name=Sensor\n"
        for field in ("port=0", "port=65536", "port=abc", "protocol=ftp"):
            with self.subTest(field=field), self.assertRaises(ValueError) as raised:
                self.load(base + field + "\n", "sht31")
            self.assertIn("[sht31.zone.0]", str(raised.exception))
            self.assertIn(field.split("=")[0], str(raised.exception))
        zones, _ = self.load(base + "port=443\nprotocol=HTTPS\n", "sht31")
        self.assertEqual(zones[0]["protocol"], "https")
        with self.assertRaises(ValueError) as raised:
            self.load("[sht31]\ni2c_bus=999\n[sht31.zone.0]\nzone_name=S\n", "sht31")
        self.assertIn("[sht31]", str(raised.exception))
        self.assertIn("i2c_bus", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
