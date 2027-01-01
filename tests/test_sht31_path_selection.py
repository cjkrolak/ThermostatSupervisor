"""
Unit test for SHT31 flask path selection logic.

This test validates the fix for issue where SHT31 ThermostatClass
was not using the correct path (/unit) during unit tests.
"""

# built-in imports
import unittest
from unittest.mock import Mock, patch

# third-party imports

# local imports
from src import sht31, sht31_config
from src import utilities as util
from tests import test_sht31_integration
from tests import unit_test_common as utc


class TestSHT31PathSelection(utc.UnitTest):
    """Test SHT31 flask path selection logic."""

    def setUp(self):
        """Set up test fixtures."""
        super().setUp()

    def tearDown(self):
        """Clean up after tests."""
        super().tearDown()

    @patch.object(sht31.ThermostatClass, "get_target_zone_id")
    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    def test_unit_test_zone_always_uses_unit_path(self, mock_spawn, mock_get_zone_id):
        """Test that zone 99 always uses unit test path."""
        mock_get_zone_id.return_value = "127.0.0.1"
        mock_spawn.return_value = None

        for unit_test_mode_setting in [False, True]:
            with self.subTest(unit_test_mode=unit_test_mode_setting):
                with patch.object(util, "unit_test_mode", unit_test_mode_setting):
                    tstat = sht31.ThermostatClass(
                        sht31_config.UNIT_TEST_ZONE,
                        sht31_config.flask_folder.production,
                        verbose=False,
                    )

                    self.assertEqual(tstat.path, sht31_config.flask_folder.unit_test)
                    self.assertIn("/unit", tstat.url)
                    self.assertIn("seed=", tstat.url)

    @patch.object(sht31.ThermostatClass, "get_target_zone_id")
    def test_regular_zone_normal_mode_uses_production_path(self, mock_get_zone_id):
        """Test that regular zones use production path in normal mode."""
        mock_get_zone_id.return_value = "127.0.0.1"

        with patch.object(util, "unit_test_mode", False):
            tstat = sht31.ThermostatClass(
                1, sht31_config.flask_folder.production, verbose=False
            )

            self.assertEqual(tstat.path, sht31_config.flask_folder.production)
            self.assertIn("/data", tstat.url)
            self.assertNotIn("seed=", tstat.url)

    @patch.object(sht31.ThermostatClass, "get_target_zone_id")
    def test_regular_zone_unit_test_mode_uses_unit_path(self, mock_get_zone_id):
        """Test that regular zones use unit test path in unit test mode."""
        mock_get_zone_id.return_value = "127.0.0.1"

        # This is the main fix being tested
        with patch.object(util, "unit_test_mode", True):
            tstat = sht31.ThermostatClass(
                1, sht31_config.flask_folder.production, verbose=False
            )

            self.assertEqual(tstat.path, sht31_config.flask_folder.unit_test)
            self.assertIn("/unit", tstat.url)
            self.assertIn("seed=", tstat.url)

    @patch.object(sht31.ThermostatClass, "get_target_zone_id")
    def test_custom_path_preserved(self, mock_get_zone_id):
        """Test that custom paths are preserved."""
        mock_get_zone_id.return_value = "127.0.0.1"

        for unit_test_mode_setting in [False, True]:
            with self.subTest(unit_test_mode=unit_test_mode_setting):
                with patch.object(util, "unit_test_mode", unit_test_mode_setting):
                    custom_path = "/custom"
                    tstat = sht31.ThermostatClass(1, custom_path, verbose=False)

                    # Custom paths should not be changed
                    self.assertEqual(tstat.path, custom_path)
                    self.assertIn("/custom", tstat.url)
                    self.assertNotIn("seed=", tstat.url)

    @patch.object(sht31.ThermostatClass, "get_target_zone_id")
    def test_integration_test_scenario_fix(self, mock_get_zone_id):
        """
        Test the specific scenario that was failing.

        This reproduces the exact error scenario:
        - Zone 1 (from integration test argv)
        - Unit test mode enabled (as in test environment)
        - Should use /unit path, not /data
        """
        mock_get_zone_id.return_value = "bsl-pi0.ddns.net"

        with patch.object(util, "unit_test_mode", True):
            tstat = sht31.ThermostatClass(1, verbose=False)

            # Verify the URL contains the expected components
            self.assertIn("bsl-pi0.ddns.net:5000", tstat.url)
            self.assertIn("/unit", tstat.url)
            self.assertIn("measurements=10", tstat.url)
            self.assertIn("seed=127", tstat.url)

            # Most importantly, verify it does NOT contain /data
            self.assertNotIn("/data", tstat.url)

    @patch("src.sht31.requests.get")
    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    @patch.object(sht31.ThermostatClass, "get_target_zone_id", return_value="127.0.0.1")
    def test_integration_uses_emulated_zone_after_site_load(
        self, mock_zone_id, mock_spawn, mock_get
    ) -> None:
        """Use the local emulator even when site settings select a real zone."""
        mock_get.return_value.text = ""
        mock_get.return_value.json.return_value = {sht31_config.API_TEMPF_MEAN: 72.5}

        with patch.object(sht31_config, "default_zone", 0):
            integration = test_sht31_integration.FunctionalIntegrationTest(
                methodName="test_get_meta_data"
            )
            integration.setUp()
            thermostat = sht31.ThermostatClass(integration.unit_test_argv[2])

        self.assertEqual(thermostat.zone_name, sht31_config.UNIT_TEST_ZONE)
        mock_zone_id.assert_called_once_with(sht31_config.UNIT_TEST_ZONE)
        mock_spawn.assert_called_once()
        self.assertIn("/unit?", thermostat.url)
        value = thermostat.get_metadata(parameter=sht31_config.API_TEMPF_MEAN)
        self.assertIsInstance(value, float)
        self.assertEqual(value, 72.5)

    def test_integration_replaces_stale_thermostat_and_zone(self) -> None:
        """Do not reuse another brand's cache after a failed checkout."""
        thermostat = Mock(spec=sht31.ThermostatClass)
        zone = Mock(spec=sht31.ThermostatZone)
        for old_thermostat, old_zone in (
            (object(), object()),
            (thermostat, object()),
            (object(), zone),
            (None, zone),
            (thermostat, None),
        ):
            with self.subTest(old_thermostat=old_thermostat, old_zone=old_zone):
                integration = test_sht31_integration.FunctionalIntegrationTest(
                    methodName="test_get_meta_data"
                )
                integration.setUp()
                with (
                    patch.object(utc.IntegrationTest, "Thermostat", old_thermostat),
                    patch.object(utc.IntegrationTest, "Zone", old_zone),
                    patch.object(
                        utc.tc,
                        "create_thermostat_instance",
                        return_value=(thermostat, zone),
                    ) as create,
                ):
                    actual = integration.setup_thermostat_zone()
                    self.assertEqual(actual, (thermostat, zone))
                    create.assert_called_once()
                    self.assertEqual(integration.setup_thermostat_zone(), actual)
                    create.assert_called_once()


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
