"""
Unit test for SHT31 empty IP address validation.

This test validates the fix for issue where SHT31 ThermostatClass
was creating invalid URLs when environment variables contain empty values.
"""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from src import environment as env
from src import sht31
from src import utilities as util
from tests import unit_test_common as utc


class TestSHT31EmptyIP(utc.UnitTest):
    """Test SHT31 empty IP address validation."""

    def setUp(self):
        """Set up test fixtures."""
        super().setUp()
        self.original_cwd = os.getcwd()
        validation = patch.object(sht31.api, "validate_configured_zone")
        validation.start()
        self.addCleanup(validation.stop)

    def tearDown(self):
        """Clean up after tests."""
        os.chdir(self.original_cwd)
        super().tearDown()

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    def test_empty_ip_address_raises_error_in_non_unit_test_mode(
        self, mock_spawn
    ):
        """
        Test that empty IP addresses raise ValueError in non-unit test mode.

        This ensures the server name is never blank in production.
        """
        mock_spawn.return_value = None

        with patch.object(util, 'unit_test_mode', False):
            with tempfile.TemporaryDirectory() as temp_dir:
                try:
                    os.chdir(temp_dir)

                    # Create supervisor-env.txt with empty value
                    with open("supervisor-env.txt", "w") as f:
                        f.write("SHT31_REMOTE_IP_ADDRESS_1=\n")

                    # This should raise ValueError
                    with self.assertRaises(ValueError) as context:
                        sht31.ThermostatClass(1, verbose=False)

                    # Verify the error message is informative
                    error_msg = str(context.exception)
                    self.assertIn("SHT31_REMOTE_IP_ADDRESS_1", error_msg)
                    self.assertIn("empty or missing", error_msg)
                    self.assertIn("Server IP address cannot be blank", error_msg)
                finally:
                    # Change back to original directory before cleanup
                    os.chdir(self.original_cwd)

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    def test_empty_ip_address_uses_fallback_in_unit_test_mode(
        self, mock_spawn
    ):
        """
        Test that empty IP addresses use localhost fallback in unit test mode.

        This ensures unit tests can run without environment variables.
        """
        mock_spawn.return_value = None

        with patch.object(util, 'unit_test_mode', True):
            with tempfile.TemporaryDirectory() as temp_dir:
                try:
                    os.chdir(temp_dir)

                    # Create supervisor-env.txt with empty value
                    with open("supervisor-env.txt", "w") as f:
                        f.write("SHT31_REMOTE_IP_ADDRESS_1=\n")

                    # This should NOT fail in unit test mode
                    tstat = sht31.ThermostatClass(1, verbose=False)

                    # Verify the IP address fallback works
                    self.assertEqual(tstat.ip_address, "127.0.0.1")

                    # Verify the URL is properly formed with localhost
                    self.assertIn("http://127.0.0.1:5000", tstat.url)
                    self.assertNotIn("http://:5000", tstat.url)
                finally:
                    # Change back to original directory before cleanup
                    os.chdir(self.original_cwd)

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    def test_valid_ip_address_works_in_both_modes(self, mock_spawn):
        """
        Test that valid IP addresses work correctly in both modes.
        """
        mock_spawn.return_value = None

        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                os.chdir(temp_dir)

                # Create supervisor-env.txt with valid IP
                with open("supervisor-env.txt", "w") as f:
                    f.write("SHT31_REMOTE_IP_ADDRESS_1=192.168.1.100\n")

                # Test in non-unit test mode
                with patch.object(util, 'unit_test_mode', False):
                    tstat = sht31.ThermostatClass(1, verbose=False)
                    self.assertEqual(tstat.ip_address, "192.168.1.100")
                    self.assertIn("http://192.168.1.100:5000", tstat.url)

                # Test in unit test mode
                with patch.object(util, 'unit_test_mode', True):
                    tstat = sht31.ThermostatClass(1, verbose=False)
                    self.assertEqual(tstat.ip_address, "192.168.1.100")
                    self.assertIn("http://192.168.1.100:5000", tstat.url)
            finally:
                # Change back to original directory before cleanup
                os.chdir(self.original_cwd)

    @patch.object(sht31.ThermostatClass, "spawn_flask_server")
    @patch.dict(os.environ, {}, clear=False)
    def test_none_ip_address_raises_error_in_non_unit_test_mode(
        self, mock_spawn: Mock
    ) -> None:
        """
        Test that None IP addresses raise ValueError in non-unit test mode.
        """
        mock_spawn.return_value = None

        with patch.object(util, 'unit_test_mode', False):
            # Clear the env var from OS environment if it exists
            # to simulate missing environment variable scenario. The
            # patch.dict decorator above restores os.environ afterward.
            os.environ.pop('SHT31_REMOTE_IP_ADDRESS_1', None)

            with tempfile.TemporaryDirectory() as temp_dir:
                try:
                    os.chdir(temp_dir)

                    # Keep the project-root fallback inside the empty fixture.
                    with patch.object(
                        env, "__file__", os.path.join(temp_dir, "src", "environment.py")
                    ):
                        with self.assertRaises(ValueError) as context:
                            sht31.ThermostatClass(1, verbose=False)

                    # Verify the error message is informative
                    error_msg = str(context.exception)
                    self.assertIn("SHT31_REMOTE_IP_ADDRESS_1", error_msg)
                    self.assertIn("empty or missing", error_msg)
                finally:
                    # Change back to original directory before cleanup
                    os.chdir(self.original_cwd)


if __name__ == "__main__":
    unittest.main(verbosity=2)
