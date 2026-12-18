"""
Unit tests for blink camera "signals" data support.

Blink reports lfr, wifi, temp and battery values in a per-device "signals"
dict.  These tests cover reading that data from the cached blinkpy data and
reporting it in the select data table, without connecting to the blink server.
"""

# built-in imports
import unittest
from typing import Optional
from unittest.mock import MagicMock, patch

# third-party imports

# local imports
from src import blink
from src import blink_config
from src import thermostat_common as tc
from src import utilities as util
from tests import unit_test_common as utc

FULL_SIGNALS = {"lfr": 5, "wifi": 4, "temp": 41, "battery": 3}
FULL_SIGNALS_DISPLAY = (
    f"LFR 5/5, Wi-Fi 4/5, temp 41 {tc.DEGREE_SIGN}F, battery 3/3 (ok)"
)


def _zone_name(zone: int) -> str:
    """
    Return the blink zone name for a zone.

    The zone metadata comes from site.ini.example, which utc.UnitTest.setUp()
    loads, so this is only called inside test methods.
    """
    return blink_config.metadata[zone]["zone_name"]


def _make_camera(attributes: dict) -> MagicMock:
    """Return a mock blinkpy camera with the given attributes dict."""
    camera = MagicMock()
    camera.attributes = attributes
    return camera


class BlinkThermostatSignalsTest(utc.UnitTest):
    """Test blink.ThermostatClass.get_signals()."""

    def _make_thermostat(
        self, homescreen: Optional[dict] = None, cameras: Optional[dict] = None
    ) -> blink.ThermostatClass:
        """
        Create a ThermostatClass without authenticating to the blink server.

        inputs:
            homescreen(dict, None): cached blinkpy homescreen data.
            cameras(dict, None): camera name to mock camera mapping.
        returns:
            (blink.ThermostatClass): thermostat for zone 0.
        """
        thermostat = object.__new__(blink.ThermostatClass)
        thermostat.zone_number = 0
        thermostat.verbose = False
        thermostat.blink = MagicMock()
        thermostat.blink.homescreen = homescreen
        thermostat.blink.cameras = cameras if cameras is not None else {}
        return thermostat

    def test_signals_from_homescreen(self) -> None:
        """Verify all four signal values are read from the homescreen dict."""
        homescreen = {
            "cameras": [
                {"name": _zone_name(1), "signals": {"lfr": 1, "wifi": 1}},
                {
                    "name": _zone_name(0),
                    "signals": {"lfr": 5, "wifi": 4, "temp": 41, "battery": 3},
                },
            ]
        }
        thermostat = self._make_thermostat(homescreen=homescreen)

        self.assertEqual(
            thermostat.get_signals(),
            {"lfr": 5, "wifi": 4, "temp": 41, "battery": 3},
        )

    def test_signals_for_mini_and_doorbell_devices(self) -> None:
        """Verify devices in the owls and doorbells lists are found."""
        for device_key in ("owls", "doorbells"):
            with self.subTest(device_key=device_key):
                homescreen = {
                    "cameras": [],
                    device_key: [
                        {
                            "name": _zone_name(0),
                            "signals": {
                                "lfr": 2,
                                "wifi": 3,
                                "temp": 70,
                                "battery": 2,
                            },
                        }
                    ],
                }
                thermostat = self._make_thermostat(homescreen=homescreen)
                self.assertEqual(
                    thermostat.get_signals(),
                    {"lfr": 2, "wifi": 3, "temp": 70, "battery": 2},
                )

    def test_signals_fall_back_to_camera_attributes(self) -> None:
        """
        Verify camera attributes are used when the homescreen lacks the device.

        blinkpy does not map the wifi signal onto the camera attributes, so
        wifi is None in this case.
        """
        camera = _make_camera(
            {
                blink_config.API_SYNC_SIGNAL_STRENGTH: 4,
                blink_config.API_TEMPF_RAW: 38,
                blink_config.API_BATTERY_LEVEL: 1,
                blink_config.API_WIFI_STRENGTH: -50,
            }
        )
        thermostat = self._make_thermostat(
            homescreen={"cameras": []}, cameras={_zone_name(0): camera}
        )

        self.assertEqual(
            thermostat.get_signals(),
            {"lfr": 4, "wifi": None, "temp": 38, "battery": 1},
        )

    def test_partial_homescreen_signals_are_completed(self) -> None:
        """Verify values missing from the homescreen dict use attributes."""
        homescreen = {"cameras": [{"name": _zone_name(0), "signals": {"wifi": 5}}]}
        camera = _make_camera(
            {
                blink_config.API_SYNC_SIGNAL_STRENGTH: 3,
                blink_config.API_TEMPF_RAW: 55,
                blink_config.API_BATTERY_LEVEL: 3,
            }
        )
        thermostat = self._make_thermostat(
            homescreen=homescreen, cameras={_zone_name(0): camera}
        )

        self.assertEqual(
            thermostat.get_signals(),
            {"lfr": 3, "wifi": 5, "temp": 55, "battery": 3},
        )

    def test_no_signal_data_available(self) -> None:
        """Verify missing or malformed data returns None for every value."""
        expected = dict.fromkeys(blink_config.SIGNAL_KEYS)
        test_cases = [
            None,  # homescreen never populated
            {},  # empty homescreen
            {"cameras": None},  # missing device list
            {"cameras": [{"name": _zone_name(0)}]},  # no signals key
            {"cameras": [{"name": _zone_name(0), "signals": None}]},
            {"cameras": ["unexpected"]},  # malformed device entry
        ]
        for homescreen in test_cases:
            with self.subTest(homescreen=homescreen):
                thermostat = self._make_thermostat(homescreen=homescreen)
                self.assertEqual(thermostat.get_signals(), expected)

    def test_signals_for_requested_zone(self) -> None:
        """Verify the zone argument selects the device by its zone name."""
        homescreen = {
            "cameras": [
                {"name": _zone_name(0), "signals": {"lfr": 5}},
                {"name": _zone_name(1), "signals": {"lfr": 2}},
            ]
        }
        thermostat = self._make_thermostat(homescreen=homescreen)

        self.assertEqual(thermostat.get_signals(zone=1)["lfr"], 2)
        self.assertEqual(thermostat.get_signals(zone="1")["lfr"], 2)
        self.assertEqual(thermostat.get_signals()["lfr"], 5)


