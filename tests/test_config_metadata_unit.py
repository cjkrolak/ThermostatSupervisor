"""Unit tests for per-zone thermostat configuration metadata."""

import importlib
import os
import unittest
from unittest.mock import mock_open, patch
from urllib.parse import urlsplit

from src import (
    blink_config,
    emulator_config,
    honeywell_config,
    kumocloud_config,
    kumolocal_config,
    mmm_config,
    nest_config,
    sht31_config,
    site_config,
    thermostat_api,
)


class TestConfigMetadata(unittest.TestCase):
    """Validate metadata and default names across thermostat configs."""

    def test_metadata_covers_supported_zones(self) -> None:
        """Ensure every configured metadata map covers its supported zones."""
        configs = (
            blink_config,
            kumocloud_config,
            kumolocal_config,
            mmm_config,
            nest_config,
            sht31_config,
        )
        allowed_fields = {
            "zone_name",
            "host_name",
            "ip_address",
            "serial_number",
            "local_net_available",
            "zip_code",
        }

        for config in configs:
            with self.subTest(config=config.ALIAS):
                self.assertEqual(
                    set(config.metadata),
                    set(config.supported_configs["zones"]),
                )
                for zone_metadata in config.metadata.values():
                    self.assertIsInstance(zone_metadata.get("zone_name"), str)
                    self.assertTrue(zone_metadata["zone_name"])
                    self.assertLessEqual(set(zone_metadata), allowed_fields)

    def test_default_zone_names_are_strings(self) -> None:
        """Ensure each config exposes a displayable default zone name."""
        configs = (
            blink_config,
            emulator_config,
            honeywell_config,
            kumocloud_config,
            kumolocal_config,
            mmm_config,
            nest_config,
            sht31_config,
        )

        for config in configs:
            with self.subTest(config=config.ALIAS):
                self.assertIsInstance(config.default_zone_name, str)
                self.assertTrue(config.default_zone_name)


