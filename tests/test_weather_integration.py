"""
Integration tests for weather functionality with thermostat reporting.
"""

# built-in imports
import inspect
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

# third-party imports

# local imports
from src import blink_config, emulator_config, kumocloud_config
from src import thermostat_api as api
from src import thermostat_common as tc
from src import utilities as util
from src import weather
from tests import unit_test_common as utc


class TestWeatherIntegration(utc.UnitTest):
    """Test weather integration with thermostat reporting."""

    def test_print_select_data_from_all_zones_signature(self):
        """Test that the function signature includes outdoor weather parameter."""

        sig = inspect.signature(tc.print_select_data_from_all_zones)

        # Check that all expected parameters are present
        expected_params = [
            "thermostat_type",
            "zone_lst",
            "ThermostatClass",
            "ThermostatZone",
            "display_wifi",
            "display_battery",
            "display_outdoor_weather",
        ]

        actual_params = list(sig.parameters.keys())
        self.assertEqual(actual_params, expected_params)

        # Check that new parameter has correct default
        outdoor_weather_param = sig.parameters["display_outdoor_weather"]
        self.assertTrue(outdoor_weather_param.default)

    def test_emulator_config_has_zip_code(self):
        """Test that emulator config includes zip code."""
        zip_code = emulator_config.supported_configs.get("zip_code")
        self.assertIsNotNone(zip_code)
        self.assertIsInstance(zip_code, str)
        self.assertEqual(zip_code, "10001")

    def test_blink_zone_zip_codes(self):
        """Verify Blink zones use the requested location-specific zip codes."""
        self.assertEqual(blink_config.metadata[0]["zip_code"], "02108")
        self.assertEqual(blink_config.metadata[1]["zip_code"], "90210")

    def test_example_zip_in_weather_request(self) -> None:
        """Forward the configured example ZIP to a mocked weather service."""
        response = MagicMock()
        response.json.return_value = {
            "main": {"temp": 70, "humidity": 40},
            "weather": [{"description": "sunny"}],
        }
        with (
            patch.object(weather, "get_weather_api_key", return_value="test-key"),
            patch("src.weather.requests.get", return_value=response) as request,
        ):
            result = tc._get_outdoor_weather_data("emulator", [0], True)

        self.assertEqual(result["10001"]["outdoor_temp"], 70.0)
        self.assertEqual(request.call_args.kwargs["params"]["zip"], "10001,US")
        request.assert_called_once()

    def test_generic_zone_metadata_resolver(self) -> None:
        """Allow other integrations to resolve metadata without a special case."""
        resolver = MagicMock(return_value={"zip_code": "02108"})
        config = SimpleNamespace(
            ALIAS="example", metadata={}, get_zone_metadata=resolver
        )
        with patch.object(api, "config_modules", [config]):
            self.assertEqual(tc._get_zone_zip_code("example", 2), "02108")
        resolver.assert_called_once_with(2)

    def test_zone_weather_uses_zone_zip_and_global_fallback(self):
        """Use zone overrides while retaining defaults for other thermostat types."""
        self.assertEqual(tc._get_zone_zip_code("blink", 1), "90210")
        self.assertEqual(tc._get_zone_zip_code("blink", 0), "02108")
        self.assertEqual(tc._get_zone_zip_code("emulator", 0), "10001")

        zone_objects = []
        for zone in (0, 1):
            zone_object = MagicMock()
            zone_object.zone_name = f"zone {zone}"
            zone_object.get_display_temp.return_value = 70.0
            zone_objects.append((object(), zone_object))

        def weather_for_zip(zip_code, _api_key):
            return {
                "zip_code": zip_code,
                "outdoor_temp": 68.5,
                "outdoor_humidity": 45.0,
                "outdoor_conditions": "Sunny",
            }

        with (
            patch.object(tc, "create_thermostat_instance", side_effect=zone_objects),
            patch.object(weather, "get_weather_api_key", return_value=None),
            patch.object(
                weather, "get_outdoor_weather", side_effect=weather_for_zip
            ) as mock_get_weather,
            patch("builtins.print") as mock_print,
        ):
            tc.print_select_data_from_all_zones(
                "blink",
                [0, 1],
                object,
                object,
                display_wifi=False,
                display_battery=False,
            )

        self.assertEqual(
            [call.args[0] for call in mock_get_weather.call_args_list],
            ["02108", "90210"],
        )
        output = "\n".join(call.args[0] for call in mock_print.call_args_list)
        self.assertIn("0    | zone 0 | 70.0 °F", output)
        self.assertIn("outdoor(02108): 68.5°F", output)
        self.assertIn("1    | zone 1 | 70.0 °F", output)
        self.assertIn("outdoor(90210): 68.5°F", output)

    def test_kumocloud_zone_weather_follows_configured_zone_names(self):
        """Resolve Kumo ZIP codes by stable names after API index reordering."""
        with (
            patch.dict(
                kumocloud_config.configured_zone_names,
                {0: "Kitchen", 1: "Living Room"},
                clear=True,
            ),
            patch.dict(
                kumocloud_config.metadata,
                {
                    0: {"zone_name": "Living Room", "zip_code": "11111"},
                    1: {"zone_name": "Kitchen", "zip_code": "22222"},
                },
                clear=True,
            ),
        ):
            self.assertEqual(tc._get_zone_zip_code("kumocloud", 0), "22222")
            self.assertEqual(tc._get_zone_zip_code("kumocloud", "1"), "11111")

    def test_kumocloud_metadata_resolution_fallbacks(self) -> None:
        """Normalize names and IDs without falling back from a missing name."""
        cases = [
            ({0: " kitchen "}, {1: {"zone_name": "KITCHEN"}}, "0", 1),
            ({"0": "Kitchen"}, {1: {"zone_name": "Kitchen"}}, 0, 1),
            ({0: "Missing"}, {0: {"zone_name": "Kitchen"}}, 0, None),
            ({0: "Kitchen"}, {0: {"zone_name": None}}, 0, None),
            ({}, {0: {"zone_name": "Kitchen"}}, 0, 0),
            ({}, {"0": {"zone_name": "Kitchen"}}, 0, "0"),
            ({0: ""}, {0: {"zone_name": "Kitchen"}}, "0", 0),
            ({}, {}, 0, None),
        ]
        for names, metadata, zone, expected_key in cases:
            with (
                self.subTest(names=names, metadata=metadata, zone=zone),
                patch.dict(kumocloud_config.configured_zone_names, names, clear=True),
                patch.dict(kumocloud_config.metadata, metadata, clear=True),
            ):
                self.assertEqual(
                    kumocloud_config.get_zone_metadata(zone),
                    metadata.get(expected_key, {}),
                )

    def test_zone_weather_uses_generic_metadata_hook(self) -> None:
        """Honor any config's metadata hook, including an authoritative miss."""
        resolver = MagicMock()
        config = SimpleNamespace(
            ALIAS="emulator",
            metadata={0: {"zip_code": "99999"}},
            get_zone_metadata=resolver,
        )
        for resolved, expected in [
            ({"zip_code": "22222"}, "22222"),
            ({}, "10001"),
            ({"zip_code": None}, "10001"),
        ]:
            with (
                self.subTest(resolved=resolved),
                patch.object(api, "config_modules", [config]),
            ):
                resolver.return_value = resolved
                self.assertEqual(tc._get_zone_zip_code("emulator", 0), expected)
                resolver.assert_called_with(0)

    def test_zone_weather_without_metadata_hook(self) -> None:
        """Retain numeric/string ID matching and unknown-thermostat defaults."""
        self.assertEqual(tc._get_zone_zip_code("blink", "1"), "90210")
        self.assertEqual(tc._get_zone_zip_code("emulator", 999), "10001")
        self.assertIsNone(tc._get_zone_zip_code("unknown", 0))

    @patch("src.weather.get_outdoor_weather")
    @patch("src.weather.get_weather_api_key")
    def test_weather_data_integration(self, mock_get_api_key, mock_get_weather):
        """Test weather data integration in thermostat reporting."""
        # Mock weather data
        mock_get_api_key.return_value = None  # No API key, should use mock data
        mock_get_weather.return_value = {
            "outdoor_temp": 68.5,
            "outdoor_humidity": 45.0,
            "outdoor_conditions": "Sunny",
            "data_source": "mock",
        }

        # Test weather display formatting
        weather_data = mock_get_weather.return_value
        formatted = weather.format_weather_display(weather_data)
        expected = "outdoor(N/A): 68.5°F, 45%RH (Sunny)"
        self.assertEqual(formatted, expected)

    def test_config_integration(self):
        """Test that thermostat configurations properly include zip codes."""

        # Check that our modified configs have zip codes
        emulator_config_api = api.SUPPORTED_THERMOSTATS.get("emulator", {})
        self.assertIn("zip_code", emulator_config_api)
        self.assertEqual(emulator_config_api["zip_code"], "10001")

        honeywell_config_api = api.SUPPORTED_THERMOSTATS.get("honeywell", {})
        self.assertIn("zip_code", honeywell_config_api)
        self.assertEqual(honeywell_config_api["zip_code"], "10001")


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
