"""Tests for standalone SHT31 settings and per-zone remote endpoints."""

import runpy
import ssl
import unittest
from pathlib import Path
from unittest.mock import MagicMock, mock_open, patch

from src import (
    sht31, sht31_config, sht31_flask_server, sht31_settings, site_settings,
)


class SHT31SettingsTest(unittest.TestCase):
    """Exercise settings without requiring a Raspberry Pi or network."""

    def read_settings(self, contents: str) -> dict:
        """Parse INI text without creating any files."""
        with patch.object(Path, "stat"), patch.object(
            Path, "open", mock_open(read_data=contents)
        ):
            return sht31_settings.load_server_settings("site.ini")

    def test_hardware_only_section(self) -> None:
        """Accept hardware settings even when there are no thermostat zones."""
        values = self.read_settings(
            "[sht31]\ni2c_bus=3\ni2c_address=0x44\nsda_pin=6\n"
            "scl_pin=7\naddr_pin=8\nalert_pin=9\nserver_port=5050\n"
            "server_protocol=HTTPS\nnoip_enabled=true\nnoip_command=/opt/noip\n"
        )
        self.assertEqual(values["i2c_bus"], 3)
        self.assertEqual(values["i2c_address"], 0x44)
        self.assertEqual(values["server_port"], 5050)
        self.assertEqual(values["server_protocol"], "https")

    def test_invalid_values_are_contextual(self) -> None:
        """Reject invalid pins, addresses, ports, protocols, and blank values."""
        cases = {
            "i2c_bus": "-1",
            "i2c_address": "0x46",
            "sda_pin": "28",
            "scl_pin": "bad",
            "addr_pin": "",
            "alert_pin": "-1",
            "server_port": "65536",
            "server_protocol": "ftp",
            "noip_enabled": "perhaps",
            "noip_command": "relative",
        }
        for key, value in cases.items():
            with self.subTest(key=key), self.assertRaises(ValueError) as raised:
                self.read_settings(f"[sht31]\n{key}={value}\n")
            self.assertIn("site.ini: [sht31]", str(raised.exception))
            self.assertIn(key, str(raised.exception))

    def test_noip_settings_are_validated_for_both_loaders(self) -> None:
        """Validate combined settings in the client and standalone server."""
        contents = (
            "[sht31]\ni2c_bus=2\nnoip_enabled=true\nnoip_command=/opt/noip\n"
            "[sht31.zone.3]\nzone_name=sensor\n"
        )
        self.assertEqual(self.read_settings(contents)["i2c_bus"], 2)
        with patch.object(Path, "open", mock_open(read_data=contents)):
            zones, _ = site_settings.load_settings("sht31", "site.ini")
        self.assertEqual(zones[3]["zone_name"], "sensor")
        for invalid in (
            contents.replace("noip_enabled=true", "noip_enabled=invalid"),
            contents.replace("noip_command=/opt/noip", "noip_command=relative"),
            contents.replace("noip_command=/opt/noip\n", ""),
            "[raspberry_pi]\nnoip_enabled=false\n" + contents,
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    self.read_settings(invalid)
                with patch.object(Path, "open", mock_open(read_data=invalid)):
                    with self.assertRaises(ValueError):
                        site_settings.load_settings("sht31", "site.ini")

    def test_unknown_and_invalid_zone_settings_fail(self) -> None:
        """Report unknown settings and invalid optional zone endpoints."""
        for contents, key in (
            ("[sht31]\ntypo=1\n", "typo"),
            ("[sht31]\n[sht31.zone.3]\nzone_name=sensor\nport=0\n", "port"),
            ("[sht31]\n[sht31.zone.3]\nzone_name=sensor\nprotocol=ftp\n",
             "protocol"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError) as raised:
                self.read_settings(contents)
            self.assertIn("site.ini:", str(raised.exception))
            self.assertIn(f"'{key}'", str(raised.exception))

    def test_missing_file_or_section_uses_defaults(self) -> None:
        """Allow existing installations with no SHT31 hardware section."""
        with patch.object(Path, "stat", side_effect=FileNotFoundError):
            self.assertEqual(sht31_settings.load_server_settings(), {})
        self.assertEqual(self.read_settings("[other]\nkey=value\n"), {})
        with self.assertRaisesRegex(ValueError, "missing required section"):
            self.read_settings("[sht31.zone.3]\nzone_name=sensor\n")

    def test_shared_parser_validates_hardware_and_zone_endpoint(self) -> None:
        """Validate hardware during client configuration and normalize protocol."""
        contents = (
            "[sht31]\ni2c_bus=2\n[sht31.zone.3]\nzone_name=sensor\n"
            "port=5051\nprotocol=HTTPS\n"
        )
        with patch.object(Path, "open", mock_open(read_data=contents)):
            zones, _ = site_settings.load_settings("sht31", "site.ini")
        self.assertEqual(zones[3]["port"], "5051")
        self.assertEqual(zones[3]["protocol"], "https")
        invalid = contents.replace("i2c_bus=2", "i2c_bus=-1")
        with patch.object(Path, "open", mock_open(read_data=invalid)):
            with self.assertRaisesRegex(ValueError, "i2c_bus"):
                site_settings.load_settings("sht31", "site.ini")

    def test_apply_settings_and_hardware_calls(self) -> None:
        """Use configured GPIO, I2C bus, and dynamic diagnostic bus."""
        settings = {"i2c_bus": 3, "i2c_address": 0x44, "addr_pin": 8,
                    "alert_pin": 9, "sda_pin": 6, "scl_pin": 7}
        gpio = MagicMock()
        bus_module = MagicMock()
        with patch.dict(vars(sht31_config)), patch.object(
            sht31_settings, "load_server_settings", return_value=settings
        ), patch.object(sht31_flask_server, "GPIO", gpio), patch.object(
            sht31_flask_server, "smbus2", bus_module, create=True
        ), patch.object(sht31_flask_server.time, "sleep"), patch.object(
            sht31_flask_server.Sensors, "read_i2c_data", return_value=[0] * 6
        ), patch.object(
            sht31_flask_server.Sensors, "get_iwconfig_wifi_strength", return_value=-50
        ):
            sht31_config.load_server_settings()
            sensor = sht31_flask_server.Sensors()
            with sht31_flask_server.app.test_request_context("/data?measurements=1"):
                sensor.get()
            bus_module.SMBus.assert_called_once_with(3)
            gpio.setup.assert_any_call(8, gpio.OUT)
            gpio.setup.assert_any_call(9, gpio.IN, pull_up_down=gpio.PUD_UP)
            gpio.output.assert_called_with(8, gpio.LOW)
            with patch.object(sensor, "shell_cmd", return_value="") as shell:
                sensor.i2c_detect()
            shell.assert_called_once_with(["sudo", "i2cdetect", "-y", "3"])

    def test_https_is_configured_lazily(self) -> None:
        """Configure a usable SSL context only for HTTPS server settings."""
        with patch.dict(vars(sht31_config)), patch.object(
            sht31_settings, "load_server_settings",
            return_value={"server_protocol": "https", "server_port": 5043},
        ), patch("src.ssl_certificate.get_ssl_context", return_value="adhoc") as ssl:
            sht31_config.load_server_settings()
            self.assertEqual(sht31_config.FLASK_PORT, 5043)
            self.assertEqual(sht31_config.FLASK_SSL_CERT, "adhoc")
            self.assertEqual(sht31_config.FLASK_KWARGS, {"ssl_context": "adhoc"})
            ssl.assert_called_once()

    def test_explicit_server_certificate_validation(self) -> None:
        """Require a paired HTTPS certificate and validate it before use."""
        for contents in (
            "[sht31]\nserver_protocol=https\nserver_cert=server.crt\n",
            "[sht31]\nserver_cert=server.crt\nserver_key=server.key\n",
        ):
            with self.subTest(contents=contents), self.assertRaises(ValueError):
                self.read_settings(contents)
        settings = self.read_settings(
            "[sht31]\nserver_protocol=https\nserver_cert=server.crt\n"
            "server_key=server.key\n"
        )
        self.assertTrue(settings["server_cert"].endswith("/server.crt"))
        with self.assertRaisesRegex(ValueError, "server_cert/server_key"):
            sht31_settings.server_ssl_certificate(settings)
        with patch("src.sht31_settings.ssl.SSLContext") as invalid_context:
            invalid_context.return_value.load_cert_chain.side_effect = ssl.SSLError(
                "bad certificate or key"
            )
            with self.assertRaisesRegex(ValueError, "server_cert/server_key"):
                sht31_settings.server_ssl_certificate(settings)
        context = MagicMock()
        with patch("src.sht31_settings.ssl.SSLContext", return_value=context):
            with patch.dict(vars(sht31_config)), patch.object(
                sht31_settings, "load_server_settings", return_value=settings
            ):
                sht31_config.load_server_settings()
                self.assertEqual(
                    sht31_config.FLASK_SSL_CERT,
                    (settings["server_cert"], settings["server_key"]),
                )
            context.load_cert_chain.assert_called_with(
                settings["server_cert"], settings["server_key"]
            )

    def test_client_ca_bundle_is_validated_and_propagated(self) -> None:
        """Pass the selected CA bundle to both requests without disabling TLS."""
        contents = (
            "[sht31]\n[sht31.zone.3]\nzone_name=sensor\n"
            "ip_address=localhost\nprotocol=https\nca_bundle=ca.pem\n"
        )
        with patch.object(Path, "open", mock_open(read_data=contents)):
            zones, _ = site_settings.load_settings("sht31", "site.ini")
        ca_path = zones[3]["ca_bundle"]
        self.assertTrue(ca_path.endswith("/ca.pem"))
        with self.assertRaisesRegex(ValueError, "ca_bundle"):
            sht31_settings.validate_ca_bundle(ca_path, 3)
        with patch("src.sht31_settings.ssl.SSLContext") as invalid_context:
            invalid_context.return_value.load_verify_locations.side_effect = (
                ssl.SSLError("bad CA bundle")
            )
            with self.assertRaisesRegex(ValueError, "ca_bundle"):
                sht31_settings.validate_ca_bundle(ca_path, 3)
        response = MagicMock()
        response.json.return_value = {"measurements": 1}
        with patch.object(sht31_config, "metadata", zones), patch.object(
            sht31.api, "validate_configured_zone"
        ), patch("src.sht31_settings.ssl.SSLContext") as context, patch(
            "src.sht31.requests.get", return_value=response
        ) as get:
            sensor = sht31.ThermostatClass(3)
            zone = sht31.ThermostatZone(sensor)
            sensor.get_metadata(retry=False)
            zone.get_metadata(retry=False)
        context.return_value.load_verify_locations.assert_called_once_with(
            cafile=ca_path
        )
        self.assertEqual(get.call_count, 2)
        for call in get.call_args_list:
            self.assertEqual(call.kwargs["verify"], ca_path)

    def test_client_ca_bundle_requires_https(self) -> None:
        """Reject a CA bundle on an unencrypted endpoint."""
        values = {"ca_bundle": "ca.pem", "protocol": "http"}
        with self.assertRaisesRegex(ValueError, "ca_bundle"):
            sht31_settings.validate_zone_tls(values, Path("site.ini"), "sht31.zone.3")

    def test_server_entrypoints_load_settings_and_propagate_errors(self) -> None:
        """Reject invalid configuration on both development and WSGI startup."""
        for module in ("src.sht31_flask_server", "src.sht31_wsgi"):
            with self.subTest(module=module), patch.object(
                sht31_config, "load_server_settings",
                side_effect=ValueError("site.ini: [sht31] invalid setting"),
            ) as load:
                with self.assertRaisesRegex(ValueError, r"site.ini: \[sht31\]"):
                    runpy.run_module(module, run_name="__main__")
                load.assert_called_once_with()

    def test_zone_endpoint_and_test_zone_isolation(self) -> None:
        """Use each zone's protocol and port, but keep zone 99 on localhost HTTP."""
        metadata = {1: {"ip_address": "2001:db8::1", "port": 5043,
                        "protocol": "https"},
                    2: {"ip_address": "192.0.2.2"},
                    99: {"port": 1234, "protocol": "https"}}
        with patch.object(sht31_config, "metadata", metadata), patch.object(
            sht31.api, "validate_configured_zone"
        ), patch.object(
            sht31.ThermostatClass, "spawn_flask_server"
        ), patch.object(
            sht31.ThermostatClass, "get_ip_address", return_value="127.0.0.1"
        ), patch.object(sht31.util, "unit_test_mode", False):
            zone1 = sht31.ThermostatClass(1)
            zone2 = sht31.ThermostatClass(2)
            test_zone = sht31.ThermostatClass(99)
        self.assertTrue(zone1.url.startswith("https://[2001:db8::1]:5043/data?"))
        self.assertTrue(zone2.url.startswith("http://192.0.2.2:5000/data?"))
        self.assertTrue(test_zone.url.startswith("http://127.0.0.1:5000/unit?"))

    def test_test_server_only_listens_on_loopback(self) -> None:
        """Do not expose the synthetic zone-99 server on the network."""
        with patch("importlib.reload", return_value=MagicMock()), patch.object(
            sht31.threading, "Thread"
        ) as thread, patch.object(sht31.time, "sleep"):
            sensor = sht31.ThermostatClass.__new__(sht31.ThermostatClass)
            sensor.spawn_flask_server()
        self.assertEqual(thread.call_args.kwargs["args"][0], "127.0.0.1")
        self.assertEqual(sensor.get_target_zone_id(99), "127.0.0.1")

    def test_gunicorn_port_and_protocol(self) -> None:
        """Map configured ports and HTTPS certificates into Gunicorn settings."""
        for values, expected_bind in (
            ({}, "0.0.0.0:5000"),
            ({"server_port": 8443, "server_protocol": "https"}, "0.0.0.0:8443"),
        ):
            with self.subTest(values=values), patch.object(
                sht31_settings, "load_server_settings", return_value=values
            ), patch("deployment_start.configure_timezone"), patch(
                "src.ssl_certificate.get_ssl_context",
                return_value=("server.crt", "server.key"),
            ) as ssl:
                config = runpy.run_path("gunicorn.sht31.conf.py")
            self.assertEqual(config["bind"], expected_bind)
            if values:
                self.assertEqual(config["certfile"], "server.crt")
                self.assertEqual(config["keyfile"], "server.key")
                self.assertFalse(ssl.call_args.kwargs["fallback_to_adhoc"])
            else:
                self.assertNotIn("certfile", config)
                ssl.assert_not_called()

    def test_gunicorn_https_rejects_missing_certificates(self) -> None:
        """Fail startup rather than silently serving HTTP if TLS fails."""
        with patch.object(
            sht31_settings, "load_server_settings",
            return_value={"server_protocol": "https"},
        ), patch("deployment_start.configure_timezone"), patch(
            "src.ssl_certificate.get_ssl_context", return_value=None
        ):
            with self.assertRaisesRegex(ValueError, "server_protocol"):
                runpy.run_path("gunicorn.sht31.conf.py")

    def test_gunicorn_uses_configured_certificate_pair(self) -> None:
        """Serve TLS with the explicitly configured certificate and key."""
        values = {"server_protocol": "https", "server_cert": "cert.pem",
                  "server_key": "key.pem"}
        with patch.object(
            sht31_settings, "load_server_settings", return_value=values
        ), patch.object(
            sht31_settings, "server_ssl_certificate",
            return_value=("cert.pem", "key.pem"),
        ) as certificate, patch("deployment_start.configure_timezone"):
            config = runpy.run_path("gunicorn.sht31.conf.py")
        certificate.assert_called_once_with(values)
        self.assertEqual((config["certfile"], config["keyfile"]),
                         ("cert.pem", "key.pem"))


if __name__ == "__main__":
    unittest.main()