class TestSiteSettingsIntegration(unittest.TestCase):
    """Exercise deferred loading and thermostat-specific configuration."""

    def test_optional_emulator_settings(self) -> None:
        """Only an explicit emulator section replaces generic fallback zones."""
        replacements = {
            "metadata": dict(emulator_config.metadata),
            "supported_configs": dict(emulator_config.supported_configs),
            "argv": list(emulator_config.argv),
        }
        with patch.dict(vars(emulator_config), replacements), patch(
            "pathlib.Path.exists", return_value=True
        ), patch("pathlib.Path.open", mock_open(read_data="[nest]\n")):
            site_config.initialize_emulator_settings(vars(emulator_config))
            self.assertEqual(emulator_config.supported_configs["zones"], [0, 1])
        with patch.dict(vars(emulator_config), replacements), patch(
            "pathlib.Path.exists", return_value=True
        ), patch(
            "pathlib.Path.open", mock_open(read_data="[emulator]\n")
        ), patch.object(
            site_config.site_settings,
            "load_settings",
            return_value=({7: {"zone_name": "Test"}}, "00001"),
        ):
            site_config.initialize_emulator_settings(vars(emulator_config))
            self.assertEqual(emulator_config.supported_configs["zones"], [7])
            self.assertEqual(emulator_config.supported_configs["zip_code"], "00001")

    def test_import_load_failure_is_deferred_to_selection(self) -> None:
        """A missing file does not prevent imports but fails when selected."""
        with patch.dict(
            vars(mmm_config), {"_site_settings_loaded": False}
        ), patch.object(
            site_config.site_settings, "load_settings",
            side_effect=ValueError("site.ini: missing [mmm50]")
        ):
            site_config.initialize_module_settings(vars(mmm_config))
            with self.assertRaisesRegex(ValueError, r"site.ini.*mmm50"):
                site_config.ensure_module_settings(vars(mmm_config))
            with self.assertRaisesRegex(ValueError, r"site.ini.*mmm50"):
                thermostat_api.load_hardware_library("mmm50")

    def test_mmm_ip_only_and_zip(self) -> None:
        """An IP-only 3M50 receives the host key its client expects."""
        replacements = {
            "metadata": {},
            "supported_configs": dict(mmm_config.supported_configs),
            "argv": list(mmm_config.argv),
        }
        settings = ({7: {"zone_name": "Example", "ip_address": "192.0.2.1"}}, "00001")
        with patch.dict(vars(mmm_config), replacements), patch.object(
            site_config.site_settings, "load_settings", return_value=settings
        ):
            site_config.load_module_settings(vars(mmm_config))
            self.assertEqual(mmm_config.metadata[7]["host_name"], "")
            self.assertEqual(mmm_config.supported_configs["zip_code"], "00001")
            self.assertEqual(mmm_config.default_zone, 7)

    def test_real_ini_loader_integration(self) -> None:
        """Parse INI data through the real loader into the config module."""
        replacements = {
            "metadata": {},
            "supported_configs": dict(mmm_config.supported_configs),
            "argv": list(mmm_config.argv),
        }
        content = (
            "[mmm50]\nzip_code=00001\n[mmm50.zone.8]\n"
            "zone_name=Example\nip_address=192.0.2.8\n"
        )
        with patch.dict(vars(mmm_config), replacements), patch(
            "pathlib.Path.open", mock_open(read_data=content)
        ):
            site_config.load_module_settings(vars(mmm_config))
            self.assertEqual(mmm_config.supported_configs["zones"], [8])
            self.assertEqual(mmm_config.metadata[8]["ip_address"], "192.0.2.8")
            self.assertEqual(mmm_config.supported_configs["zip_code"], "00001")

    def test_zone_selection_and_default_use_settings(self) -> None:
        """Explicit, omitted, and invalid zone inputs use the INI zone range."""
        replacements = {
            "metadata": {},
            "supported_configs": dict(mmm_config.supported_configs),
            "argv": list(mmm_config.argv),
            "_site_settings_loaded": False,
        }
        settings = ({7: {"zone_name": "Example", "host_name": "example.test"}}, None)
        with patch.dict(vars(mmm_config), replacements), patch.object(
            site_config.site_settings, "load_settings", return_value=settings
        ), patch.dict(
            thermostat_api.SUPPORTED_THERMOSTATS,
            {"mmm50": mmm_config.supported_configs},
        ):
            for args in (["app", "mmm50"], ["app", "mmm50", "7"],
                         ["app", "-t", "mmm50"]):
                with self.subTest(args=args):
                    inputs = thermostat_api.UserInputs(argv_list=args)
                    self.assertEqual(
                        inputs.get_user_inputs(inputs.zone_name, "zone"), 7
                    )
                    self.assertEqual(
                        inputs.user_inputs[inputs.zone_name]["zone"]["valid_range"],
                        [7],
                    )
            with self.assertRaisesRegex(ValueError, r"mmm50.zone.2"):
                thermostat_api.UserInputs(argv_list=["app", "mmm50", "2"])

    def test_kumocloud_accepts_discovered_zone_number(self) -> None:
        """Cloud indices may differ from the initial INI mapping."""
        replacements = {
            "metadata": {},
            "supported_configs": dict(kumocloud_config.supported_configs),
            "argv": list(kumocloud_config.argv),
            "_site_settings_loaded": False,
        }
        with patch.dict(vars(kumocloud_config), replacements), patch.object(
            site_config.site_settings,
            "load_settings",
            return_value=({5: {"zone_name": "Example"}}, None),
        ):
            inputs = thermostat_api.UserInputs(argv_list=["app", "kumocloud", "13"])
            self.assertEqual(inputs.get_user_inputs(inputs.zone_name, "zone"), 13)
            default_inputs = thermostat_api.UserInputs(argv_list=["app", "kumocloud"])
            self.assertEqual(
                default_inputs.get_user_inputs(default_inputs.zone_name, "zone"), 0
            )

    def test_sht31_test_zone_and_dynamic_hosts(self) -> None:
        """Test zone needs no site; configured sensors register per-zone env keys."""
        replacements = {
            "metadata": {99: {"zone_name": "unittest"}},
            "supported_configs": dict(sht31_config.supported_configs),
            "env_variables": dict(sht31_config.env_variables),
            "argv": list(sht31_config.argv),
            "_site_settings_loaded": False,
        }
        zones = {4: {"zone_name": "Local", "host_name": "sensor.example"},
                 6: {"zone_name": "Remote"}}
        with patch.dict(vars(sht31_config), replacements), patch.object(
            site_config.site_settings, "load_settings", return_value=(zones, None)
        ), patch.object(sht31_config, "is_configured_host_available") as host_check:
            site_config.ensure_module_settings(vars(sht31_config), 99)
            self.assertFalse(sht31_config._site_settings_loaded)
            host_check.return_value = False
            site_config.ensure_module_settings(vars(sht31_config), 4)
            self.assertIn("SHT31_REMOTE_IP_ADDRESS_6", sht31_config.env_variables)
            self.assertEqual(sht31_config.default_zone, 6)
            self.assertEqual(sht31_config.argv[2], "6")
            self.assertEqual(sht31_config.get_preferred_zone(), "6")
            host_check.return_value = True
            self.assertEqual(sht31_config.get_preferred_zone(), "4")

    def test_sht31_preferred_zone_accepts_ipv6_host(self) -> None:
        """IPv6-only DNS or literal addresses select the local configured zone."""
        zones = {4: {"zone_name": "IPv6", "host_name": "2001:db8::1"},
                 6: {"zone_name": "Remote"},
                 99: {"zone_name": "unittest"}}
        ipv6_result = (
            sht31_config.socket.AF_INET6, sht31_config.socket.SOCK_STREAM,
            6, "", ("2001:db8::1", 0, 0, 0),
        )
        with patch.object(sht31_config, "metadata", zones), patch.object(
            sht31_config.socket, "getaddrinfo", return_value=[ipv6_result]
        ) as resolve:
            self.assertEqual(sht31_config.get_preferred_zone(), "4")
            resolve.assert_called_once_with(
                "2001:db8::1", None, sht31_config.socket.AF_UNSPEC,
                sht31_config.socket.SOCK_STREAM,
            )
            resolve.side_effect = OSError("name resolution failed")
            self.assertEqual(sht31_config.get_preferred_zone(), "6")

    def test_sht31_test_zone_without_site_file(self) -> None:
        """Allow the standalone test sensor while rejecting real sensor selection."""
        with patch.dict(vars(sht31_config), {"_site_settings_loaded": False}), \
                patch.object(site_config.site_settings, "load_settings",
                             side_effect=ValueError("missing site.ini")):
            site_config.ensure_module_settings(vars(sht31_config), 99)
            with self.assertRaisesRegex(ValueError, "site.ini"):
                site_config.ensure_module_settings(vars(sht31_config), 4)
            with self.assertRaisesRegex(ValueError, "site.ini"):
                thermostat_api.load_hardware_library("sht31", 4)
            with self.assertRaisesRegex(ValueError, "site.ini"):
                thermostat_api.UserInputs(argv_list=["app", "sht31"])

    def test_sht31_ini_address_precedes_environment(self) -> None:
        """A configured sensor uses its INI address without reading the env key."""
        sht31 = importlib.import_module("src.sht31")
        replacements = {
            "metadata": {99: {"zone_name": "unittest"}},
            "supported_configs": dict(sht31_config.supported_configs),
            "env_variables": dict(sht31_config.env_variables),
            "argv": list(sht31_config.argv),
            "_site_settings_loaded": False,
        }
        content = (
            "[sht31]\n[sht31.zone.7]\nzone_name=Example\n"
            "ip_address=192.0.2.7\n"
        )
        with patch.dict(vars(sht31_config), replacements), patch(
            "pathlib.Path.open", mock_open(read_data=content)
        ), patch.object(sht31.env, "get_env_variable") as env_lookup:
            sensor = sht31.ThermostatClass(7, verbose=False)
            self.assertEqual(sensor.ip_address, "192.0.2.7")
            self.assertIn("192.0.2.7:5000", sensor.url)
            env_lookup.assert_not_called()

    def test_sht31_address_fallback_and_test_zone(self) -> None:
        """A missing INI address uses env; zone 99 retains test resolution."""
        sht31 = importlib.import_module("src.sht31")
        metadata = {7: {"zone_name": "Example"},
                    99: {"zone_name": "unittest", "ip_address": "192.0.2.99"}}
        sensor = object.__new__(sht31.ThermostatClass)
        with patch.object(sht31_config, "metadata", metadata), patch.object(
            sht31.env, "_read_supervisor_env_file", return_value={}
        ), patch.dict(os.environ, {"SHT31_REMOTE_IP_ADDRESS_7": "192.0.2.8"}), \
                patch.object(sht31.env, "get_local_ip", return_value="127.0.0.1"):
            self.assertEqual(sensor.get_target_zone_id(7), "192.0.2.8")
            self.assertEqual(sensor.get_target_zone_id(99), "127.0.0.1")

    def test_sht31_ini_ipv6_address_formats_url(self) -> None:
        """IPv6 addresses loaded from INI are bracketed in the sensor URL."""
        sht31 = importlib.import_module("src.sht31")
        replacements = {
            "metadata": {99: {"zone_name": "unittest"}},
            "supported_configs": dict(sht31_config.supported_configs),
            "env_variables": dict(sht31_config.env_variables),
            "argv": list(sht31_config.argv),
            "_site_settings_loaded": False,
        }
        content = "[sht31]\n[sht31.zone.7]\nzone_name=Example\nip_address=::1\n"
        with patch.dict(vars(sht31_config), replacements), patch(
            "pathlib.Path.open", mock_open(read_data=content)
        ), patch.object(sht31.util, "unit_test_mode", False):
            sensor = sht31.ThermostatClass(7, verbose=False)
            self.assertEqual(sensor.ip_address, "::1")
            self.assertIn("://[::1]:5000/data?", sensor.url)

    def test_sht31_url_host_formats_and_test_zone(self) -> None:
        """Preserve IPv4 and DNS names, including the test zone URL path."""
        sht31 = importlib.import_module("src.sht31")
        cases = (
            (7, "192.0.2.7", "192.0.2.7:5000/data?"),
            (7, "sensor.example", "sensor.example:5000/data?"),
            (7, "fe80::1%eth0", "[fe80::1%25eth0]:5000/data?"),
            (99, "::1", "[::1]:5000/unit?"),
        )
        with patch.object(sht31.api, "validate_configured_zone"), patch.object(
            sht31.ThermostatClass, "spawn_flask_server"
        ), patch.object(sht31.util, "unit_test_mode", False):
            for zone, address, expected in cases:
                with self.subTest(address=address), patch.object(
                    sht31.ThermostatClass, "get_target_zone_id", return_value=address
                ):
                    sensor = sht31.ThermostatClass(zone, verbose=False)
                    self.assertIn(expected, sensor.url)
                    self.assertEqual(urlsplit(sensor.url).port, 5000)
                    self.assertEqual(sensor.ip_address, address)

    def test_sht31_test_zone_constructs_without_site(self) -> None:
        """Zone 99 retains the local test server path without site settings."""
        sht31 = importlib.import_module("src.sht31")
        with patch.dict(vars(sht31_config), {"_site_settings_loaded": False}), \
                patch.object(site_config.site_settings, "load_settings",
                             side_effect=ValueError("missing site.ini")), \
                patch.object(sht31.env, "get_local_ip", return_value="127.0.0.1"), \
                patch.object(sht31.ThermostatClass, "spawn_flask_server") as spawn:
            sensor = sht31.ThermostatClass(99, verbose=False)
            self.assertEqual(sensor.ip_address, "127.0.0.1")
            self.assertEqual(sensor.path, sht31_config.flask_folder.unit_test)
            spawn.assert_called_once_with()

    def test_constructors_validate_before_networking(self) -> None:
        """Real integrations reject unavailable settings before initialization."""
        for alias, module_name in (
            ("blink", "blink"), ("kumolocal", "kumolocal"),
            ("mmm50", "mmm"), ("nest", "nest"),
            ("honeywell", "honeywell"), ("sht31", "sht31"),
        ):
            with self.subTest(alias=alias):
                module = importlib.import_module(f"src.{module_name}")
                config = thermostat_api.config_by_alias[alias]
                with patch.dict(vars(config), {"_site_settings_loaded": False}), \
                        patch.object(
                            site_config.site_settings, "load_settings",
                            side_effect=ValueError("missing site.ini"),
                        ):
                    with self.assertRaisesRegex(ValueError, "site.ini"):
                        module.ThermostatClass(1)
