"""
Unit test module for kumocloud.py zone data matching functionality.

This test module focuses on testing the zone metadata population logic
to ensure serial numbers are correctly matched to zones by name.
"""

# built-in imports
import copy
import unittest
from unittest.mock import MagicMock, Mock, patch

# third-party imports
import requests

# local imports
try:
    from src import kumocloud
    from src import kumocloud_config
    from src import thermostat_common as tc
    from src import utilities as util

    kumocloud_import_error = None
except ImportError as ex:
    from typing import Any
    kumocloud: Any = None
    kumocloud_config: Any = None
    tc: Any = None
    util: Any = None
    kumocloud_import_error = ex

from tests import unit_test_common as utc


def setUpModule() -> None:
    """Keep unit tests independent of the real site's configuration file."""
    if kumocloud_import_error is None:
        settings_patch = patch.object(
            kumocloud.api.site_config, "ensure_module_settings"
        )
        settings_patch.start()
        unittest.addModuleCleanup(settings_patch.stop)


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class ZoneMetadataPopulationUnitTest(utc.UnitTest):
    """
    Unit tests for zone metadata population functionality.

    These tests verify that serial numbers are correctly matched to zone
    indices based on zone names, not just sequential API order.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()

        # Save original metadata to restore after tests
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)

        # Mock zone data that might come from API in different order
        # Simulating the scenario where API returns zones in this order:
        # 0: Kitchen, 1: Basement, 2: Living Room
        self.mock_zones_api_response = [
            {
                "name": "Kitchen",
                "adapter": {"deviceSerial": "SERIAL_KITCHEN_001"},
            },
            {
                "name": "Basement",
                "adapter": {"deviceSerial": "SERIAL_BASEMENT_002"},
            },
            {
                "name": "Living Room",
                "adapter": {"deviceSerial": "SERIAL_MAIN_003"},
            },
        ]

        # Serial numbers in API order
        self.serial_num_lst = [
            "SERIAL_KITCHEN_001",
            "SERIAL_BASEMENT_002",
            "SERIAL_MAIN_003",
        ]

        # Expected metadata after dynamic zone assignment
        # Note: After _update_zone_assignments, indices might be:
        # LIVING_ROOM=2, KITCHEN=0, BASEMENT=1 (based on zone names)
        self.expected_metadata_structure = {
            0: {"zone_name": "Kitchen", "serial_number": None},
            1: {"zone_name": "Basement", "serial_number": None},
            2: {"zone_name": "Living Room", "serial_number": None},
        }

    def tearDown(self):
        """Cleanup after unit tests."""
        # Restore original metadata
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    def test_populate_metadata_matches_by_zone_name(self):
        """
        Test that _populate_metadata correctly matches serial numbers
        to zones by zone name, not by API order.
        """
        # Setup metadata dict to simulate post-_update_zone_assignments state
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(
            copy.deepcopy(self.expected_metadata_structure)
        )

        # Create a mock thermostat instance
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Mock the _get_sites and _get_zones methods
            mock_sites = [{"id": "test_site_123"}]
            setattr(thermostat, "_get_sites", MagicMock(return_value=mock_sites))
            setattr(thermostat, "_get_zones", MagicMock(
                return_value=self.mock_zones_api_response
            ))

            # Call _populate_metadata with serial numbers
            getattr(thermostat, "_populate_metadata")(
                self.serial_num_lst
            )  # type: ignore

            # Verify that serial numbers are correctly matched by zone name
            # Kitchen (index 0) should get SERIAL_KITCHEN_001
            self.assertEqual(
                kumocloud_config.metadata[0]["serial_number"],
                "SERIAL_KITCHEN_001",
                "Kitchen zone should have Kitchen serial number",
            )

            # Basement (index 1) should get SERIAL_BASEMENT_002
            self.assertEqual(
                kumocloud_config.metadata[1]["serial_number"],
                "SERIAL_BASEMENT_002",
                "Basement zone should have Basement serial number",
            )

            # Living Room (index 2) should get SERIAL_MAIN_003
            self.assertEqual(
                kumocloud_config.metadata[2]["serial_number"],
                "SERIAL_MAIN_003",
                "Living Room zone should have Living Room serial number",
            )

    def test_populate_metadata_fallback_on_api_error(self):
        """
        Test that _populate_metadata falls back to sequential assignment
        when API calls fail.
        """
        # Setup metadata dict
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(
            copy.deepcopy(self.expected_metadata_structure)
        )

        # Create a mock thermostat instance
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Mock _get_sites to raise an exception
            setattr(thermostat, "_get_sites", MagicMock(
                side_effect=Exception("API Error")
            ))

            # Call _populate_metadata - should fallback to sequential
            getattr(thermostat, "_populate_metadata")(
                self.serial_num_lst
            )  # type: ignore

            # Verify fallback behavior: sequential assignment
            self.assertEqual(
                kumocloud_config.metadata[0]["serial_number"],
                "SERIAL_KITCHEN_001",
            )
            self.assertEqual(
                kumocloud_config.metadata[1]["serial_number"],
                "SERIAL_BASEMENT_002",
            )
            self.assertEqual(
                kumocloud_config.metadata[2]["serial_number"],
                "SERIAL_MAIN_003",
            )

    def test_populate_metadata_handles_missing_zone_names(self):
        """
        Test that _populate_metadata handles zones with missing or
        empty names gracefully.
        """
        # Setup metadata dict
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(
            copy.deepcopy(self.expected_metadata_structure)
        )

        # Mock zones with some missing names
        mock_zones_with_missing_names = [
            {
                "name": "",  # Empty name
                "adapter": {"deviceSerial": "SERIAL_KITCHEN_001"},
            },
            {
                "name": "Basement",
                "adapter": {"deviceSerial": "SERIAL_BASEMENT_002"},
            },
            {
                # Missing name field entirely
                "adapter": {"deviceSerial": "SERIAL_MAIN_003"},
            },
        ]

        # Create a mock thermostat instance
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Mock the _get_sites and _get_zones methods
            mock_sites = [{"id": "test_site_123"}]
            setattr(thermostat, "_get_sites", MagicMock(return_value=mock_sites))
            setattr(thermostat, "_get_zones", MagicMock(
                return_value=mock_zones_with_missing_names
            ))

            # Call _populate_metadata
            getattr(thermostat, "_populate_metadata")(
                self.serial_num_lst
            )  # type: ignore

            # Verify that Basement zone still got the correct serial
            self.assertEqual(
                kumocloud_config.metadata[1]["serial_number"],
                "SERIAL_BASEMENT_002",
                "Basement zone should still match by name",
            )

            # Other zones may not match due to missing names
            # This is acceptable fallback behavior

    def test_get_specific_zone_data_uses_metadata_serial(self):
        """
        Test that _get_specific_zone_data uses the serial number from
        metadata (populated by zone name matching), not from serial_num_lst
        by index.
        """
        # Setup metadata dict to simulate post-_populate_metadata state
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(
            copy.deepcopy(self.expected_metadata_structure)
        )

        # Manually populate with correct serial numbers by zone name
        kumocloud_config.metadata[0]["serial_number"] = "SERIAL_KITCHEN_001"
        kumocloud_config.metadata[1]["serial_number"] = "SERIAL_BASEMENT_002"
        kumocloud_config.metadata[2]["serial_number"] = "SERIAL_MAIN_003"

        # Create a mock thermostat instance for zone 2 (Living Room)
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=2, verbose=False)

            # Mock get_raw_json to return zone data
            mock_raw_json = [
                {},  # token_info
                "",  # last_update
                {
                    "children": [
                        {
                            "zoneTable": {
                                "SERIAL_KITCHEN_001": {
                                    "label": "Kitchen",
                                    "reportedCondition": {"room_temp": 20.0},
                                },
                                "SERIAL_BASEMENT_002": {
                                    "label": "Basement",
                                    "reportedCondition": {"room_temp": 18.0},
                                },
                                "SERIAL_MAIN_003": {
                                    "label": "Living Room",
                                    "reportedCondition": {"room_temp": 22.0},
                                },
                            }
                        }
                    ]
                },
                "",  # device_token
            ]
            thermostat.get_raw_json = MagicMock(return_value=mock_raw_json)

            # Call _get_specific_zone_data for zone 2 (Living Room)
            # Pass serial_num_lst in API order (not zone index order)
            result = getattr(thermostat, "_get_specific_zone_data")(  # type: ignore
                2, self.serial_num_lst
            )

            # Verify it returned Living Room's data (temp 22.0), not Kitchen's
            self.assertEqual(
                result["label"],
                "Living Room",
                "Should return Living Room data for zone 2",
            )
            self.assertEqual(
                result["reportedCondition"]["room_temp"],
                22.0,
                "Should return correct temperature for Living Room",
            )

            # Verify the serial_number was set correctly
            self.assertEqual(
                thermostat.serial_number,
                "SERIAL_MAIN_003",
                "Should use serial from metadata, not serial_num_lst[2]",
            )


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class ZoneDiscoveryUnitTest(utc.UnitTest):
    """Test discovered zone mappings and configured metadata preservation."""

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)
        self.original_zones = kumocloud_config.supported_configs["zones"]
        self.original_indices = (
            kumocloud_config.LIVING_ROOM,
            kumocloud_config.KITCHEN,
            kumocloud_config.BASEMENT,
        )

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        kumocloud_config.supported_configs["zones"] = self.original_zones
        (
            kumocloud_config.LIVING_ROOM,
            kumocloud_config.KITCHEN,
            kumocloud_config.BASEMENT,
        ) = self.original_indices
        super().tearDown()

    def test_discovery_reindexes_arbitrary_configured_names(self) -> None:
        """Preserve configured fields through discovery and later reordering."""
        configured = {
            0: {
                "zone_name": "Studio",
                "zip_code": "12345",
                "host_name": "studio-host",
                "serial_number": "STUDIO",
                "custom": "keep",
            },
            1: {
                "zone_name": "Bedroom",
                "zip_code": "67890",
                "serial_number": None,
            },
        }
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(copy.deepcopy(configured))
        zones = [{"name": "Bedroom"}, {"name": "Studio"}, {"name": "Attic"}]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], zones),
        ) as discovery:
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            self.assertEqual(kumocloud_config.get_available_zones(), [0, 1, 2])
            self.assertEqual(kumocloud_config.metadata[0], configured[1])
            self.assertEqual(kumocloud_config.metadata[1], configured[0])
            self.assertEqual(
                kumocloud_config.metadata[2],
                {"zone_name": "Attic", "serial_number": None},
            )
            self.assertEqual(thermostat.zone_name, "Bedroom")
            self.assertEqual(thermostat.device_id, "Bedroom")

            discovery.return_value = ([{"id": "site"}], list(reversed(zones)))
            thermostat._update_zone_assignments()
            self.assertEqual(kumocloud_config.get_available_zones(), [0, 1, 2])
            self.assertEqual(kumocloud_config.metadata[1], configured[0])
            self.assertEqual(kumocloud_config.metadata[2], configured[1])
            self.assertEqual(thermostat.zone_name, "Bedroom")
            self.assertEqual(thermostat.device_id, "Bedroom")
            self.assertEqual(thermostat.get_zone_index_from_name(), 2)
            self.assertEqual(thermostat.zone_number, 2)

            with patch.object(
                thermostat,
                "_get_serial_to_zone_name_map",
                return_value={"BED": "Bedroom", "ATTIC": "Attic"},
            ):
                thermostat._populate_metadata(["BED", "ATTIC"])
            self.assertEqual(kumocloud_config.metadata[0]["serial_number"], "ATTIC")
            self.assertEqual(kumocloud_config.metadata[2]["serial_number"], "BED")
            self.assertEqual(kumocloud_config.metadata[2]["zip_code"], "67890")

    def test_existing_zone_remains_bound_after_another_discovery(self) -> None:
        """A different instance's discovery cannot redirect a zone's reads."""
        zones = [{"name": "Office"}, {"name": "Studio"}]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], zones),
        ) as discovery:
            thermostat = kumocloud.ThermostatClass(0, verbose=False)
            discovery.return_value = ([{"id": "site"}], list(reversed(zones)))
            other = kumocloud.ThermostatClass(0, verbose=False)
            self.assertEqual(other.zone_name, "Studio")
            with patch.object(
                thermostat, "get_all_metadata", return_value={"label": "Office"}
            ) as get_metadata:
                zone = kumocloud.ThermostatZone(thermostat, verbose=False)
            self.assertEqual(get_metadata.call_args.args[0], "Office")
            self.assertEqual(zone.zone_number, 1)
            thermostat._serials_matched_by_name = True
            kumocloud_config.metadata[0]["serial_number"] = "STUDIO"
            kumocloud_config.metadata[1]["serial_number"] = "OFFICE"
            data = {"children": [{"zoneTable": {
                "STUDIO": {"label": "Studio"}, "OFFICE": {"label": "Office"}
            }}]}
            with patch.object(
                thermostat, "get_raw_json", return_value=[None, None, data]
            ):
                self.assertEqual(
                    thermostat._get_specific_zone_data(
                        thermostat._bound_zone_name, ["STUDIO", "OFFICE"]
                    )["label"],
                    "Office",
                )
            self.assertEqual(thermostat.zone_name, "Office")

    def test_missing_bound_zone_is_rejected(self) -> None:
        """An omitted bound zone must not fall through to a different index."""
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], [{"name": "Office"}]),
        ) as discovery:
            thermostat = kumocloud.ThermostatClass(0, verbose=False)
            discovery.return_value = ([{"id": "site"}], [{"name": "Studio"}])
            with self.assertRaisesRegex(kumocloud.ZoneDiscoveryError, "Office"):
                thermostat._update_zone_assignments()

    def test_public_numeric_and_bound_metadata_after_reordering(self) -> None:
        """Numeric reads use current indices; bound reads retain instance identity."""
        zones = [{"name": "Office"}, {"name": "Studio"}]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], zones),
        ) as discovery:
            thermostat = kumocloud.ThermostatClass(0, verbose=False)
            discovery.return_value = ([{"id": "site"}], list(reversed(zones)))
            kumocloud.ThermostatClass(0, verbose=False)
            data = {"children": [{"zoneTable": {
                "STUDIO": {"label": "Studio"}, "OFFICE": {"label": "Office"}
            }}]}
            with patch.object(
                thermostat, "_get_serial_numbers_with_retry",
                return_value=["STUDIO", "OFFICE"],
            ), patch.object(
                thermostat, "_get_serial_to_zone_name_map",
                return_value={"STUDIO": "Studio", "OFFICE": "Office"},
            ), patch.object(
                thermostat, "get_raw_json", return_value=[None, None, data]
            ):
                numeric = thermostat.get_all_metadata(0)
                result = thermostat.get_bound_metadata()
                self.assertEqual(thermostat.zone_number, 1)
                other = thermostat.get_all_metadata(0)
        self.assertEqual(result["label"], "Office")
        self.assertEqual(numeric["label"], "Studio")
        self.assertEqual(other["label"], "Studio")
        self.assertEqual(thermostat.zone_name, "Office")

    def test_all_zone_report_discovers_before_using_sparse_ini_indices(self) -> None:
        """Discover actual API zones before interpreting configured INI keys."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({7: {"zone_name": "Office"}})
        kumocloud_config.supported_configs["zones"] = [7]
        zones = [{"name": "Office"}, {"name": "Studio"}]

        def create(_kind, index, factory, _zone_type, verbose=False):
            """Construct a cloud object and a lightweight display zone."""
            thermostat = factory(index, verbose=verbose)
            zone = Mock(zone_name=thermostat.zone_name)
            zone.get_display_temp.return_value = 70.0
            return thermostat, zone

        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass, "_get_sites_and_zones",
            side_effect=[
                ([{"id": "site"}], zones),
                ([{"id": "site"}], list(reversed(zones))),
                ([{"id": "site"}], zones),
            ],
        ), patch.object(
            tc, "create_thermostat_instance", side_effect=create
        ), patch.object(
            kumocloud.api, "verify_required_env_variables"
        ), patch.object(
            kumocloud.api, "load_hardware_library"
        ), patch("builtins.print") as output:
            tc.print_select_data_from_all_zones(
                "kumocloud", kumocloud_config.get_available_zones(),
                kumocloud.ThermostatClass, kumocloud.ThermostatZone,
                False, False, False,
            )
        lines = "\n".join(str(args.args[0]) for args in output.call_args_list)
        self.assertRegex(lines, r"0\s+\| Office\s+\| 70.0")
        self.assertRegex(lines, r"1\s+\| Studio\s+\| 70.0")

    def test_copied_all_zone_list_and_explicit_subset_use_snapshot(self) -> None:
        """Copied indices and numeric subsets keep their discovered identities."""
        for copy_kind in ("copy", "slice", "subset"):
            with self.subTest(copy_kind=copy_kind):
                kumocloud_config.metadata.clear()
                kumocloud_config.metadata.update({7: {"zone_name": "Office"}})
                kumocloud_config.supported_configs["zones"] = [7]
                zones = [{"name": "Office"}, {"name": "Studio"}]

                def create(_kind, index, factory, _zone_type, verbose=False):
                    """Construct the discovered device and a mock display zone."""
                    thermostat = factory(index, verbose=verbose)
                    zone = Mock(zone_name=thermostat.zone_name)
                    zone.get_display_temp.return_value = 70.0
                    return thermostat, zone

                with patch.object(
                    kumocloud.ThermostatClass, "_authenticate"
                ), patch.object(
                    kumocloud.ThermostatClass, "_get_sites_and_zones",
                    side_effect=[
                        ([{"id": "site"}], zones),
                        ([{"id": "site"}], list(reversed(zones))),
                        ([{"id": "site"}], zones),
                    ],
                ), patch.object(
                    tc, "create_thermostat_instance", side_effect=create
                ), patch("builtins.print") as output:
                    available = kumocloud_config.get_available_zones()
                    if copy_kind == "copy":
                        requested = list(available)
                    elif copy_kind == "slice":
                        requested = available[:]
                    else:
                        requested = [available[1]]
                    tc.print_select_data_from_all_zones(
                        "kumocloud", requested, kumocloud.ThermostatClass,
                        kumocloud.ThermostatZone, False, False, False,
                    )
                lines = "\n".join(str(args.args[0]) for args in output.call_args_list)
                self.assertRegex(lines, r"1\s+\| Studio\s+\| 70.0")
                if copy_kind == "subset":
                    self.assertNotRegex(lines, r"0\s+\| Office")
                else:
                    self.assertRegex(lines, r"0\s+\| Office\s+\| 70.0")

    def test_report_discovery_accepts_unnamed_first_zone(self) -> None:
        """Report discovery finds the first named zone instead of assuming zero."""
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass, "_get_sites_and_zones",
            return_value=([{"id": "site"}], [{"name": ""}, {"name": "Office"}]),
        ):
            self.assertEqual(
                kumocloud.ThermostatClass._discover_report_zones(), {1: "Office"}
            )

    def test_available_zones_reuses_discovery_snapshot(self) -> None:
        """Repeated zone-list reads do not independently rediscover the API."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({7: {"zone_name": "Office"}})
        kumocloud_config.supported_configs["zones"] = [7]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass, "_get_sites_and_zones",
            return_value=([{"id": "site"}], [{"name": "Office"}]),
        ) as discovery:
            self.assertEqual(kumocloud_config.get_available_zones(), [0])
            self.assertEqual(kumocloud_config.get_available_zones(), [0])
        discovery.assert_called_once_with()

    def test_report_discovery_rejects_failed_authentication(self) -> None:
        """Do not treat unconfirmed INI keys as discovered cloud indices."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate",
            side_effect=tc.AuthenticationError("offline"),
        ):
            with self.assertRaisesRegex(kumocloud.ZoneDiscoveryError, "authenticate"):
                kumocloud.ThermostatClass._discover_report_zones()

    def test_report_uses_first_discovery_snapshot_when_order_changes(self) -> None:
        """A report displays both initial identities despite later API reordering."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Office", "zip_code": "12345"},
            1: {"zone_name": "Studio", "zip_code": "67890"},
        })
        zones = [{"name": "Office"}, {"name": "Studio"}]

        def create(_kind, index, factory, _zone_type, verbose=False):
            """Construct a real cloud object and a lightweight display zone."""
            thermostat = factory(index, verbose=verbose)
            zone = Mock()
            zone.zone_name = thermostat.zone_name
            zone.get_display_temp.return_value = 70.0
            return thermostat, zone

        def weather_for_zip(code, _key):
            """Tag weather with its synthetic ZIP."""
            return {
                "zip_code": code, "outdoor_temp": 68.5,
                "outdoor_humidity": 45.0, "outdoor_conditions": "Sunny",
            }

        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            side_effect=[
                ([{"id": "site"}], zones),
                ([{"id": "site"}], list(reversed(zones))),
            ],
        ), patch.object(
            tc, "create_thermostat_instance", side_effect=create
        ), patch.object(
            tc.weather, "get_weather_api_key", return_value="key"
        ), patch.object(
            tc.weather, "get_outdoor_weather", side_effect=weather_for_zip
        ), patch("builtins.print") as output:
            tc.print_select_data_from_all_zones(
                "kumocloud", [0, 1], kumocloud.ThermostatClass,
                kumocloud.ThermostatZone, False, False,
            )
        lines = "\n".join(str(args.args[0]) for args in output.call_args_list)
        self.assertRegex(lines, r"0\s+\| Office\s+\|.*outdoor\(12345\)")
        self.assertRegex(lines, r"1\s+\| Studio\s+\|.*outdoor\(67890\)")

    def test_report_rejects_disappeared_snapshot_zone(self) -> None:
        """A missing report identity must not be replaced by the current index."""
        zones = [{"name": "Office"}, {"name": "Studio"}]

        def create(_kind, index, factory, _zone_type, verbose=False):
            """Construct a cloud object and a lightweight display zone."""
            thermostat = factory(index, verbose=verbose)
            zone = Mock(zone_name=thermostat.zone_name)
            zone.get_display_temp.return_value = 70.0
            return thermostat, zone

        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            side_effect=[
                ([{"id": "site"}], zones),
                ([{"id": "site"}], [{"name": "Office"}, {"name": "Attic"}]),
            ],
        ), patch.object(tc, "create_thermostat_instance", side_effect=create):
            with self.assertRaisesRegex(kumocloud.ZoneDiscoveryError, "Studio"):
                tc.print_select_data_from_all_zones(
                    "kumocloud", [0, 1], kumocloud.ThermostatClass,
                    kumocloud.ThermostatZone, False, False, False,
                )

    def test_report_uses_actual_instance_factory(self) -> None:
        """The normal factory constructs separate zones bound to snapshot names."""
        zones = [{"name": "Office"}, {"name": "Studio"}]

        def metadata(thermostat, _zone, retry=False):
            """Return device data for the thermostat's bound name."""
            return {"label": thermostat._bound_zone_name}

        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            side_effect=[
                ([{"id": "site"}], zones),
                ([{"id": "site"}], list(reversed(zones))),
            ],
        ), patch.object(
            kumocloud.ThermostatClass, "get_all_metadata",
            autospec=True, side_effect=metadata,
        ), patch.object(
            kumocloud.ThermostatZone, "get_display_temp", return_value=70.0
        ), patch.object(
            kumocloud.api, "verify_required_env_variables"
        ), patch.object(
            kumocloud.api, "load_hardware_library"
        ), patch.object(
            kumocloud.api, "uip",
            Mock(zone_name="default", get_user_inputs=Mock(return_value=None)),
        ), patch("builtins.print") as output:
            tc.print_select_data_from_all_zones(
                "kumocloud", [0, 1], kumocloud.ThermostatClass,
                kumocloud.ThermostatZone, False, False, False,
            )
        lines = "\n".join(str(args.args[0]) for args in output.call_args_list)
        self.assertRegex(lines, r"0\s+\| Office\s+\| 70.0")
        self.assertRegex(lines, r"1\s+\| Studio\s+\| 70.0")

    def test_sparse_config_with_failed_auth_constructs_zone(self) -> None:
        """A missing initial index degrades without mutating configured zones."""
        configured = {5: {"zone_name": "Office", "zip_code": "12345"}}
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(copy.deepcopy(configured))
        with patch.object(
            kumocloud.ThermostatClass,
            "_authenticate",
            side_effect=tc.AuthenticationError("offline"),
        ), patch.object(
            kumocloud.ThermostatClass, "_get_serial_numbers_with_retry",
            return_value=[],
        ):
            thermostat = kumocloud.ThermostatClass(0, verbose=False)
            zone = kumocloud.ThermostatZone(thermostat, verbose=False)
        self.assertEqual(zone.zone_name, "Zone_0")
        self.assertEqual(kumocloud_config.metadata, configured)

    def test_discovery_partial_legacy_matches_and_index_gaps(self) -> None:
        """Include non-semantic names using their original API indices."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(
            {0: {"zone_name": "Office", "zip_code": "12345"}}
        )
        zones = [{"name": ""}, {"name": "Kitchen"}, {"name": "Office"}]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], zones),
        ):
            thermostat = kumocloud.ThermostatClass(zone=2, verbose=False)
        self.assertEqual(kumocloud_config.get_available_zones(), [1, 2])
        self.assertEqual(kumocloud_config.KITCHEN, 1)
        self.assertEqual(kumocloud_config.metadata[2]["zip_code"], "12345")
        self.assertEqual(thermostat.zone_name, "Office")
        self.assertEqual(thermostat.device_id, "Office")

    def test_discovery_empty_results_report_invalid_index(self) -> None:
        """Reject an index if a successful response has no named zones."""
        original = copy.deepcopy(kumocloud_config.metadata)
        zones = list(kumocloud_config.supported_configs["zones"])
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], [{"name": ""}, {}]),
        ):
            with self.assertRaisesRegex(
                kumocloud.ZoneDiscoveryError, "Available zone indices and names"
            ):
                kumocloud.ThermostatClass(zone=0, verbose=False)
        self.assertEqual(kumocloud_config.metadata, original)
        self.assertEqual(kumocloud_config.supported_configs["zones"], zones)

    def test_discovery_legacy_names_remain_in_api_order(self) -> None:
        """Update legacy constants without sorting the supported zone list."""
        zones = [
            {"name": "Kitchen"},
            {"name": "Basement"},
            {"name": "Living Room"},
            {"name": "Office"},
        ]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], zones),
        ):
            kumocloud.ThermostatClass(zone=1, verbose=False)
        self.assertEqual(kumocloud_config.get_available_zones(), [0, 1, 2, 3])
        self.assertEqual(kumocloud_config.LIVING_ROOM, 2)
        self.assertEqual(kumocloud_config.KITCHEN, 0)
        self.assertEqual(kumocloud_config.BASEMENT, 1)

    def test_discovery_retains_temporarily_missing_zone(self) -> None:
        """Restore configured ZIP and serial after an omitted zone reappears."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Studio", "zip_code": "12345", "custom": "kept"},
            1: {"zone_name": "Office", "zip_code": "67890"},
        })
        zones = [{"name": "OFFICE"}, {"name": "STUDIO"}]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], zones),
        ) as discovery:
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            kumocloud_config.metadata[1]["serial_number"] = "UNIT-1"
            discovery.return_value = ([{"id": "site"}], [{"name": "OFFICE"}])
            thermostat._update_zone_assignments()
            self.assertEqual(list(kumocloud_config.metadata), [0])
            discovery.return_value = ([{"id": "site"}], zones)
            thermostat._update_zone_assignments()
        self.assertEqual(kumocloud_config.metadata[1]["serial_number"], "UNIT-1")
        self.assertEqual(kumocloud_config.metadata[1]["custom"], "kept")
        self.assertEqual(tc._get_zone_zip_code("kumocloud", 1), "12345")

    def test_serial_and_name_lookup_are_case_insensitive(self) -> None:
        """Match serials and configured zone names independently of case."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Studio", "zip_code": "12345"},
        })
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], [{"name": "STUDIO"}]),
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
        self.assertEqual(kumocloud_config.metadata[0]["zip_code"], "12345")
        with patch.object(
            thermostat, "_get_serial_to_zone_name_map", return_value={"S": "studio"}
        ):
            thermostat._populate_metadata(["S"])
        self.assertEqual(kumocloud_config.metadata[0]["serial_number"], "S")
        thermostat.zone_name = "studio"
        self.assertEqual(thermostat.get_zone_index_from_name(), 0)

    def test_discovery_rejects_duplicate_zone_names(self) -> None:
        """Reject exact and case-insensitive duplicate API zone names."""
        original = copy.deepcopy(kumocloud_config.metadata)
        for duplicate in ("Office", "OFFICE"):
            zones = [{"name": "Office"}, {"name": duplicate}]
            with self.subTest(duplicate=duplicate), patch.object(
                kumocloud.ThermostatClass, "_authenticate"
            ), patch.object(
                kumocloud.ThermostatClass,
                "_get_sites_and_zones",
                return_value=([{"id": "site"}], zones),
            ):
                with self.assertRaisesRegex(
                    kumocloud.ZoneDiscoveryError, "Duplicate.*rename"
                ):
                    kumocloud.ThermostatClass(zone=0, verbose=False)
        self.assertEqual(kumocloud_config.metadata, original)

    def test_missing_site_rejects_unconfirmed_zone(self) -> None:
        """Do not use static indices if the authenticated API has no site."""
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=(None, None),
        ):
            with self.assertRaisesRegex(kumocloud.ZoneDiscoveryError, "no site"):
                kumocloud.ThermostatClass(zone=0, verbose=False)

    def test_cli_dynamic_index_and_invalid_discovered_index(self) -> None:
        """Keep a CLI index not in INI and reject it if discovery omits it."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({0: {"zone_name": "Office"}})
        kumocloud_config.supported_configs["zones"] = [0]
        uip = kumocloud.api.UserInputs(
            argv_list=["supervise.py", "kumocloud", "4"],
            thermostat_type="kumocloud",
            suppress_warnings=True,
        )
        selected = uip.get_user_inputs(uip.zone_name, kumocloud.api.input_flds.zone)
        self.assertEqual(selected, 4)
        zones = [{"name": f"Room {index}"} for index in range(5)]
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], zones),
        ) as discovery:
            thermostat = kumocloud.ThermostatClass(zone=selected, verbose=False)
            self.assertEqual(thermostat.zone_name, "Room 4")
            discovery.return_value = ([{"id": "site"}], zones[:2])
            with self.assertRaisesRegex(
                kumocloud.ZoneDiscoveryError, "zone index 4.*Available.*Room 1"
            ):
                kumocloud.ThermostatClass(zone=selected, verbose=False)

    def test_cli_omitted_and_flagged_zone_selection(self) -> None:
        """Default to discovery index zero and preserve an explicit flag."""
        with patch.object(kumocloud_config, "default_zone", 0):
            omitted = kumocloud.api.UserInputs(
                argv_list=["supervise.py", "kumocloud"],
                thermostat_type="kumocloud",
                suppress_warnings=True,
            )
            flagged = kumocloud.api.UserInputs(
                argv_list=["supervise.py", "-t", "kumocloud", "-z", "7"],
                thermostat_type="kumocloud",
                suppress_warnings=True,
            )
        field = kumocloud.api.input_flds.zone
        self.assertEqual(omitted.get_user_inputs(omitted.zone_name, field), 0)
        self.assertEqual(flagged.get_user_inputs(flagged.zone_name, field), 7)

    def test_constructor_validates_before_network(self) -> None:
        """Fail invalid configuration before creating a network session."""
        with patch.object(
            kumocloud.api, "validate_configured_zone", side_effect=ValueError("bad")
        ) as validate, patch.object(kumocloud.requests, "Session") as session:
            with self.assertRaisesRegex(ValueError, "bad"):
                kumocloud.ThermostatClass(zone=9, verbose=False)
        validate.assert_called_once_with("kumocloud", 9)
        session.assert_not_called()

    def test_unmatched_serial_does_not_use_api_order(self) -> None:
        """An unmatched name must not select another zone's serial by index."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Office", "serial_number": "STALE"},
            1: {"zone_name": "Studio", "serial_number": None},
        })
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
        with patch.object(
            thermostat, "_get_serial_to_zone_name_map", return_value={"S": "Studio"}
        ):
            thermostat._populate_metadata(["S"])
        with self.assertRaisesRegex(IndexError, "No KumoCloud serial.*zone index 0"):
            thermostat._get_specific_zone_data(0, ["S"])

    def test_confirmed_discovery_rejects_serial_fallback(self) -> None:
        """Do not assign serials by position when adapter lookup fails."""
        with patch.object(kumocloud.ThermostatClass, "_authenticate"), patch.object(
            kumocloud.ThermostatClass,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], [{"name": "Office"}]),
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
        with patch.object(thermostat, "_get_serial_to_zone_name_map", return_value={}):
            with self.assertRaisesRegex(
                kumocloud.ZoneDiscoveryError, "serial numbers.*zone name"
            ):
                thermostat._populate_metadata(["UNIT-1"])
        self.assertIsNone(kumocloud_config.metadata[0]["serial_number"])

    def test_successful_auth_retry_requires_discovery(self) -> None:
        """Discover the API index before using data after initial auth failure."""
        with patch.object(
            kumocloud.ThermostatClass,
            "_authenticate",
            side_effect=tc.AuthenticationError("offline"),
        ):
            thermostat = kumocloud.ThermostatClass(zone=4, verbose=False)
        thermostat._authenticated = True
        with patch.object(
            thermostat,
            "_get_sites_and_zones",
            return_value=([{"id": "site"}], [{"name": "Office"}]),
        ), patch.object(thermostat, "_populate_metadata") as populate:
            with self.assertRaisesRegex(kumocloud.ZoneDiscoveryError, "zone index 4"):
                thermostat._get_zone_raw_data(4, ["UNIT-1"])
        populate.assert_not_called()


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class AuthenticationUnitTest(utc.UnitTest):
    """Test authentication, token refresh, and authentication state management."""

    def setUp(self):
        """Set up authentication tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)

    def tearDown(self):
        """Restore metadata after authentication tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    @patch("src.kumocloud.requests.Session")
    def test_authenticate_success(self, mock_session_class):
        """Test successful authentication with JWT tokens."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock successful auth response with nested token structure
        mock_response = Mock()
        mock_response.json.return_value = {
            "token": {
                "access": "test_access_token_123",
                "refresh": "test_refresh_token_456",
            }
        }
        mock_response.raise_for_status = Mock()
        mock_session.post.return_value = mock_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Verify session.post was called with expected headers and timeout
            mock_session.post.assert_called_once()
            call_kwargs = mock_session.post.call_args.kwargs
            self.assertEqual(
                call_kwargs["headers"].get("Accept-Encoding"), "gzip, deflate"
            )
            self.assertIsInstance(call_kwargs["timeout"], tuple)
            self.assertEqual(len(call_kwargs["timeout"]), 2)

            # Verify authentication succeeded
            self.assertTrue(getattr(thermostat, "_authenticated"))  # type: ignore
            self.assertEqual(thermostat.auth_token, "test_access_token_123")
            self.assertEqual(
                thermostat.refresh_token, "test_refresh_token_456"
            )

    @patch("src.kumocloud.requests.Session")
    def test_authenticate_top_level_tokens(self, mock_session_class):
        """Test authentication with top-level token structure."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock auth response with tokens at top level
        mock_response = Mock()
        mock_response.json.return_value = {
            "access": "top_level_access_token",
            "refresh": "top_level_refresh_token",
        }
        mock_response.raise_for_status = Mock()
        mock_session.post.return_value = mock_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            self.assertTrue(getattr(thermostat, "_authenticated"))  # type: ignore
            self.assertEqual(
                thermostat.auth_token, "top_level_access_token"
            )
            self.assertEqual(
                thermostat.refresh_token, "top_level_refresh_token"
            )

    @patch("src.kumocloud.requests.Session")
    def test_authenticate_no_token(self, mock_session_class):
        """Test authentication failure when no token received."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock auth response without tokens
        mock_response = Mock()
        mock_response.json.return_value = {}
        mock_response.raise_for_status = Mock()
        mock_session.post.return_value = mock_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            # Should not raise during init, but store error
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Should not be authenticated
            self.assertFalse(getattr(thermostat, "_authenticated"))  # type: ignore
            # Should have stored error
            auth_error = getattr(thermostat, "_authentication_error")  # type: ignore
            self.assertIsNotNone(auth_error)

    @patch("src.kumocloud.requests.Session")
    def test_authenticate_request_exception(self, mock_session_class):
        """Test authentication failure with request exception."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock request exception
        mock_session.post.side_effect = requests.exceptions.ConnectionError(
            "Connection failed"
        )

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            # Should not raise during init, but store error
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Should not be authenticated
            self.assertFalse(getattr(thermostat, "_authenticated"))  # type: ignore
            # Should have stored error
            auth_error = getattr(thermostat, "_authentication_error")  # type: ignore
            self.assertIsNotNone(auth_error)

    @patch("src.kumocloud.requests.Session")
    @patch("src.kumocloud.time.time")
    def test_refresh_auth_token_success(
        self, mock_time, mock_session_class
    ):
        """Test successful token refresh."""
        mock_time.return_value = 1000.0
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock session headers as a dict
        mock_session.headers = {"Authorization": "Bearer old_token"}

        # Mock initial authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "initial_token", "refresh": "refresh_token"}
        }
        auth_response.raise_for_status = Mock()

        # Mock refresh response
        refresh_response = Mock()
        refresh_response.json.return_value = {
            "access": "new_access_token",
            "refresh": "new_refresh_token",
        }
        refresh_response.raise_for_status = Mock()

        mock_session.post.side_effect = [auth_response, refresh_response]

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Call refresh
            result = getattr(thermostat, "_refresh_auth_token")()  # type: ignore

            # Verify refresh succeeded
            self.assertTrue(result)
            self.assertEqual(thermostat.auth_token, "new_access_token")
            self.assertEqual(thermostat.refresh_token, "new_refresh_token")

    @patch("src.kumocloud.requests.Session")
    @patch("src.kumocloud.time.time")
    def test_refresh_token_expired(self, mock_time, mock_session_class):
        """Test re-authentication when refresh token expired."""
        mock_time.return_value = 3000000.0  # Far in future
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication responses
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            thermostat.refresh_token_expires_at = 1000.0

            # Should trigger full re-authentication
            result = getattr(thermostat, "_refresh_auth_token")()  # type: ignore
            self.assertTrue(result)

    @patch("src.kumocloud.requests.Session")
    @patch("src.kumocloud.time.time")
    def test_ensure_authenticated_not_authenticated(
        self, mock_time, mock_session_class
    ):
        """Test _ensure_authenticated when not authenticated."""
        mock_time.return_value = 1000.0
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock failed authentication
        mock_session.post.side_effect = requests.exceptions.ConnectionError(
            "Failed"
        )

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Should raise authentication error
            with self.assertRaises(tc.AuthenticationError):
                getattr(thermostat, "_ensure_authenticated")()  # type: ignore

    @patch("src.kumocloud.requests.Session")
    @patch("src.kumocloud.time.time")
    def test_ensure_authenticated_token_expired(
        self, mock_time, mock_session_class
    ):
        """Test _ensure_authenticated refreshes expired token."""
        current_time = 2000.0
        mock_time.return_value = current_time
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock session headers as a dict
        mock_session.headers = {"Authorization": "Bearer old_token"}

        # Mock authentication responses
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()

        refresh_response = Mock()
        refresh_response.json.return_value = {
            "access": "refreshed_token",
            "refresh": "new_refresh",
        }
        refresh_response.raise_for_status = Mock()

        mock_session.post.side_effect = [auth_response, refresh_response]

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            # Set token to expired
            thermostat.token_expires_at = 1000.0

            # Should trigger refresh
            getattr(thermostat, "_ensure_authenticated")()  # type: ignore

            # Verify refresh was called
            self.assertEqual(mock_session.post.call_count, 2)


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class ApiRequestsUnitTest(utc.UnitTest):
    """
    Unit tests for API request methods.

    Tests _make_authenticated_request, _get_sites, _get_zones, _get_device.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    @patch("src.kumocloud.requests.Session")
    def test_make_authenticated_request_success(self, mock_session_class):
        """Test successful authenticated request."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()

        # Mock API request
        api_response = Mock()
        api_response.status_code = 200
        api_response.json.return_value = {"data": "test"}
        api_response.raise_for_status = Mock()

        mock_session.post.return_value = auth_response
        mock_session.request.return_value = api_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            auth_req = getattr(thermostat, "_make_authenticated_request")
            response = auth_req("GET", "https://test.com/api")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"data": "test"})

    @patch("src.kumocloud.requests.Session")
    def test_make_authenticated_request_401_retry(
        self, mock_session_class
    ):
        """Test authenticated request retries on 401."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock session headers as a dict
        mock_session.headers = {"Authorization": "Bearer old_token"}

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()

        # Mock 401 response then success
        first_response = Mock()
        first_response.status_code = 401

        second_response = Mock()
        second_response.status_code = 200
        second_response.raise_for_status = Mock()

        # Auth, first request (401), refresh, retry (200)
        refresh_response = Mock()
        refresh_response.json.return_value = {
            "access": "new_token",
            "refresh": "new_refresh",
        }
        refresh_response.raise_for_status = Mock()

        mock_session.post.side_effect = [
            auth_response,
            refresh_response,
        ]
        mock_session.request.side_effect = [
            first_response,
            second_response,
        ]

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            auth_req = getattr(thermostat, "_make_authenticated_request")
            response = auth_req("GET", "https://test.com/api")

            # Should have retried and succeeded
            self.assertEqual(response.status_code, 200)
            self.assertEqual(mock_session.request.call_count, 2)

    @patch("src.kumocloud.requests.Session")
    def test_get_sites_success(self, mock_session_class):
        """Test _get_sites returns site list."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock sites response
        sites_response = Mock()
        sites_response.status_code = 200
        sites_response.json.return_value = [
            {"id": "site1", "name": "Home"}
        ]
        sites_response.raise_for_status = Mock()
        mock_session.request.return_value = sites_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            sites = getattr(thermostat, "_get_sites")()  # type: ignore

            self.assertEqual(len(sites), 1)
            self.assertEqual(sites[0]["id"], "site1")

    @patch("src.kumocloud.requests.Session")
    @patch("src.kumocloud.time.time")
    def test_get_sites_cached(self, mock_time, mock_session_class):
        """Test _get_sites uses cached data."""
        mock_time.return_value = 1000.0
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock sites response
        sites_response = Mock()
        sites_response.json.return_value = [{"id": "site1"}]
        sites_response.raise_for_status = Mock()
        mock_session.request.return_value = sites_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # First call - should make request
            sites1 = getattr(thermostat, "_get_sites")()  # type: ignore

            # Second call - should use cache
            mock_time.return_value = 1100.0  # Within cache duration
            sites2 = getattr(thermostat, "_get_sites")()  # type: ignore

            # Should be same data
            self.assertEqual(sites1, sites2)
            # Should have only made one API request
            self.assertEqual(mock_session.request.call_count, 1)

    @patch("src.kumocloud.requests.Session")
    def test_get_zones_success(self, mock_session_class):
        """Test _get_zones returns zone list."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock zones response
        zones_response = Mock()
        zones_response.status_code = 200
        zones_response.json.return_value = [
            {"name": "Kitchen", "adapter": {"deviceSerial": "SERIAL1"}}
        ]
        zones_response.raise_for_status = Mock()
        mock_session.request.return_value = zones_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            zones = getattr(thermostat, "_get_zones")("site123")  # type: ignore

            self.assertEqual(len(zones), 1)
            self.assertEqual(zones[0]["name"], "Kitchen")

    @patch("src.kumocloud.requests.Session")
    def test_get_device_success(self, mock_session_class):
        """Test _get_device returns device data."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock device response
        device_response = Mock()
        device_response.status_code = 200
        device_response.json.return_value = {
            "roomTemp": 22.0,
            "power": True,
        }
        device_response.raise_for_status = Mock()
        mock_session.request.return_value = device_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            device = getattr(thermostat, "_get_device")("SERIAL123")  # type: ignore

            self.assertEqual(device["roomTemp"], 22.0)
            self.assertTrue(device["power"])


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class ZoneAssignmentUnitTest(utc.UnitTest):
    """
    Unit tests for zone assignment functionality.

    Tests _update_zone_assignments and related helper methods.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)
        self.original_zones = kumocloud_config.supported_configs["zones"]
        self.original_indices = (
            kumocloud_config.LIVING_ROOM,
            kumocloud_config.KITCHEN,
            kumocloud_config.BASEMENT,
        )

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        kumocloud_config.supported_configs["zones"] = self.original_zones
        (
            kumocloud_config.LIVING_ROOM,
            kumocloud_config.KITCHEN,
            kumocloud_config.BASEMENT,
        ) = self.original_indices
        super().tearDown()

    def test_build_zone_name_mapping(self):
        """Test building zone name to index mapping."""
        zones = [
            {"name": "Kitchen"},
            {"name": "Basement"},
            {"name": "Living Room"},
        ]

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # type: ignore[attr-defined]
            mapper = getattr(thermostat, "_build_zone_name_mapping")
            mapping = mapper(zones)

            self.assertEqual(mapping["Kitchen"], 0)
            self.assertEqual(mapping["Basement"], 1)
            self.assertEqual(mapping["Living Room"], 2)

    def test_build_zone_name_mapping_empty_names(self):
        """Test mapping handles empty zone names."""
        zones = [
            {"name": ""},
            {"name": "Kitchen"},
            {},
        ]

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # type: ignore[attr-defined]
            mapper = getattr(thermostat, "_build_zone_name_mapping")
            mapping = mapper(zones)

            # Only Kitchen should be in mapping
            self.assertEqual(len(mapping), 1)
            self.assertEqual(mapping["Kitchen"], 1)

    def test_find_zone_indices_by_patterns(self):
        """Test finding zones by naming patterns."""
        zone_mapping = {
            "Living Room Suite": 0,
            "Kitchen Area": 1,
            "Basement Suite": 2,
        }

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            finder = getattr(thermostat, "_find_zone_indices_by_patterns")
            main, kitchen, basement = finder(zone_mapping)

            self.assertEqual(main, 0)
            self.assertEqual(kitchen, 1)
            self.assertEqual(basement, 2)

    def test_find_zone_indices_partial_match(self):
        """Test finding zones with only partial matches."""
        zone_mapping = {
            "First Floor": 0,
            "Office": 1,
        }

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            main, kitchen, basement = (
                # type: ignore[attr-defined]
                getattr(thermostat, "_find_zone_indices_by_patterns")(  # type: ignore
                    zone_mapping
                )
            )

            # First Floor matches "main" pattern
            self.assertEqual(main, 0)
            self.assertIsNone(kitchen)
            self.assertIsNone(basement)

    @patch("src.kumocloud.requests.Session")
    def test_update_zone_assignments_success(self, mock_session_class):
        """Test successful zone assignment update."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock API responses
        sites_response = Mock()
        sites_response.json.return_value = [{"id": "site1"}]
        sites_response.raise_for_status = Mock()

        zones_response = Mock()
        zones_response.json.return_value = [
            {"name": "Living Room"},
            {"name": "Kitchen"},
            {"name": "Basement"},
        ]
        zones_response.raise_for_status = Mock()

        mock_session.request.side_effect = [
            sites_response,
            zones_response,
        ]

        _ = kumocloud.ThermostatClass(zone=0, verbose=False)

        # Verify zone assignments were updated
        self.assertEqual(kumocloud_config.LIVING_ROOM, 0)
        self.assertEqual(kumocloud_config.KITCHEN, 1)
        self.assertEqual(kumocloud_config.BASEMENT, 2)

    @patch("src.kumocloud.requests.Session")
    def test_update_zone_assignments_api_error(self, mock_session_class):
        """Reject an unconfirmed zone when the discovery API fails."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock API error
        mock_session.request.side_effect = requests.exceptions.RequestException(
            "API Error"
        )

        with self.assertRaisesRegex(
            kumocloud.ZoneDiscoveryError, "zone discovery failed"
        ):
            kumocloud.ThermostatClass(zone=0, verbose=False)


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class GetMetadataUnitTest(utc.UnitTest):
    """
    Unit tests for metadata retrieval methods.

    Tests get_metadata, get_indoor_units, get_raw_json.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    @patch("src.kumocloud.requests.Session")
    def test_get_indoor_units_success(self, mock_session_class):
        """Test get_indoor_units returns serial numbers."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock API responses
        sites_response = Mock()
        sites_response.json.return_value = [{"id": "site1"}]
        sites_response.raise_for_status = Mock()

        zones_response = Mock()
        zones_response.json.return_value = [
            {"adapter": {"deviceSerial": "SERIAL1"}},
            {"adapter": {"deviceSerial": "SERIAL2"}},
        ]
        zones_response.raise_for_status = Mock()

        mock_session.request.side_effect = [
            sites_response,
            zones_response,
            sites_response,
            zones_response,
        ]

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            serials = thermostat.get_indoor_units()

            self.assertEqual(len(serials), 2)
            self.assertIn("SERIAL1", serials)
            self.assertIn("SERIAL2", serials)

    @patch("src.kumocloud.requests.Session")
    def test_get_indoor_units_auth_error(self, mock_session_class):
        """Test get_indoor_units handles auth errors."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock API error
        mock_session.request.side_effect = requests.exceptions.RequestException(
            "Auth Error"
        )

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            with self.assertRaises(tc.AuthenticationError):
                thermostat.get_indoor_units()

    def test_get_zone_index_from_name(self):
        """Test getting zone index from zone name."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Kitchen"},
            1: {"zone_name": "Basement"},
        })

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            thermostat.zone_name = "Basement"

            index = thermostat.get_zone_index_from_name()

            self.assertEqual(index, 1)

    def test_get_zone_index_from_name_not_found(self):
        """Test getting zone index with invalid zone name."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Kitchen"},
        })

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            thermostat.zone_name = "NonExistent"

            with self.assertRaises(ValueError) as context:
                thermostat.get_zone_index_from_name()

            self.assertIn("not found", str(context.exception))

    def test_process_raw_data_with_parameter(self):
        """Test _process_raw_data extracts specific parameter."""
        raw_json = {
            "label": "Kitchen",
            "reportedCondition": {"room_temp": 22.0},
        }

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            result = getattr(thermostat, "_process_raw_data")(  # type: ignore
                raw_json, "label", zone=0
            )

            self.assertEqual(result, "Kitchen")

    def test_process_raw_data_missing_parameter(self):
        """Test _process_raw_data with missing parameter."""
        raw_json = {"label": "Kitchen"}

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            result = getattr(thermostat, "_process_raw_data")(  # type: ignore
                raw_json, "nonexistent", zone=0
            )

            # Should return None for missing parameters
            self.assertIsNone(result)

    def test_process_raw_data_auth_failed(self):
        """Test _process_raw_data with authentication failure."""
        raw_json = {"authentication_status": "failed", "zones": []}

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            result = getattr(thermostat, "_process_raw_data")(  # type: ignore
                raw_json, "address", zone=0
            )

            # Should return mock value
            self.assertEqual(result, "127.0.0.1")


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class ThermostatZoneUnitTest(utc.UnitTest):
    """
    Unit tests for ThermostatZone class.

    Tests zone parameter retrieval and mode detection methods.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)
        kumocloud_config.metadata.setdefault(0, {"zone_name": "Test Zone"})

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    def _create_mock_thermostat(self, zone_info):
        """Helper to create mock thermostat with zone info."""
        # Ensure zone_info always has a label for get_zone_name()
        if "label" not in zone_info:
            zone_info["label"] = "Test Zone"

        mock_thermostat = Mock()
        mock_thermostat.device_id = 0
        mock_thermostat.zone_number = 0
        mock_thermostat.get_all_metadata.return_value = zone_info
        mock_thermostat.get_bound_metadata.side_effect = (
            mock_thermostat.get_all_metadata
        )
        setattr(mock_thermostat, "_cache_expires_at", 0)
        return mock_thermostat

    def test_get_parameter_simple(self):
        """Test get_parameter with simple key."""
        zone_info = {"label": "Kitchen", "address": "192.168.1.100"}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter("label")
        self.assertEqual(result, "Kitchen")

    def test_get_parameter_nested(self):
        """Test get_parameter with nested keys."""
        zone_info = {
            "reportedCondition": {"room_temp": 22.0, "humidity": 50}
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter("room_temp", "reportedCondition")
        self.assertEqual(result, 22.0)

    def test_get_parameter_deeply_nested(self):
        """Test get_parameter with deeply nested keys."""
        zone_info = {
            "status_display": {
                "reportedCondition": {"defrost": 1, "standby": 0}
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter(
            "defrost", "reportedCondition", "status_display"
        )
        self.assertEqual(result, 1)

    def test_get_parameter_with_default(self):
        """Test get_parameter returns default on error."""
        zone_info = {"label": "Kitchen"}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter(
            "nonexistent", default_val="default_value"
        )
        self.assertEqual(result, "default_value")

    def test_get_parameter_auth_failed(self):
        """Test get_parameter with authentication failure."""
        zone_info = {"authentication_status": "failed"}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter("label")
        # Should return mock zone name
        self.assertEqual(result, "Zone_0")

    def test_get_display_temp(self):
        """Test get_display_temp converts Celsius to Fahrenheit."""
        zone_info = {"reportedCondition": {"room_temp": 20.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        temp = zone.get_display_temp()
        # 20°C = 68°F
        self.assertAlmostEqual(temp, 68.0, places=1)

    def test_get_display_humidity_supported(self):
        """Test get_display_humidity when supported."""
        zone_info = {
            "reportedCondition": {"humidity": 50},
            "inputs": {"acoilSettings": {"humidistat": 1}},
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        humidity = zone.get_display_humidity()
        # Should return converted value
        self.assertIsNotNone(humidity)

    def test_get_display_humidity_not_supported(self):
        """Test get_display_humidity when not supported."""
        zone_info = {
            "inputs": {"acoilSettings": {"humidistat": 0}},
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        humidity = zone.get_display_humidity()
        self.assertIsNone(humidity)

    def test_is_heat_mode(self):
        """Test is_heat_mode detection."""
        zone_info = {
            "reportedCondition": {"operation_mode": 1, "power": 1}
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_heat_mode()
        self.assertEqual(result, 1)

    def test_is_cool_mode(self):
        """Test is_cool_mode detection."""
        zone_info = {
            "reportedCondition": {"operation_mode": 3, "power": 1}
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_cool_mode()
        self.assertEqual(result, 1)

    def test_is_fan_mode(self):
        """Test is_fan_mode detection."""
        zone_info = {
            "reportedCondition": {"operation_mode": 7, "power": 1}
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_fan_mode()
        self.assertEqual(result, 1)

    def test_is_off_mode(self):
        """Test is_off_mode detection."""
        zone_info = {
            "reportedCondition": {"operation_mode": 16, "power": 0}
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_off_mode()
        self.assertEqual(result, 1)

    def test_is_power_on(self):
        """Test is_power_on returns correct value."""
        zone_info = {"reportedCondition": {"power": 1}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_power_on()
        self.assertEqual(result, 1)

    def test_is_fan_on_numeric_speed(self):
        """Test is_fan_on with numeric fan speed."""
        zone_info = {
            "reportedCondition": {
                "power": 1,
                "fan_speed": 3,
                "more": {"fan_speed_text": "on"},
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_fan_on()
        self.assertEqual(result, 1)

    def test_is_fan_on_string_auto(self):
        """Test is_fan_on with auto fan speed."""
        zone_info = {
            "reportedCondition": {
                "power": 1,
                "fan_speed": "auto",
                "more": {"fan_speed_text": "on"},
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_fan_on()
        self.assertEqual(result, 1)

    def test_is_fan_on_off(self):
        """Test is_fan_on when fan is off."""
        zone_info = {
            "reportedCondition": {
                "power": 1,
                "fan_speed": 0,
                "more": {"fan_speed_text": "off"},
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_fan_on()
        self.assertEqual(result, 0)

    def test_is_heating(self):
        """Test is_heating logic."""
        zone_info = {
            "reportedCondition": {
                "operation_mode": 1,
                "power": 1,
                "room_temp": 18.0,
                "sp_heat": 20.0,
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Temp below setpoint, should be heating
        result = zone.is_heating()
        self.assertEqual(result, 1)

    def test_is_cooling(self):
        """Test is_cooling logic."""
        zone_info = {
            "reportedCondition": {
                "operation_mode": 3,
                "power": 1,
                "room_temp": 26.0,
                "sp_cool": 24.0,
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Temp above setpoint, should be cooling
        result = zone.is_cooling()
        self.assertEqual(result, 1)

    def test_get_heat_setpoint_raw(self):
        """Test get_heat_setpoint_raw conversion."""
        zone_info = {"reportedCondition": {"sp_heat": 20.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        setpoint = zone.get_heat_setpoint_raw()
        # 20°C = 68°F
        self.assertAlmostEqual(setpoint, 68.0, places=1)

    def test_get_cool_setpoint_raw(self):
        """Test get_cool_setpoint_raw conversion."""
        zone_info = {"reportedCondition": {"sp_cool": 24.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        setpoint = zone.get_cool_setpoint_raw()
        # 24°C = 75.2°F
        self.assertAlmostEqual(setpoint, 75.2, places=1)

    def test_get_system_switch_position_off(self):
        """Test get_system_switch_position when power off."""
        zone_info = {"reportedCondition": {"power": 0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        position = zone.get_system_switch_position()
        # Should return off mode value
        self.assertEqual(position, 16)

    def test_get_system_switch_position_on(self):
        """Test get_system_switch_position when power on."""
        zone_info = {
            "reportedCondition": {"power": 1, "operation_mode": 3}
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        position = zone.get_system_switch_position()
        self.assertEqual(position, 3)

    def test_get_wifi_strength(self):
        """Test get_wifi_strength returns rssi value."""
        zone_info = {"rssi": {"rssi": -50.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        strength = zone.get_wifi_strength()
        self.assertEqual(strength, -50.0)

    def test_get_wifi_status_good(self):
        """Test get_wifi_status with good signal."""
        zone_info = {"rssi": {"rssi": -50.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        status = zone.get_wifi_status()
        self.assertTrue(status)

    def test_get_battery_voltage(self):
        """Test get_battery_voltage returns line power value."""
        zone_info = {"rssi": {"rssi": -50.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        voltage = zone.get_battery_voltage()
        self.assertEqual(voltage, 120.0)

    def test_is_drying(self):
        """Test is_drying logic."""
        zone_info = {
            "reportedCondition": {
                "operation_mode": 2,
                "power": 1,
                "room_temp": 26.0,
                "sp_cool": 24.0,
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_drying()
        self.assertEqual(result, 1)

    def test_is_auto(self):
        """Test is_auto logic."""
        zone_info = {
            "reportedCondition": {
                "operation_mode": 5,
                "power": 1,
                "room_temp": 20.0,
                "sp_heat": 22.0,
                "sp_cool": 18.0,
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_auto()
        self.assertEqual(result, 1)

    def test_is_eco(self):
        """Test is_eco logic."""
        zone_info = {
            "reportedCondition": {
                "power": 1,
                "room_temp": 26.0,
                "sp_cool": 24.0,
                "sp_heat": 18.0,
            },
            "reportedInitialSettings": {"energy_save": 1},
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_eco()
        self.assertEqual(result, 1)

    def test_is_fanning(self):
        """Test is_fanning logic."""
        zone_info = {
            "reportedCondition": {
                "power": 1,
                "fan_speed": 3,
                "more": {"fan_speed_text": "on"},
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_fanning()
        self.assertEqual(result, 1)

    def test_is_defrosting(self):
        """Test is_defrosting returns correct value."""
        zone_info = {
            "reportedCondition": {
                "status_display": {"defrost": 1}
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_defrosting()
        self.assertEqual(result, 1)

    def test_is_standby(self):
        """Test is_standby returns correct value."""
        zone_info = {
            "reportedCondition": {
                "status_display": {"standby": 1}
            }
        }

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.is_standby()
        self.assertEqual(result, 1)

    def test_get_heat_setpoint(self):
        """Test get_heat_setpoint with units."""
        zone_info = {"reportedCondition": {"sp_heat": 20.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        setpoint = zone.get_heat_setpoint()
        # Should include units
        self.assertIsInstance(setpoint, str)

    def test_get_cool_setpoint(self):
        """Test get_cool_setpoint with units."""
        zone_info = {"reportedCondition": {"sp_cool": 24.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        setpoint = zone.get_cool_setpoint()
        # Should include units
        self.assertIsInstance(setpoint, str)

    def test_get_schedule_heat_sp(self):
        """Test get_schedule_heat_sp returns max setpoint."""
        zone_info = {}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        sp = zone.get_schedule_heat_sp()
        self.assertEqual(sp, kumocloud_config.MAX_HEAT_SETPOINT)

    def test_get_schedule_cool_sp(self):
        """Test get_schedule_cool_sp returns min setpoint."""
        zone_info = {}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        sp = zone.get_schedule_cool_sp()
        self.assertEqual(sp, kumocloud_config.MIN_COOL_SETPOINT)

    def test_get_is_invacation_hold_mode(self):
        """Test get_is_invacation_hold_mode returns False."""
        zone_info = {}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_is_invacation_hold_mode()
        self.assertFalse(result)

    def test_get_vacation_hold(self):
        """Test get_vacation_hold returns False."""
        zone_info = {}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_vacation_hold()
        self.assertFalse(result)

    def test_get_battery_status(self):
        """Test get_battery_status returns True for line power."""
        zone_info = {"rssi": {"rssi": -50.0}}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        setattr(mock_thermostat, "_cache_expires_at", 0)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        status = zone.get_battery_status()
        self.assertTrue(status)

    def test_set_heat_setpoint_not_implemented(self):
        """Test set_heat_setpoint logs warning."""
        zone_info = {}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Should not raise, just log warning
        zone.set_heat_setpoint(70)

    def test_set_cool_setpoint_not_implemented(self):
        """Test set_cool_setpoint logs warning."""
        zone_info = {}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Should not raise, just log warning
        zone.set_cool_setpoint(72)

    def test_refresh_zone_info_force(self):
        """Test refresh_zone_info with force_refresh."""
        zone_info = {"label": "Kitchen"}
        updated_info = {"label": "Kitchen Updated"}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        mock_thermostat.get_all_metadata.side_effect = [
            zone_info,
            zone_info,  # Called again during get_zone_name
            updated_info,
        ]
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Force refresh
        zone.refresh_zone_info(force_refresh=True)

        # Should have called get_all_metadata three times
        # (once in init, once in get_zone_name, once in refresh)
        self.assertEqual(mock_thermostat.get_all_metadata.call_count, 3)

    def test_refresh_zone_info_with_exception(self):
        """Test refresh_zone_info handles exceptions."""
        zone_info = {"label": "Kitchen"}

        mock_thermostat = self._create_mock_thermostat(zone_info)
        mock_thermostat.get_all_metadata.side_effect = [
            zone_info,
            zone_info,
            Exception("API Error"),
        ]
        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Should not raise, just log warning
        zone.refresh_zone_info(force_refresh=True)


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class RawJsonAndConversionUnitTest(utc.UnitTest):
    """
    Unit tests for get_raw_json and device conversion methods.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    @patch("src.kumocloud.requests.Session")
    def test_get_raw_json_success(self, mock_session_class):
        """Test get_raw_json returns legacy format."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Mock sites response
        sites_response = Mock()
        sites_response.status_code = 200
        sites_response.json.return_value = [{"id": "site1"}]
        sites_response.raise_for_status = Mock()

        # Mock zones response
        zones_response = Mock()
        zones_response.status_code = 200
        zones_response.json.return_value = [
            {
                "name": "Kitchen",
                "adapter": {"deviceSerial": "SERIAL1"},
            }
        ]
        zones_response.raise_for_status = Mock()

        # Mock device response
        device_response = Mock()
        device_response.status_code = 200
        device_response.json.return_value = {
            "roomTemp": 22.0,
            "spHeat": 20.0,
            "spCool": 24.0,
            "operationMode": 3,
            "power": True,
            "fanSpeed": 3,
            "humidity": 50,
            "macAddress": "AA:BB:CC:DD:EE:FF",
        }
        device_response.raise_for_status = Mock()

        # Responses for: sites, zones for _update_zone_assignments,
        # then sites, zones, device for get_raw_json
        mock_session.request.side_effect = [
            sites_response,
            zones_response,
            sites_response,
            zones_response,
            device_response,
        ]

        thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

        raw_json = thermostat.get_raw_json()

        # Verify legacy format structure
        self.assertEqual(len(raw_json), 4)
        self.assertIn("token", raw_json[0])
        self.assertIsInstance(raw_json[1], str)  # timestamp
        self.assertIn("children", raw_json[2])
        self.assertIsInstance(raw_json[3], str)  # device_token

    def test_convert_device_to_legacy_format(self):
        """Test _convert_device_to_legacy_format conversion."""
        device = {
            "roomTemp": 22.0,
            "spHeat": 20.0,
            "spCool": 24.0,
            "operationMode": 3,
            "power": True,
            "fanSpeed": 3,
            "humidity": 50,
            "macAddress": "AA:BB:CC:DD:EE:FF",
            "energySave": False,
            "hasHumiditySensor": True,
            "rssi": -45,
            "displayConfig": {"defrost": False, "standby": False},
        }

        zone = {"name": "Kitchen"}

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            legacy = getattr(
                thermostat, "_convert_device_to_legacy_format"
            )(device, zone)

            # Verify legacy format fields
            self.assertEqual(legacy["label"], "Kitchen")
            self.assertEqual(legacy["address"], "AA:BB:CC:DD:EE:FF")
            self.assertEqual(
                legacy["reportedCondition"]["room_temp"], 22.0
            )
            self.assertEqual(legacy["reportedCondition"]["sp_heat"], 20.0)
            self.assertEqual(legacy["reportedCondition"]["sp_cool"], 24.0)
            self.assertEqual(
                legacy["reportedCondition"]["operation_mode"], 3
            )
            self.assertEqual(legacy["reportedCondition"]["power"], 1)
            self.assertEqual(legacy["reportedCondition"]["fan_speed"], 3)
            self.assertEqual(legacy["reportedCondition"]["humidity"], 50)
            self.assertEqual(
                legacy["reportedInitialSettings"]["energy_save"], 0
            )

    def test_convert_device_to_legacy_format_fan_speed_zero(self):
        """Test conversion with fan_speed of zero."""
        device = {
            "roomTemp": 22.0,
            "fanSpeed": 0,
        }
        zone = {"name": "Test"}

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            legacy = getattr(
                thermostat, "_convert_device_to_legacy_format"
            )(device, zone)

            # Fan speed 0 should be "off"
            self.assertEqual(
                legacy["reportedCondition"]["more"]["fan_speed_text"], "off"
            )

    def test_convert_device_to_legacy_format_fan_speed_on(self):
        """Test conversion with fan_speed greater than zero."""
        device = {
            "roomTemp": 22.0,
            "fanSpeed": 3,
        }
        zone = {"name": "Test"}

        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            legacy = getattr(
                thermostat, "_convert_device_to_legacy_format"
            )(device, zone)

            # Fan speed > 0 should be "on"
            self.assertEqual(
                legacy["reportedCondition"]["more"]["fan_speed_text"], "on"
            )


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class ErrorHandlingUnitTest(utc.UnitTest):
    """
    Unit tests for error handling and edge cases.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)
        kumocloud_config.metadata.setdefault(0, {"zone_name": "Test Zone"})

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    def test_get_target_zone_id(self):
        """Test get_target_zone_id returns zone value."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            zone_id = thermostat.get_target_zone_id(5)
            self.assertEqual(zone_id, 5)

    def test_validate_serial_numbers_empty_authenticated(self):
        """Test _validate_serial_numbers with empty list but authenticated."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            setattr(thermostat, "_authenticated", True)

            # Should raise AuthenticationError
            with self.assertRaises(tc.AuthenticationError):
                getattr(thermostat, "_validate_serial_numbers")([])  # type: ignore

    @patch("src.kumocloud.requests.Session")
    def test_get_specific_zone_data_by_name(self, mock_session_class):
        """Test _get_specific_zone_data with zone name."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Setup metadata
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Kitchen", "serial_number": "SERIAL1"}
        })

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Mock get_raw_json
            mock_raw = [
                {},
                "",
                {
                    "children": [
                        {"zoneTable": {"SERIAL1": {"label": "Kitchen"}}}
                    ]
                },
                "",
            ]
            thermostat.get_raw_json = Mock(return_value=mock_raw)

            result = getattr(thermostat, "_get_specific_zone_data")(  # type: ignore
                "Kitchen", ["SERIAL1"]
            )

            self.assertEqual(result["label"], "Kitchen")

    def test_print_all_thermostat_metadata(self):
        """Test print_all_thermostat_metadata doesn't raise."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ), patch.object(
            kumocloud.ThermostatClass, "get_all_metadata"
        ) as mock_metadata, patch.object(
            kumocloud.ThermostatClass,
            "exec_print_all_thermostat_metadata",
        ):
            mock_metadata.return_value = {"test": "data"}
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Should not raise
            thermostat.print_all_thermostat_metadata(0)

    @patch("src.kumocloud.requests.Session")
    def test_assign_serials_sequentially(self, mock_session_class):
        """Test _assign_serials_sequentially fallback method."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Setup metadata
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Zone 0", "serial_number": None},
            1: {"zone_name": "Zone 1", "serial_number": None},
        })

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            serials = ["SERIAL1", "SERIAL2"]
            getattr(thermostat, "_assign_serials_sequentially")(serials)  # type: ignore

            # Verify sequential assignment
            self.assertEqual(
                kumocloud_config.metadata[0]["serial_number"], "SERIAL1"
            )
            self.assertEqual(
                kumocloud_config.metadata[1]["serial_number"], "SERIAL2"
            )

    def test_thermostat_zone_get_mock_value_for_failed_auth_temp(self):
        """Test _get_mock_value_for_failed_auth with temp key."""
        zone_info = {"authentication_status": "failed"}

        mock_thermostat = Mock()
        mock_thermostat.device_id = 0
        mock_thermostat.zone_number = 0
        mock_thermostat.get_all_metadata.return_value = zone_info
        mock_thermostat.get_bound_metadata.side_effect = (
            mock_thermostat.get_all_metadata
        )
        setattr(mock_thermostat, "_cache_expires_at", 0)

        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Request temperature parameter when auth failed
        result = zone.get_parameter("temp", default_val=None)

        # Should return bogus int for temp
        self.assertEqual(result, util.BOGUS_INT)

    def test_thermostat_zone_get_mock_value_for_failed_auth_humidity(
        self,
    ):
        """Test _get_mock_value_for_failed_auth with humidity key."""
        zone_info = {"authentication_status": "failed"}

        mock_thermostat = Mock()
        mock_thermostat.device_id = 0
        mock_thermostat.zone_number = 0
        mock_thermostat.get_all_metadata.return_value = zone_info
        mock_thermostat.get_bound_metadata.side_effect = (
            mock_thermostat.get_all_metadata
        )
        setattr(mock_thermostat, "_cache_expires_at", 0)

        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter("humidity", default_val=None)
        self.assertEqual(result, util.BOGUS_INT)

    def test_thermostat_zone_get_mock_value_for_failed_auth_mode(self):
        """Test _get_mock_value_for_failed_auth with mode key."""
        zone_info = {"authentication_status": "failed"}

        mock_thermostat = Mock()
        mock_thermostat.device_id = 0
        mock_thermostat.zone_number = 0
        mock_thermostat.get_all_metadata.return_value = zone_info
        mock_thermostat.get_bound_metadata.side_effect = (
            mock_thermostat.get_all_metadata
        )
        setattr(mock_thermostat, "_cache_expires_at", 0)

        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter("operation_mode", default_val=None)
        self.assertEqual(result, 0)

    def test_thermostat_zone_get_setpoint_default_heat(self):
        """Test _get_setpoint_default with heat setpoint."""
        zone_info = {"authentication_status": "failed"}

        mock_thermostat = Mock()
        mock_thermostat.device_id = 0
        mock_thermostat.zone_number = 0
        mock_thermostat.get_all_metadata.return_value = zone_info
        mock_thermostat.get_bound_metadata.side_effect = (
            mock_thermostat.get_all_metadata
        )
        setattr(mock_thermostat, "_cache_expires_at", 0)

        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter("heat_setpoint", default_val=None)
        self.assertEqual(result, 68)

    def test_thermostat_zone_get_setpoint_default_cool(self):
        """Test _get_setpoint_default with cool setpoint."""
        zone_info = {"authentication_status": "failed"}

        mock_thermostat = Mock()
        mock_thermostat.device_id = 0
        mock_thermostat.zone_number = 0
        mock_thermostat.get_all_metadata.return_value = zone_info
        mock_thermostat.get_bound_metadata.side_effect = (
            mock_thermostat.get_all_metadata
        )
        setattr(mock_thermostat, "_cache_expires_at", 0)

        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        result = zone.get_parameter("cool_setpoint", default_val=None)
        self.assertEqual(result, 70)

    def test_thermostat_zone_handle_parameter_error_raises(self):
        """Test _handle_parameter_error raises when no default."""
        zone_info = {"label": "Test Zone"}

        mock_thermostat = Mock()
        mock_thermostat.device_id = 0
        mock_thermostat.zone_number = 0
        mock_thermostat.get_all_metadata.return_value = zone_info
        mock_thermostat.get_bound_metadata.side_effect = (
            mock_thermostat.get_all_metadata
        )
        setattr(mock_thermostat, "_cache_expires_at", 0)

        zone = kumocloud.ThermostatZone(mock_thermostat, verbose=False)

        # Request nonexistent key with no default
        with self.assertRaises((KeyError, TypeError)):
            zone.get_parameter("nonexistent_key")

    @patch("src.kumocloud.requests.Session")
    def test_update_config_with_indices_duplicates(
        self, mock_session_class
    ):
        """Test _update_config_with_indices handles duplicate indices."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        with patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ), patch.object(kumocloud_config, "LIVING_ROOM", 3), patch.object(
            kumocloud_config, "KITCHEN", 4
        ), patch.object(kumocloud_config, "BASEMENT", 5):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)

            # Pass same index multiple times
            getattr(thermostat, "_update_config_with_indices")(0, 0, 0)  # type: ignore

            # The first semantic match wins without altering supported zones.
            self.assertEqual(kumocloud_config.LIVING_ROOM, 0)
            self.assertIsNone(kumocloud_config.KITCHEN)
            self.assertIsNone(kumocloud_config.BASEMENT)

    @patch("src.kumocloud.requests.Session")
    def test_populate_metadata_requests_exception(
        self, mock_session_class
    ):
        """Test _populate_metadata handles RequestException."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Setup metadata
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Zone 0", "serial_number": None}
        })

        # Mock request to raise exception
        mock_session.request.side_effect = (
            requests.exceptions.RequestException("Network error")
        )

        with patch.object(kumocloud.ThermostatClass, "_update_zone_assignments"):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=True)

        # Should fall back to sequential assignment and log fallback constant
        with patch("src.kumocloud.util.log_msg") as mock_log_msg:
            getattr(thermostat, "_populate_metadata")(["SERIAL1"])  # type: ignore

        logged_messages = [
            call.args[0] for call in mock_log_msg.call_args_list if call.args
        ]
        self.assertIn(
            kumocloud.SEQUENTIAL_ASSIGNMENT_FALLBACK_MSG,
            logged_messages
        )

        # Should have assigned sequentially
        self.assertEqual(
            kumocloud_config.metadata[0]["serial_number"], "SERIAL1"
        )

    @patch("src.kumocloud.requests.Session")
    def test_populate_metadata_key_error(self, mock_session_class):
        """Test _populate_metadata handles KeyError in data structure."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Setup metadata
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Zone 0", "serial_number": None}
        })

        # Mock sites response
        sites_response = Mock()
        sites_response.json.return_value = [{"id": "site1"}]
        sites_response.raise_for_status = Mock()

        # Mock zones response with bad structure
        zones_response = Mock()
        zones_response.json.return_value = [
            {"name": "Zone"}
            # Missing adapter.deviceSerial
        ]
        zones_response.raise_for_status = Mock()

        mock_session.request.side_effect = [
            sites_response,
            zones_response,
        ]

        with patch.object(kumocloud.ThermostatClass, "_update_zone_assignments"):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=True)

        # Should fall back to sequential assignment
        getattr(thermostat, "_populate_metadata")(["SERIAL1"])  # type: ignore

        # Should have assigned sequentially
        self.assertEqual(
            kumocloud_config.metadata[0]["serial_number"], "SERIAL1"
        )

    @patch("src.kumocloud.requests.Session")
    def test_populate_metadata_type_error(self, mock_session_class):
        """Test _populate_metadata handles TypeError."""
        mock_session = Mock()
        mock_session_class.return_value = mock_session

        # Mock authentication
        auth_response = Mock()
        auth_response.json.return_value = {
            "token": {"access": "token", "refresh": "refresh"}
        }
        auth_response.raise_for_status = Mock()
        mock_session.post.return_value = auth_response

        # Setup metadata
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Zone 0", "serial_number": None}
        })

        # Mock sites to return None (causes TypeError)
        sites_response = Mock()
        sites_response.json.return_value = None
        sites_response.raise_for_status = Mock()

        mock_session.request.return_value = sites_response

        with patch.object(kumocloud.ThermostatClass, "_update_zone_assignments"):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=True)

        # Should fall back to sequential assignment
        getattr(thermostat, "_populate_metadata")(["SERIAL1"])  # type: ignore

        # Should have assigned sequentially
        self.assertEqual(
            kumocloud_config.metadata[0]["serial_number"], "SERIAL1"
        )


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class SerialMatchHelperUnitTest(utc.UnitTest):
    """
    Unit tests for the helper methods extracted from _populate_metadata.

    These tests directly exercise _log_serial_match_warning,
    _get_serial_to_zone_name_map, and _assign_serials_by_zone_name
    to ensure the refactored helpers preserve the original behaviour.
    """

    def _make_thermostat(self, verbose=False):
        """Return a ThermostatClass instance with auth/zone-assign mocked."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            return kumocloud.ThermostatClass(zone=0, verbose=verbose)

    def setUp(self):
        """Save original metadata for restoration after each test."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)

    def tearDown(self):
        """Restore original metadata."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    # ------------------------------------------------------------------
    # _log_serial_match_warning
    # ------------------------------------------------------------------

    def test_log_serial_match_warning_verbose_true(self):
        """_log_serial_match_warning logs when verbose=True."""
        thermostat = self._make_thermostat(verbose=True)
        with patch.object(util, "log_msg") as mock_log:
            getattr(thermostat, "_log_serial_match_warning")(
                "test warning"
            )  # type: ignore
            mock_log.assert_called_once()
            call_args = mock_log.call_args
            self.assertIn("test warning", call_args[0])

    def test_log_serial_match_warning_verbose_false(self):
        """_log_serial_match_warning is silent when verbose=False."""
        thermostat = self._make_thermostat(verbose=False)
        with patch.object(util, "log_msg") as mock_log:
            getattr(thermostat, "_log_serial_match_warning")(
                "test warning"
            )  # type: ignore
            mock_log.assert_not_called()

    # ------------------------------------------------------------------
    # _get_serial_to_zone_name_map
    # ------------------------------------------------------------------

    def test_get_serial_to_zone_name_map_success(self):
        """_get_serial_to_zone_name_map builds correct map from API data."""
        thermostat = self._make_thermostat()

        mock_zones = [
            {"name": "Living Room", "adapter": {"deviceSerial": "SN001"}},
            {"name": "Kitchen", "adapter": {"deviceSerial": "SN002"}},
        ]
        with patch.object(
            thermostat, "_get_sites", return_value=[{"id": "site1"}]
        ), patch.object(thermostat, "_get_zones", return_value=mock_zones):
            result = getattr(
                thermostat, "_get_serial_to_zone_name_map"
            )()  # type: ignore

        self.assertEqual(result, {"SN001": "Living Room", "SN002": "Kitchen"})

    def test_get_serial_to_zone_name_map_no_sites(self):
        """_get_serial_to_zone_name_map returns {} when sites list is empty."""
        thermostat = self._make_thermostat()
        with patch.object(thermostat, "_get_sites", return_value=[]):
            result = getattr(
                thermostat, "_get_serial_to_zone_name_map"
            )()  # type: ignore
        self.assertEqual(result, {})

    def test_get_serial_to_zone_name_map_no_site_id(self):
        """_get_serial_to_zone_name_map returns {} when site has no id."""
        thermostat = self._make_thermostat()
        with patch.object(
            thermostat, "_get_sites", return_value=[{"name": "no-id"}]
        ):
            result = getattr(
                thermostat, "_get_serial_to_zone_name_map"
            )()  # type: ignore
        self.assertEqual(result, {})

    def test_get_serial_to_zone_name_map_no_zones(self):
        """_get_serial_to_zone_name_map returns {} when zones list is empty."""
        thermostat = self._make_thermostat()
        with patch.object(
            thermostat, "_get_sites", return_value=[{"id": "site1"}]
        ), patch.object(thermostat, "_get_zones", return_value=[]):
            result = getattr(
                thermostat, "_get_serial_to_zone_name_map"
            )()  # type: ignore
        self.assertEqual(result, {})

    def test_get_serial_to_zone_name_map_skips_missing_serial(self):
        """_get_serial_to_zone_name_map skips zones with no deviceSerial."""
        thermostat = self._make_thermostat()
        mock_zones = [
            {"name": "Living Room", "adapter": {}},  # no deviceSerial
            {"name": "Kitchen", "adapter": {"deviceSerial": "SN002"}},
        ]
        with patch.object(
            thermostat, "_get_sites", return_value=[{"id": "site1"}]
        ), patch.object(thermostat, "_get_zones", return_value=mock_zones):
            result = getattr(
                thermostat, "_get_serial_to_zone_name_map"
            )()  # type: ignore
        self.assertEqual(result, {"SN002": "Kitchen"})

    # ------------------------------------------------------------------
    # _assign_serials_by_zone_name
    # ------------------------------------------------------------------

    def test_assign_serials_by_zone_name_success(self):
        """_assign_serials_by_zone_name assigns serials to correct indices."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Living Room", "serial_number": None},
            1: {"zone_name": "Kitchen", "serial_number": None},
        })
        thermostat = self._make_thermostat()

        serial_to_zone_name = {"SN001": "Living Room", "SN002": "Kitchen"}
        getattr(thermostat, "_assign_serials_by_zone_name")(
            ["SN001", "SN002"], serial_to_zone_name
        )  # type: ignore

        self.assertEqual(kumocloud_config.metadata[0]["serial_number"], "SN001")
        self.assertEqual(kumocloud_config.metadata[1]["serial_number"], "SN002")

    def test_assign_serials_by_zone_name_unknown_serial(self):
        """_assign_serials_by_zone_name logs warning for unmatched serial."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Living Room", "serial_number": None},
        })
        thermostat = self._make_thermostat(verbose=True)

        with patch.object(util, "log_msg") as mock_log:
            getattr(thermostat, "_assign_serials_by_zone_name")(
                ["UNKNOWN_SN"], {}
            )  # type: ignore
            mock_log.assert_called_once()
            warning_msg = mock_log.call_args[0][0]
            self.assertIn("could not be matched", warning_msg)

        # Metadata should remain unmodified
        self.assertIsNone(kumocloud_config.metadata[0]["serial_number"])

    def test_assign_serials_by_zone_name_unknown_zone_in_api(self):
        """_assign_serials_by_zone_name logs warning for API zone not in metadata."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update({
            0: {"zone_name": "Living Room", "serial_number": None},
        })
        thermostat = self._make_thermostat(verbose=True)

        # API returns a zone name that does not exist in metadata
        serial_to_zone_name = {"SN001": "Garage"}
        with patch.object(util, "log_msg") as mock_log:
            getattr(thermostat, "_assign_serials_by_zone_name")(
                ["SN001"], serial_to_zone_name
            )  # type: ignore
            mock_log.assert_called_once()
            warning_msg = mock_log.call_args[0][0]
            self.assertIn("not found in metadata", warning_msg)

        self.assertIsNone(kumocloud_config.metadata[0]["serial_number"])


@unittest.skipIf(
    kumocloud_import_error,
    "kumocloud import failed, tests are disabled",
)
class AuthenticationFailureUnitTest(utc.UnitTest):
    """
    Unit tests for graceful degradation when v3 authentication fails.

    When the KumoCloud v3 login is rejected (e.g. HTTP 403 from a cloud
    hosted CI runner), the module returns minimal mock metadata instead of
    raising, so that downstream code and integration tests degrade
    gracefully.
    """

    def setUp(self):
        """Setup for unit tests."""
        super().setUp()
        self.print_test_name()
        self.original_metadata = copy.deepcopy(kumocloud_config.metadata)

    def tearDown(self):
        """Cleanup after unit tests."""
        kumocloud_config.metadata.clear()
        kumocloud_config.metadata.update(self.original_metadata)
        super().tearDown()

    def test_validate_serial_numbers_empty_unauthenticated(self):
        """Test _validate_serial_numbers with empty list, auth failed."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            setattr(thermostat, "_authenticated", False)

            # Should return minimal metadata instead of raising
            result = getattr(thermostat, "_validate_serial_numbers")([])
            self.assertEqual(
                result, {"authentication_status": "failed", "zones": []}
            )

    def test_validate_serial_numbers_populated(self):
        """Test _validate_serial_numbers returns None for valid list."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            setattr(thermostat, "_authenticated", True)

            self.assertIsNone(
                getattr(thermostat, "_validate_serial_numbers")(["SERIAL1"])
            )

    def test_get_zone_raw_data_auth_failed(self):
        """Verify auth failure returns minimal metadata, not IndexError.

        Regression test: the auth failure sentinel returned by
        _validate_serial_numbers must be propagated by _get_zone_raw_data,
        otherwise an empty serial number list causes an IndexError.
        """
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            setattr(thermostat, "_authenticated", False)

            expected = {"authentication_status": "failed", "zones": []}
            # zone as int, zone as name, and all zones (None)
            for zone in [0, "Living Room", None]:
                result = getattr(thermostat, "_get_zone_raw_data")(zone, [])
                self.assertEqual(
                    result,
                    expected,
                    f"zone={zone}: expected minimal metadata, got {result}",
                )

    def test_get_metadata_auth_failed_returns_mock_parameter(self):
        """Verify get_metadata returns mock values when auth failed."""
        with patch.object(
            kumocloud.ThermostatClass, "_authenticate"
        ), patch.object(
            kumocloud.ThermostatClass, "_update_zone_assignments"
        ), patch.object(
            kumocloud.ThermostatClass, "get_indoor_units", return_value=[]
        ):
            thermostat = kumocloud.ThermostatClass(zone=0, verbose=False)
            setattr(thermostat, "_authenticated", False)

            # full metadata dict is returned when parameter is None
            self.assertIsInstance(thermostat.get_metadata(zone=0), dict)

            # mock value of correct type is returned for a parameter
            self.assertIsInstance(
                thermostat.get_metadata(zone=0, parameter="address"), str
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
