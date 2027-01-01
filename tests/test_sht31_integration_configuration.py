"""Regression tests for live SHT31 integration endpoint configuration."""

# built-in imports
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

# third-party imports

# local imports
from src import sht31, sht31_config, site_settings
from src import thermostat_api as api
from src import utilities as util
from tests import test_sht31_integration as integration
from tests import unit_test_common as utc


class Sht31IntegrationConfigurationTest(utc.UnitTest):
    """Keep live integration requests independent of example device addresses."""

    def setUp(self) -> None:
        """Load example fixtures and intercept all outgoing HTTP requests."""
        super().setUp()
        # enterContext registers cleanup even if test setup fails.
        directory = self.enterContext(
            tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        )
        self.site_path = Path(directory) / "site.ini"
        self.enterContext(
            patch.object(site_settings, "DEFAULT_SITE_SETTINGS_PATH", self.site_path)
        )
        self.enterContext(
            patch.dict(os.environ, {"SHT31_REMOTE_IP_ADDRESS_1": "sensor.test"})
        )
        self.enterContext(patch.object(api, "uip", api.uip))
        self.enterContext(patch.object(utc.IntegrationTest, "Thermostat", None))
        self.enterContext(patch.object(utc.IntegrationTest, "Zone", None))
        self.enterContext(patch.object(util, "unit_test_mode", True))
        self.enterContext(patch.object(util, "log_msg", Mock()))
        self.enterContext(patch("src.thermostat_common.time.sleep"))
        self.enterContext(
            patch.object(util, "is_host_on_local_net", return_value=(False, None))
        )
        self.http_get = self.enterContext(
            patch.object(sht31.requests, "get", side_effect=self.sensor_response)
        )
        self.expected_endpoint = ("sensor.test", 5000)

    def sensor_response(self, url: str, **_kwargs: object) -> Mock:
        """Reject example hosts while returning deterministic sensor readings."""
        endpoint = urlsplit(url)
        self.assertEqual((endpoint.hostname, endpoint.port), self.expected_endpoint)
        self.assertEqual(endpoint.path, "/unit")
        response = Mock(status_code=200, text="")
        response.json.return_value = {
            sht31_config.API_MEASUREMENT_CNT: 10,
            sht31_config.API_TEMPF_MEAN: 72.5,
            sht31_config.API_HUMIDITY_MEAN: 50.0,
            sht31_config.API_RSSI_MEAN: -45.0,
        }
        return response

    def run_integration_case(self, case_class: type, method: str) -> None:
        """Exercise an inherited test even when physical test opt-ins are off."""
        metadata = deepcopy(sht31_config.metadata)
        default_zone = sht31_config.default_zone
        zones = sht31_config.supported_configs["zones"].copy()
        case = case_class(method)
        try:
            case.setUp()
            getattr(case, method)()
        finally:
            case.doCleanups()
        self.assertEqual(sht31_config.metadata, metadata)
        self.assertEqual(sht31_config.default_zone, default_zone)
        self.assertEqual(sht31_config.supported_configs["zones"], zones)
        self.http_get.assert_called()

    def test_legacy_ci_endpoint_for_inherited_tests(self) -> None:
        """Checkout, all-zone display and supervision use CI's endpoint secret."""
        cases = (
            (integration.FunctionalIntegrationTest, "test_a_thermostat_basic_checkout"),
            (
                integration.FunctionalIntegrationTest,
                "test_print_select_data_from_all_zones",
            ),
            (integration.SuperviseIntegrationTest, "test_supervise"),
        )
        for case_class, method in cases:
            with self.subTest(method=method):
                self.http_get.reset_mock()
                self.run_integration_case(case_class, method)

    def test_site_ini_takes_precedence_over_ci_endpoint(self) -> None:
        """Sparse INI zone IDs and custom ports survive shared fixture reloads."""
        self.site_path.write_text(
            "[sht31]\n[sht31.zone.7]\nzone_name=Configured sensor\n"
            "host_name=configured-sensor.test\nport=8123\nprotocol=http\n",
            encoding="utf-8",
        )
        self.expected_endpoint = ("configured-sensor.test", 8123)
        self.run_integration_case(
            integration.SuperviseIntegrationTest, "test_supervise"
        )
        self.run_integration_case(
            integration.FunctionalIntegrationTest,
            "test_print_select_data_from_all_zones",
        )

    def test_missing_endpoint_never_uses_example_addresses(self) -> None:
        """Missing or masked endpoint inputs skip without a network request."""
        for value in ("", "   ", "***"):
            with self.subTest(value=value), patch.dict(
                os.environ, {"SHT31_REMOTE_IP_ADDRESS_1": value}
            ):
                case = integration.FunctionalIntegrationTest()
                try:
                    with self.assertRaisesRegex(unittest.SkipTest, "require site.ini"):
                        case.setUp()
                finally:
                    case.doCleanups()
        self.http_get.assert_not_called()

    def test_invalid_site_ini_does_not_fall_back_to_ci_endpoint(self) -> None:
        """Malformed explicit configuration fails rather than selecting a host."""
        self.site_path.write_text("[sht31]\n", encoding="utf-8")
        case = integration.FunctionalIntegrationTest()
        try:
            with self.assertRaisesRegex(ValueError, "requires at least one"):
                case.setUp()
        finally:
            case.doCleanups()
        self.http_get.assert_not_called()


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
