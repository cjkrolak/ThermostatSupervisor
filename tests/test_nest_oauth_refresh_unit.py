#!/usr/bin/env python3
"""
Unit test for nest OAuth token refresh functionality.

This test validates the OAuth token refresh fix without requiring
actual nest hardware connection or valid OAuth credentials.
"""

# built-in imports
import json
import os
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

# third-party imports
import nest as nest_lib  # python-google-nest
import oauthlib.oauth2.rfc6749.errors
import requests
from requests_oauthlib import OAuth2Session

# local imports
from src import nest
from src import utilities as util
from tests import unit_test_common as utc


class TestNestOAuthRefresh(utc.UnitTest):
    """Test nest OAuth token refresh functionality."""

    def setUp(self):
        """Set up test fixtures."""
        super().setUp()
        self.print_test_name()

        # Create a temporary cache file
        self.test_cache_file = tempfile.NamedTemporaryFile(
            mode="w", delete=False, suffix=".json"
        )
        self.cache_file_path = self.test_cache_file.name

        # Sample initial token cache with valid tokens
        self.initial_token_data = {
            "access_token": "ya29.a0AfB_byOLD_ACCESS_TOKEN_EXPIRED",
            "refresh_token": (
                "1//040jmes6vvJ7gCgYIARAAGAQSNwF-L9IrdajcBypXM_Rbh0K"
                "clSy9j-oY3XYl8tb6Zhu1_0BgAPseN6pkAneuDmo0MY8qGGz8I"
                "ck"
            ),
            "expires_in": 3600,
        }

        # Write initial token data
        json.dump(self.initial_token_data, self.test_cache_file, indent=4)
        self.test_cache_file.close()

        # Preserve shared cache state to avoid cross-test contamination
        # using patching to ensure proper restoration.
        patcher_cache = patch.object(
            nest.ThermostatClass, "_shared_devices_cache", None
        )
        patcher_time = patch.object(
            nest.ThermostatClass, "_shared_devices_cache_time", 0.0
        )
        patcher_cache.start()
        self.addCleanup(patcher_cache.stop)
        patcher_time.start()
        self.addCleanup(patcher_time.stop)

    def tearDown(self):
        """Clean up test fixtures."""
        if os.path.exists(self.cache_file_path):
            os.unlink(self.cache_file_path)

    @patch("src.nest.requests.post")
    def test_refresh_oauth_token_with_new_refresh_token(self, mock_post):
        """Test OAuth refresh when server returns a new refresh token."""
        # Mock successful refresh response with new refresh token
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {
            "access_token": "ya29.a0AfB_byNEW_ACCESS_TOKEN",
            "refresh_token": "1//040NEW_REFRESH_TOKEN_DIFFERENT",
            "expires_in": 3600,
        }
        mock_post.return_value = mock_response

        # Create a minimal thermostat instance
        thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
        thermostat.access_token_cache_file = self.cache_file_path
        thermostat.client_id = "test_client_id"
        thermostat.client_secret = "test_client_secret"

        # Call the refresh method
        thermostat.refresh_oauth_token()

        # Verify the cache file was updated correctly
        with open(self.cache_file_path, "r", encoding="utf-8") as f:
            updated_data = json.load(f)

        # Check that both tokens were updated
        self.assertEqual(updated_data["access_token"], "ya29.a0AfB_byNEW_ACCESS_TOKEN")
        self.assertEqual(
            updated_data["refresh_token"], "1//040NEW_REFRESH_TOKEN_DIFFERENT"
        )
        self.assertEqual(updated_data["expires_in"], 3600)

        # Verify the refresh token was not overwritten with access token
        self.assertNotEqual(updated_data["refresh_token"], updated_data["access_token"])

    @patch("src.nest.requests.post")
    def test_refresh_oauth_token_without_new_refresh_token(self, mock_post):
        """Test OAuth refresh when server does NOT return a new refresh token."""
        # Mock successful refresh response without new refresh token
        # (common for Google OAuth)
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {
            "access_token": "ya29.a0AfB_byNEW_ACCESS_TOKEN",
            "expires_in": 3600,
            # No refresh_token in response
        }
        mock_post.return_value = mock_response

        # Save original refresh token for comparison
        original_refresh_token = self.initial_token_data["refresh_token"]

        # Create a minimal thermostat instance
        thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
        thermostat.access_token_cache_file = self.cache_file_path
        thermostat.client_id = "test_client_id"
        thermostat.client_secret = "test_client_secret"

        # Call the refresh method
        thermostat.refresh_oauth_token()

        # Verify the cache file was updated correctly
        with open(self.cache_file_path, "r", encoding="utf-8") as f:
            updated_data = json.load(f)

        # Check that access token was updated but refresh token preserved
        self.assertEqual(updated_data["access_token"], "ya29.a0AfB_byNEW_ACCESS_TOKEN")
        self.assertEqual(updated_data["refresh_token"], original_refresh_token)
        self.assertEqual(updated_data["expires_in"], 3600)

        # Most importantly: verify refresh token was NOT overwritten with
        # access token
        self.assertNotEqual(updated_data["refresh_token"], updated_data["access_token"])

    @patch("src.nest.requests.post")
    def test_refresh_oauth_token_failure(self, mock_post):
        """Test OAuth refresh failure handling."""
        # Mock failed refresh response
        mock_response = Mock()
        mock_response.ok = False
        mock_response.status_code = 400
        mock_response.text = (
            '{"error": "invalid_grant", '
            '"error_description": "Token has been expired or '
            'revoked."}'
        )
        mock_post.return_value = mock_response

        # Create a minimal thermostat instance
        thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
        thermostat.access_token_cache_file = self.cache_file_path
        thermostat.client_id = "test_client_id"
        thermostat.client_secret = "test_client_secret"

        # Call the refresh method and expect exception
        with self.assertRaises(Exception) as context:
            thermostat.refresh_oauth_token()

        # Check that the exception contains the status code
        self.assertIn("Failed to refresh token: 400", str(context.exception))

        # Verify the cache file was NOT modified on failure
        with open(self.cache_file_path, "r", encoding="utf-8") as f:
            unchanged_data = json.load(f)

        # Data should be unchanged
        self.assertEqual(unchanged_data, self.initial_token_data)

    @patch("src.nest.requests.post")
    def test_get_device_data_with_invalid_grant_retry(self, mock_post):
        """
        Test get_device_data retries after token refresh on InvalidGrantError.
        """
        # Mock successful refresh response
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {
            "access_token": "ya29.a0AfB_byNEW_REFRESHED_ACCESS_TOKEN",
            "expires_in": 3600,
        }
        mock_post.return_value = mock_response

        # Create a minimal thermostat instance
        thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
        thermostat.access_token_cache_file = self.cache_file_path
        thermostat.client_id = "test_client_id"
        thermostat.client_secret = "test_client_secret"
        thermostat.devices = []

        # Mock thermostat_obj with _client that needs token reload
        mock_tstat_obj = Mock()
        mock_client = Mock()
        mock_client.token = self.initial_token_data
        mock_tstat_obj._client = mock_client

        # First call raises InvalidGrantError, second succeeds
        mock_devices = [{"name": "test_device"}]
        mock_tstat_obj.get_devices.side_effect = [
            oauthlib.oauth2.rfc6749.errors.InvalidGrantError("invalid_grant"),
            mock_devices,
        ]
        thermostat.thermostat_obj = mock_tstat_obj

        # Call get_device_data - should catch error, refresh, and retry
        result = thermostat.get_device_data()

        # Verify refresh was called
        mock_post.assert_called_once()

        # Verify get_devices was called twice (initial + retry)
        self.assertEqual(mock_tstat_obj.get_devices.call_count, 2)

        # Verify token was reloaded into client
        self.assertIsNotNone(mock_client.token)
        self.assertEqual(
            mock_client.token["access_token"],
            "ya29.a0AfB_byNEW_REFRESHED_ACCESS_TOKEN",
        )

        # Verify devices were returned from retry
        self.assertEqual(result, mock_devices)

    def _make_refresh_response(self, status_code: int, body: str) -> Mock:
        """
        Build a mock token refresh response.

        inputs:
            status_code(int): HTTP status code of the response
            body(str): response body text
        returns:
            (Mock): mock requests response
        """
        response = Mock()
        response.ok = status_code == 200
        response.status_code = status_code
        response.text = body
        response.json.side_effect = lambda: json.loads(body)
        return response

    def _make_minimal_thermostat(self, tstat_obj: object) -> nest.ThermostatClass:
        """
        Create a minimal thermostat instance without network access.

        inputs:
            tstat_obj(obj): thermostat client object (mock or nest.Nest)
        returns:
            (ThermostatClass): thermostat instance
        """
        thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
        thermostat.access_token_cache_file = self.cache_file_path
        thermostat.client_id = "test_client_id"
        thermostat.client_secret = "test_client_secret"
        thermostat.devices = []
        thermostat.thermostat_obj = tstat_obj
        return thermostat

    @patch("src.nest.requests.post")
    def test_get_device_data_reauthorizes_when_refresh_token_rejected(
        self, mock_post: Mock
    ) -> None:
        """
        Test re-authorization when the refresh token is expired or revoked.

        The token refresh fails with HTTP 400 invalid_grant, so the client
        is cleared and get_devices() is retried, which makes
        python-google-nest run its re-authorization prompt.
        """
        mock_post.return_value = self._make_refresh_response(
            400, '{"error": "invalid_grant", "error_description": "Bad Request"}'
        )
        mock_tstat_obj = Mock()
        mock_tstat_obj._client = Mock()
        mock_devices = [{"name": "test_device"}]
        mock_tstat_obj.get_devices.side_effect = [
            oauthlib.oauth2.rfc6749.errors.InvalidGrantError("Bad Request"),
            mock_devices,
        ]
        thermostat = self._make_minimal_thermostat(mock_tstat_obj)

        result = thermostat.get_device_data()

        mock_post.assert_called_once()
        self.assertIsNone(mock_tstat_obj._client)
        self.assertEqual(mock_tstat_obj.get_devices.call_count, 2)
        self.assertEqual(result, mock_devices)
        self.assertEqual(nest.ThermostatClass._shared_devices_cache, mock_devices)

    @patch("src.nest.requests.post")
    def test_get_device_data_refresh_failure_not_reauthorized(
        self, mock_post: Mock
    ) -> None:
        """
        Test that other token refresh failures are raised unchanged.

        Server errors, other OAuth errors (e.g. invalid_client) and non-JSON
        error bodies do not mean the refresh token is unusable, so no
        re-authorization is attempted.
        """
        failures = [
            (500, '{"error": "internal_failure"}'),
            (400, '{"error": "invalid_client"}'),
            (400, "Bad Request"),
        ]
        for status_code, body in failures:
            with self.subTest(status_code=status_code, body=body):
                mock_post.return_value = self._make_refresh_response(status_code, body)
                mock_tstat_obj = Mock()
                mock_client = Mock()
                mock_tstat_obj._client = mock_client
                mock_tstat_obj.get_devices.side_effect = (
                    oauthlib.oauth2.rfc6749.errors.InvalidGrantError("Bad Request")
                )
                thermostat = self._make_minimal_thermostat(mock_tstat_obj)

                with self.assertRaises(requests.exceptions.RequestException) as ctx:
                    thermostat.get_device_data()

                self.assertIn(
                    f"Failed to refresh token: {status_code}", str(ctx.exception)
                )
                self.assertIs(mock_tstat_obj._client, mock_client)
                self.assertEqual(mock_tstat_obj.get_devices.call_count, 1)

    @patch("src.nest.requests.post")
    def test_rejected_refresh_token_prompts_with_nest_library(
        self, mock_post: Mock
    ) -> None:
        """
        Test the re-authorization prompt with a real python-google-nest client.

        The cached access token is expired and the refresh token is rejected
        both by the library and by refresh_oauth_token().  The
        reautherize_callback must be called and the new token saved to the
        token cache file.
        """
        expired_token = dict(
            self.initial_token_data, token_type="Bearer", expires_at=time.time() - 60
        )
        with open(self.cache_file_path, "w", encoding="utf-8") as f:
            json.dump(expired_token, f)
        new_token = {
            "access_token": "ya29.a0AfB_byNEW_REAUTHORIZED_ACCESS_TOKEN",
            "refresh_token": "1//040NEW_REAUTHORIZED_REFRESH_TOKEN",
            "token_type": "Bearer",
            "expires_in": 3600,
            "expires_at": time.time() + 3600,
        }
        mock_post.return_value = self._make_refresh_response(
            400, '{"error": "invalid_grant", "error_description": "Bad Request"}'
        )
        api_response = Mock(status_code=200)
        api_response.json.return_value = {"devices": []}

        def fake_request(session: OAuth2Session, *_args, **_kwargs) -> Mock:
            """Mimic oauthlib: an expired access token cannot be used."""
            if session.token.get("expires_at", 0) < time.time():
                raise oauthlib.oauth2.rfc6749.errors.TokenExpiredError()
            return api_response

        def fake_fetch_token(session: OAuth2Session, *_args, **_kwargs) -> dict:
            """Mimic fetch_token(): store and return the new token."""
            session.token = new_token
            return new_token

        callback = Mock(return_value="https://www.google.com?code=test&state=x")
        tstat_obj = nest_lib.Nest(
            client_id="test_client_id",
            client_secret="test_client_secret",
            project_id="test_project_id",
            access_token_cache_file=self.cache_file_path,
            reautherize_callback=callback,
            cache_period=0,
        )
        thermostat = self._make_minimal_thermostat(tstat_obj)

        with patch.object(
            OAuth2Session,
            "refresh_token",
            side_effect=oauthlib.oauth2.rfc6749.errors.InvalidGrantError("Bad Request"),
        ), patch.object(
            OAuth2Session, "fetch_token", autospec=True, side_effect=fake_fetch_token
        ), patch.object(
            OAuth2Session, "request", autospec=True, side_effect=fake_request
        ):
            result = thermostat.get_device_data()

        self.assertEqual(result, [])
        callback.assert_called_once()
        with open(self.cache_file_path, "r", encoding="utf-8") as f:
            self.assertEqual(
                json.load(f)["access_token"],
                "ya29.a0AfB_byNEW_REAUTHORIZED_ACCESS_TOKEN",
            )

    def test_get_device_data_uses_shared_cache_for_second_instance(self):
        """Test that second instance reuses shared cached device data."""
        first_tstat = nest.ThermostatClass.__new__(nest.ThermostatClass)
        first_tstat.cache_period = 600
        first_tstat.devices = []
        first_tstat.thermostat_obj = Mock()
        cached_devices = [{"name": "device-1"}]
        first_tstat.thermostat_obj.get_devices.return_value = cached_devices

        first_result = first_tstat.get_device_data()
        self.assertEqual(first_result, cached_devices)
        self.assertEqual(first_tstat.thermostat_obj.get_devices.call_count, 1)

        second_tstat = nest.ThermostatClass.__new__(nest.ThermostatClass)
        second_tstat.cache_period = 600
        second_tstat.devices = []
        second_tstat.thermostat_obj = Mock()

        second_result = second_tstat.get_device_data()
        self.assertEqual(second_result, cached_devices)
        self.assertEqual(second_tstat.thermostat_obj.get_devices.call_count, 0)

    @patch("src.nest.time.sleep", return_value=None)
    def test_get_device_data_rate_limit_uses_cached_fallback(self, _mock_sleep):
        """Test that 429 errors fall back to shared cache after retries."""
        fallback_devices = [{"name": "cached-device"}]

        with patch.object(
            nest.ThermostatClass, "_shared_devices_cache", fallback_devices
        ), patch.object(nest.ThermostatClass, "_shared_devices_cache_time", 0.0):
            thermostat = nest.ThermostatClass.__new__(nest.ThermostatClass)
            thermostat.cache_period = 600
            thermostat.devices = []
            thermostat.thermostat_obj = Mock()
            thermostat.thermostat_obj.get_devices.side_effect = Exception(
                {
                    "code": 429,
                    "message": "Rate limited for the ListDevices API for the user.",
                    "status": "RESOURCE_EXHAUSTED",
                }
            )

            result = thermostat.get_device_data(force_refresh=True)
            self.assertEqual(result, fallback_devices)
            self.assertEqual(thermostat.thermostat_obj.get_devices.call_count, 3)
            self.assertGreater(nest.ThermostatClass._shared_devices_cache_time, 0)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
