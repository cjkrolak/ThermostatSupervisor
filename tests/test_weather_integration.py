"""
Integration tests for weather functionality with thermostat reporting.
"""

# built-in imports
import inspect
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call
from unittest.mock import patch

# third-party imports

# local imports
from src import blink_config
from src import kumocloud_config
from src import site_settings
from src import thermostat_api as api
from src import thermostat_common as tc
from src import utilities as util
from src import weather
from tests import unit_test_common as utc


class TestWeatherIntegration(utc.UnitTest):
    """Test weather integration with thermostat reporting."""

    def test_example_zone_zips_reach_weather_report(self) -> None:
        """Use each zone's INI ZIP, or the integration fallback, in its row."""
        path = Path(__file__).resolve().parent.parent / "site.ini.example"
        metadata, fallback = site_settings.load_settings("blink", path)
        zone_objects = []
        for zone in metadata.values():
            zone_object = MagicMock()
            zone_object.zone_name = zone["zone_name"]
            zone_object.get_display_temp.return_value = 70.0
            zone_objects.append((object(), zone_object))

        def weather_for_zip(zip_code: str, _api_key: str) -> dict:
            """Return weather tagged with the requested ZIP."""
            return {
                "zip_code": zip_code,
                "outdoor_temp": 68.5,
                "outdoor_humidity": 45.0,
                "outdoor_conditions": "Sunny",
            }

        with (
            patch.dict(blink_config.metadata, metadata, clear=True),
            patch.dict(api.SUPPORTED_THERMOSTATS, {"blink": {"zip_code": fallback}}),
            patch.object(tc, "create_thermostat_instance", side_effect=zone_objects),
            patch.object(weather, "get_weather_api_key", return_value="test-key"),
            patch.object(
                weather, "get_outdoor_weather", side_effect=weather_for_zip
            ) as get_weather,
            patch("builtins.print") as output,
        ):
            tc.print_select_data_from_all_zones(
                "blink", list(metadata), object, object, False, False
            )

        get_weather.assert_has_calls(
            [
                call("01234", "test-key"),
                call("98765", "test-key"),
                call("00000", "test-key"),
            ]
        )
        self.assertEqual(get_weather.call_count, 3)
        printed = "\n".join(args.args[0] for args in output.call_args_list)
        for zone, zipcode in enumerate(("01234", "98765", "00000")):
            with self.subTest(zone=zone):
                self.assertRegex(
                    printed,
                    rf"{zone}\s+\| {metadata[zone]['zone_name']}\s+\| 70.0 °F\s+\| "
                    rf"outdoor\({zipcode}\): 68.5°F",
                )

    def test_weather_follows_metadata_reindexed_during_construction(self) -> None:
        """Fetch the ZIP belonging to the displayed zone after discovery."""
        zone_object = MagicMock()
        zone_object.zone_name = "Office"
        zone_object.get_display_temp.return_value = 70.0

        def construct(*args: object, **kwargs: object) -> tuple:
            """Simulate discovery moving a configured zone to index zero."""
            kumocloud_config.metadata.clear()
            kumocloud_config.metadata.update(
                {0: {"zone_name": "Office", "zip_code": "12345"}}
            )
            return object(), zone_object

        with (
            patch.dict(
                kumocloud_config.metadata,
                {5: {"zone_name": "Office", "zip_code": "12345"}},
                clear=True,
            ),
            patch.dict(api.SUPPORTED_THERMOSTATS, {"kumocloud": {"zip_code": None}}),
            patch.object(tc, "create_thermostat_instance", side_effect=construct),
            patch.object(weather, "get_weather_api_key", return_value="key"),
            patch.object(
                weather,
                "get_outdoor_weather",
                return_value={
                    "zip_code": "12345",
                    "outdoor_temp": 68.5,
                    "outdoor_humidity": 45.0,
                    "outdoor_conditions": "Sunny",
                },
            ) as get_weather,
            patch("builtins.print") as output,
        ):
            tc.print_select_data_from_all_zones(
                "kumocloud", [0], object, object, False, False
            )
        get_weather.assert_called_once_with("12345", "key")
        self.assertIn("outdoor(12345)", str(output.call_args_list))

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

    def test_zone_weather_uses_zone_zip_and_global_fallback(self) -> None:
        """Use synthetic zone overrides, falling back and deduplicating calls."""
        zone_objects = []
        for zone in (0, 1, 2, 3):
            zone_object = MagicMock()
            zone_object.zone_name = f"zone {zone}"
            zone_object.get_display_temp.return_value = 70.0
            zone_objects.append((object(), zone_object))

        def weather_for_zip(zip_code: str, _api_key: str) -> dict:
            """Return weather tagged with the requested synthetic ZIP."""
            return {
                "zip_code": zip_code,
                "outdoor_temp": 68.5,
                "outdoor_humidity": 45.0,
                "outdoor_conditions": "Sunny",
            }

        with (
            patch.dict(
                blink_config.metadata,
                {
                    0: {"zone_name": "zone 0", "zip_code": "01234"},
                    1: {"zone_name": "zone 1", "zip_code": ""},
                    2: {"zone_name": "zone 2"},
                    3: {"zone_name": "zone 3", "zip_code": "01234"},
                },
                clear=True,
            ),
            patch.dict(api.SUPPORTED_THERMOSTATS, {"blink": {"zip_code": "98765"}}),
            patch.object(
                tc, "create_thermostat_instance", side_effect=zone_objects
            ),
            patch.object(
                weather, "get_weather_api_key", return_value="test-key"
            ) as mock_get_key,
            patch.object(
                weather, "get_outdoor_weather", side_effect=weather_for_zip
            ) as mock_get_weather,
            patch("builtins.print") as mock_print,
        ):
            self.assertEqual(tc._get_zone_zip_code("blink", "0"), "01234")
            self.assertEqual(tc._get_zone_zip_code("blink", 1), "98765")
            self.assertEqual(tc._get_zone_zip_code("blink", 2), "98765")
            self.assertEqual(tc._get_zone_zip_code("blink", 99), "98765")
            tc.print_select_data_from_all_zones(
                "blink",
                [0, 1, 2, 3],
                object,
                object,
                display_wifi=False,
                display_battery=False,
            )

        mock_get_key.assert_called_once_with()
        mock_get_weather.assert_has_calls(
            [call("01234", "test-key"), call("98765", "test-key")]
        )
        self.assertEqual(mock_get_weather.call_count, 2)
        output = "\n".join(args.args[0] for args in mock_print.call_args_list)
        for zone, zipcode in enumerate(("01234", "98765", "98765", "01234")):
            with self.subTest(zone=zone):
                self.assertRegex(
                    output,
                    rf"{zone}\s+\| zone {zone} \| 70.0 °F\s+\| "
                    rf"outdoor\({zipcode}\): 68.5°F",
                )

    def test_blank_zip_config_does_not_query_weather(self) -> None:
        """Omit weather when both zone and default ZIPs are blank or absent."""
        for default in (None, "", "missing"):
            with self.subTest(default=default):
                config = {} if default == "missing" else {"zip_code": default}
                zone_object = MagicMock()
                zone_object.zone_name = "zone 0"
                zone_object.get_display_temp.return_value = 70.0
                with (
                    patch.dict(
                        blink_config.metadata,
                        {0: {"zip_code": ""}},
                        clear=True,
                    ),
                    patch.dict(api.SUPPORTED_THERMOSTATS, {"blink": config}),
                    patch.object(
                        tc,
                        "create_thermostat_instance",
                        return_value=(object(), zone_object),
                    ),
                    patch.object(weather, "get_weather_api_key") as mock_get_key,
                    patch.object(weather, "get_outdoor_weather") as mock_get_weather,
                    patch("builtins.print") as mock_print,
                ):
                    self.assertFalse(tc._get_zone_zip_code("blink", 0))
                    tc.print_select_data_from_all_zones(
                        "blink", [0], object, object, False, False
                    )

                mock_get_key.assert_not_called()
                mock_get_weather.assert_not_called()
                output = "\n".join(args.args[0] for args in mock_print.call_args_list)
                self.assertIn("zone 0", output)
                self.assertNotIn("Outdoor weather", output)
                self.assertNotIn("outdoor(", output)

    def test_zone_zip_without_default_displays_na_for_other_zones(self) -> None:
        """Display N/A for a blank zone when another zone has weather."""
        zone_objects = []
        for zone in (0, 1):
            zone_object = MagicMock()
            zone_object.zone_name = f"zone {zone}"
            zone_object.get_display_temp.return_value = 70.0
            zone_objects.append((object(), zone_object))

        with (
            patch.dict(
                blink_config.metadata,
                {0: {"zip_code": "01234"}, 1: {}},
                clear=True,
            ),
            patch.dict(api.SUPPORTED_THERMOSTATS, {"blink": {"zip_code": None}}),
            patch.object(tc, "create_thermostat_instance", side_effect=zone_objects),
            patch.object(weather, "get_weather_api_key", return_value=None),
            patch.object(
                weather,
                "get_outdoor_weather",
                return_value={
                    "zip_code": "01234",
                    "outdoor_temp": 68.5,
                    "outdoor_humidity": 45.0,
                    "outdoor_conditions": "Sunny",
                },
            ) as mock_get_weather,
            patch("builtins.print") as mock_print,
        ):
            tc.print_select_data_from_all_zones(
                "blink", [0, 1], object, object, False, False
            )

        mock_get_weather.assert_called_once_with("01234", None)
        output = "\n".join(args.args[0] for args in mock_print.call_args_list)
        self.assertRegex(
            output, r"0\s+\| zone 0 \| 70.0 °F\s+\| outdoor\(01234\): 68.5°F"
        )
        self.assertRegex(output, r"1\s+\| zone 1 \| 70.0 °F\s+\| N/A")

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


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
