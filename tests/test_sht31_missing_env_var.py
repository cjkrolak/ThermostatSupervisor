"""
Unit test for SHT31 environment variable fallback logic.

This test validates the fix for issue where SHT31 ThermostatClass
was failing when environment variables are missing in unit test mode.
"""

# built-in imports
import os
import unittest
from unittest.mock import patch

# third-party imports

# local imports
from src import sht31, sht31_config
from src import utilities as util
from tests import unit_test_common as utc


class TestSHT31MissingEnvVar(utc.UnitTest):
    """Test SHT31 INI routing and reserved unit-test zone behavior."""

    def setUp(self):
        """Set up test fixtures."""
        super().setUp()
        self.original_cwd = os.getcwd()

    def tearDown(self):
        """Clean up after tests."""
        os.chdir(self.original_cwd)
        super().tearDown()

    @patch("src.environment._read_supervisor_env_file")
    @patch.dict(os.environ, {}, clear=False)
    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    def test_missing_env_var_fallback_in_unit_test_mode(
        self, mock_spawn, mock_read_env_file
    ):
        """
        Test that INI device addresses work when environment values are absent.
        """
        mock_spawn.return_value = None
        # Mock the file reading to return empty dict (simulating missing file)
        mock_read_env_file.return_value = {}

        with patch.object(util, "unit_test_mode", True):
            # Verify unit test mode is actually set
            self.assertTrue(
                util.unit_test_mode,
                "unit_test_mode should be True for this test",
            )

            # Clear the env var from OS environment if it exists
            # to simulate missing environment variable scenario. The
            # patch.dict decorator above restores os.environ afterward.
            os.environ.pop("SHT31_REMOTE_IP_ADDRESS_1", None)

            tstat = sht31.ThermostatClass(1, verbose=False)

            self.assertEqual(tstat.ip_address, "192.0.2.3")

            # Verify the URL is properly formed
            expected_components = [
                "http://192.0.2.3:5000",
                "/unit",
                "measurements=10",
                "seed=127",
            ]
            for component in expected_components:
                self.assertIn(component, tstat.url)

            # Verify URL does NOT contain None or empty host
            self.assertNotIn("http://:5000", tstat.url)
            self.assertNotIn("None", tstat.url)

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    @patch.dict(os.environ, {}, clear=False)
    def test_missing_env_var_fails_in_non_unit_test_mode(self, mock_spawn):
        """
        Test that site.ini removes the production environment dependency.
        """
        mock_spawn.return_value = None

        with patch.object(util, "unit_test_mode", False):
            # Verify unit test mode is actually disabled
            self.assertFalse(
                util.unit_test_mode,
                "unit_test_mode should be False for this test",
            )

            # Clear the env var from OS environment if it exists. The
            # patch.dict decorator above restores os.environ afterward.
            os.environ.pop("SHT31_REMOTE_IP_ADDRESS_1", None)

            tstat = sht31.ThermostatClass(1, verbose=False)
            self.assertEqual(tstat.ip_address, "192.0.2.3")

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    def test_placeholder_value_preserved_in_non_unit_test_mode(self, mock_spawn):
        """
        Test that site.ini remains authoritative over placeholders.
        """
        mock_spawn.return_value = None

        # Create a temporary supervisor-env.txt with placeholder value
        import tempfile

        with patch.object(util, "unit_test_mode", False):
            with tempfile.TemporaryDirectory() as temp_dir:
                try:
                    os.chdir(temp_dir)

                    # Create supervisor-env.txt with placeholder value
                    with open("supervisor-env.txt", "w") as f:
                        f.write("SHT31_REMOTE_IP_ADDRESS_1=***\n")

                    tstat = sht31.ThermostatClass(1, verbose=False)
                    self.assertEqual(tstat.ip_address, "192.0.2.3")
                finally:
                    # Change back to original directory before cleanup
                    os.chdir(self.original_cwd)

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    @patch.dict(os.environ, {}, clear=True)  # Clear environment variables
    def test_placeholder_value_fallback_in_unit_test_mode(self, mock_spawn):
        """
        Test that placeholder environment values do not override site.ini.
        """
        mock_spawn.return_value = None

        # Create a temporary supervisor-env.txt with placeholder value
        import tempfile

        with patch.object(util, "unit_test_mode", True):
            with tempfile.TemporaryDirectory() as temp_dir:
                try:
                    os.chdir(temp_dir)

                    # Create supervisor-env.txt with placeholder value
                    with open("supervisor-env.txt", "w") as f:
                        f.write("SHT31_REMOTE_IP_ADDRESS_1=***\n")

                    tstat = sht31.ThermostatClass(1, verbose=False)
                    self.assertEqual(tstat.ip_address, "192.0.2.3")
                finally:
                    # Change back to original directory before cleanup
                    os.chdir(self.original_cwd)

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    def test_unit_test_zone_still_works(self, mock_spawn):
        """Test that the unit test zone (99) still works as expected."""
        mock_spawn.return_value = None

        with patch.object(util, "unit_test_mode", True):
            # Zone 99 should work (this was already working before the fix)
            tstat = sht31.ThermostatClass(sht31_config.UNIT_TEST_ZONE, verbose=False)

            # Should get local IP via existing logic in environment.py
            self.assertIsNotNone(tstat.ip_address)
            self.assertIn("http://", tstat.url)
            self.assertNotIn("http://:5000", tstat.url)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
