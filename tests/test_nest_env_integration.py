#!/usr/bin/env python3
"""
Integration test for nest environment variable automation functionality.

This test validates that the full initialization process works correctly
with environment variable token cache automation.
"""

# built-in imports
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# third-party imports

# local imports
from src import nest
from src import utilities as util
from tests import unit_test_common as utc


@patch(
    "src.site_settings.DEFAULT_SITE_SETTINGS_PATH",
    Path(__file__).resolve().parent.parent / "site.ini.example",
)
class TestNestEnvIntegration(utc.UnitTest):
    """Integration test for nest environment variable automation."""

    def setUp(self):
        """Set up test fixtures."""
        super().setUp()
        self.print_test_name()

        # Create a temporary directory for cache files
        self.temp_dir = tempfile.mkdtemp()
        self.cache_file_path = os.path.join(self.temp_dir, "test_token_cache.json")

        # Mock required env vars
        self.mock_env_vars = {
            "GCLOUD_CLIENT_ID": "test_client_id",
            "GCLOUD_CLIENT_SECRET": "test_client_secret",
            "DAC_PROJECT_ID": "test_project_id",
            "NEST_ACCESS_TOKEN": "ya29.test_access_token",
            "NEST_REFRESH_TOKEN": "1//040test_refresh_token",
            "NEST_TOKEN_EXPIRES_IN": "3600",
        }

    def tearDown(self):
        """Clean up test fixtures."""
        # Clean up any files created
        if os.path.exists(self.cache_file_path):
            os.unlink(self.cache_file_path)
        os.rmdir(self.temp_dir)

    def test_integration_token_cache_creation(self):
        """Test integration of token cache creation with environment variables."""
        with patch.dict(os.environ, self.mock_env_vars, clear=True):
            # Verify cache file doesn't exist initially
            self.assertFalse(os.path.exists(self.cache_file_path))

            # Create minimal thermostat instance and call the method
            thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
            thermostat.access_token_cache_file = self.cache_file_path
            thermostat.verbose = True

            # Call the token cache creation method
            thermostat._create_token_cache_from_env_if_needed()

            # Verify token cache file was created
            self.assertTrue(os.path.exists(self.cache_file_path))

            # Verify token cache file contents
            with open(self.cache_file_path, "r", encoding="utf-8") as f:
                token_data = json.load(f)

            self.assertEqual(
                token_data["access_token"], self.mock_env_vars["NEST_ACCESS_TOKEN"]
            )
            self.assertEqual(
                token_data["refresh_token"], self.mock_env_vars["NEST_REFRESH_TOKEN"]
            )
            self.assertEqual(
                token_data["expires_in"],
                int(self.mock_env_vars["NEST_TOKEN_EXPIRES_IN"]),
            )

    def test_no_env_vars_no_cache_created(self):
        """Test no cache file created when environment variables missing."""
        oauth_vars = {
            "GCLOUD_CLIENT_ID": "test_client_id",
            "GCLOUD_CLIENT_SECRET": "test_client_secret",
            "DAC_PROJECT_ID": "test_project_id",
        }
        with patch.dict(os.environ, oauth_vars, clear=True):
            # Create minimal thermostat instance
            thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
            thermostat.access_token_cache_file = self.cache_file_path
            thermostat.verbose = True

            # Call the token cache creation method
            thermostat._create_token_cache_from_env_if_needed()

            # Verify no cache file was created
            self.assertFalse(os.path.exists(self.cache_file_path))

    def test_ini_tokens_create_cache(self) -> None:
        """Seed the Nest token cache from the shared site INI."""
        path = Path(self.temp_dir) / "site.ini"
        path.write_text(
            "[nest]\nNEST_ACCESS_TOKEN = access%token\n"
            "NEST_REFRESH_TOKEN = refresh=token\nNEST_TOKEN_EXPIRES_IN = 60\n",
            encoding="utf-8",
        )
        try:
            with (
                patch.object(
                    nest.env.site_settings, "DEFAULT_SITE_SETTINGS_PATH", path
                ),
                patch.dict(os.environ, {}, clear=True),
            ):
                thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
                thermostat.access_token_cache_file = self.cache_file_path
                thermostat.verbose = False
                thermostat._create_token_cache_from_env_if_needed()
                with open(self.cache_file_path, encoding="utf-8") as cache:
                    token_data = json.load(cache)
                self.assertEqual(token_data["access_token"], "access%token")
                self.assertEqual(token_data["refresh_token"], "refresh=token")
                self.assertEqual(token_data["expires_in"], 60)
        finally:
            path.unlink()


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