class BlinkZoneSignalsTest(utc.UnitTest):
    """Test blink.ThermostatZone.get_signals() and get_signals_display()."""

    def _make_zone(self) -> tuple[blink.ThermostatZone, MagicMock]:
        """
        Create a blink zone for zone 1 with a mocked thermostat.

        inputs:
            None
        returns:
            (tuple): blink zone and its mocked thermostat.
        """
        mock_thermostat = MagicMock()
        mock_thermostat.zone_number = 1
        mock_thermostat.device_id = 1
        mock_thermostat.get_metadata.return_value = {}
        mock_thermostat.get_signals.return_value = dict(FULL_SIGNALS)
        zone = blink.ThermostatZone(mock_thermostat, verbose=False)
        return zone, mock_thermostat

    def test_zone_get_signals_delegates_to_thermostat(self) -> None:
        """Verify the zone returns the signal data for its own zone number."""
        zone, mock_thermostat = self._make_zone()

        self.assertEqual(zone.get_signals(), FULL_SIGNALS)
        mock_thermostat.get_signals.assert_called_once_with(zone=1)

    def test_zone_get_signals_display(self) -> None:
        """Verify the zone formats its own signal data for display."""
        zone, mock_thermostat = self._make_zone()

        self.assertEqual(zone.get_signals_display(), FULL_SIGNALS_DISPLAY)
        mock_thermostat.get_signals.assert_called_once_with(zone=1)

    def test_common_zone_has_no_signals(self) -> None:
        """Verify thermostat types without signal data display N/A."""
        self.assertEqual(
            tc.ThermostatCommonZone.get_signals_display(MagicMock()), "N/A"
        )


class SignalsDisplayTest(utc.UnitTest):
    """Test blink.format_signals_display()."""

    def test_full_signals_display(self) -> None:
        """Verify all signal values are displayed with their scales."""
        self.assertEqual(
            blink.format_signals_display(FULL_SIGNALS),
            FULL_SIGNALS_DISPLAY,
        )

    def test_battery_level_labels(self) -> None:
        """Verify each battery health level is labeled per the blink API."""
        test_cases = [
            (3, "3/3 (ok)"),
            (2, "2/3 (replace)"),
            (1, "1/3 (low)"),
            (0, "0/3 (dead)"),
            (7, "7/3 (unknown)"),  # out of range value
        ]
        for level, expected in test_cases:
            with self.subTest(level=level):
                display = blink.format_signals_display({"battery": level})
                self.assertTrue(
                    display.endswith(f"battery {expected}"),
                    f"battery level {level} displayed as '{display}'",
                )

    def test_partial_signals_display(self) -> None:
        """Verify missing values are shown as N/A without hiding the others."""
        self.assertEqual(
            blink.format_signals_display(
                {"lfr": 3, "wifi": None, "temp": 70.5, "battery": None}
            ),
            f"LFR 3/5, Wi-Fi N/A, temp 70.5 {tc.DEGREE_SIGN}F, battery N/A",
        )

    def test_no_signals_display(self) -> None:
        """Verify N/A is displayed when there is no usable signal data."""
        test_cases = [
            None,
            {},
            dict.fromkeys(blink_config.SIGNAL_KEYS),
            {"lfr": "strong", "wifi": True},  # non-numeric values are ignored
        ]
        for signals in test_cases:
            with self.subTest(signals=signals):
                self.assertEqual(blink.format_signals_display(signals), "N/A")


class SelectDataSignalsTest(utc.UnitTest):
    """Test the signals column of print_select_data_from_all_zones()."""

    def _print_table(self, zone_obj: MagicMock, **kwargs: bool) -> list:
        """
        Print the select data table for one mocked zone.

        inputs:
            zone_obj(MagicMock): zone returned for every zone in the table.
            kwargs: display flags for print_select_data_from_all_zones().
        returns:
            (list): printed lines.
        """
        zip_code = blink_config.metadata[0]["zip_code"]
        weather_data = {zip_code: {"temperature": 30}}
        with patch.object(
            tc, "create_thermostat_instance", return_value=(object(), zone_obj)
        ), patch.object(
            tc, "_get_outdoor_weather_data", return_value=weather_data
        ), patch.object(
            tc.weather, "format_weather_display", return_value="30 F"
        ), patch(
            "builtins.print"
        ) as mock_print:
            tc.print_select_data_from_all_zones(
                blink_config.ALIAS,
                [0],
                object,
                object,
                **kwargs,
            )
        return [call.args[0] for call in mock_print.call_args_list if call.args]

    def _make_zone(self) -> MagicMock:
        """Return a mocked zone with wifi, battery and signal data."""
        zone_obj = MagicMock()
        zone_obj.zone_name = _zone_name(0)
        zone_obj.get_display_temp.return_value = 40.0
        zone_obj.get_wifi_strength.return_value = -50.0
        zone_obj.get_wifi_status.return_value = True
        zone_obj.get_battery_voltage.return_value = 1.5
        zone_obj.get_battery_status.return_value = True
        zone_obj.get_signals_display.return_value = FULL_SIGNALS_DISPLAY
        return zone_obj

    def test_signals_column_between_battery_and_weather(self) -> None:
        """Verify the Signals column is shown after Battery, before weather."""
        zone_obj = self._make_zone()

        lines = self._print_table(
            zone_obj, display_wifi=True, display_battery=True, display_signals=True
        )

        header = [field.strip() for field in lines[1].split(" | ")]
        self.assertEqual(
            header,
            [
                "Zone",
                "Name",
                "Temperature",
                "Wi-Fi",
                "Battery",
                "Signals",
                "Outdoor weather",
            ],
        )
        row = [field.strip() for field in lines[3].split(" | ")]
        self.assertEqual(
            row[5],
            FULL_SIGNALS_DISPLAY,
        )
        self.assertEqual(row[6], "30 F")

    def test_signals_column_disabled_by_default(self) -> None:
        """Verify signal data is not queried unless requested."""
        zone_obj = self._make_zone()

        lines = self._print_table(zone_obj, display_wifi=True, display_battery=True)

        self.assertNotIn("Signals", lines[1])
        zone_obj.get_signals_display.assert_not_called()


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
