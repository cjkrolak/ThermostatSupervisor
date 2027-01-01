"""
Integration test module for sht31.py.

These tests use the local SHT31 emulator.
"""

# built-in imports
import os
import unittest
from unittest.mock import patch

# third-party imports

# local imports
from src import sht31, sht31_config, site_config, site_settings
from src import utilities as util
from tests import unit_test_common as utc


@unittest.skipIf(
    not utc.ENABLE_SHT31_TESTS,
    utc.SHT31_INTEGRATION_TESTS_DISABLED,
)
class IntegrationTest(utc.IntegrationTest):
    """
    Test functions in sht31.py.
    """

    def setup_common(self) -> None:
        """Isolate live endpoint settings from the shared example fixture."""
        self.enterContext(patch.dict(sht31_config.__dict__))
        self.enterContext(patch.dict(sht31_config.metadata))
        self.enterContext(patch.dict(sht31_config.supported_configs))
        self.enterContext(patch.object(sht31_config, "argv", sht31_config.argv.copy()))

        if site_settings.DEFAULT_SITE_SETTINGS_PATH.exists():
            site_config.load_module_settings(sht31_config.__dict__)
            sht31_config.default_zone = int(sht31_config.get_preferred_zone())
            sht31_config.default_zone_name = sht31_config.metadata[
                sht31_config.default_zone
            ]["zone_name"]
            sht31_config.argv[2] = str(sht31_config.default_zone)
            return

        # Native CI still supplies the pre-INI remote endpoint secret.
        remote_host = os.environ.get("SHT31_REMOTE_IP_ADDRESS_1", "").strip()
        if not remote_host or remote_host == "***":
            self.skipTest(
                "SHT31 integration tests require site.ini or "
                "SHT31_REMOTE_IP_ADDRESS_1"
            )
        sht31_config.metadata.clear()
        sht31_config.metadata.update(
            {
                1: {"zone_name": "remote", "host_name": remote_host},
                sht31_config.UNIT_TEST_ZONE: {
                    "zone_name": "unittest",
                    "host_name": "none",
                },
            }
        )
        sht31_config.supported_configs["zones"] = list(sht31_config.metadata)
        sht31_config.default_zone = 1
        sht31_config.default_zone_name = "remote"
        sht31_config.argv[2] = "1"
        sht31_config.__dict__["_site_settings_loaded"] = True

    def setUpIntTest(self):
        """
        Set up the integration test environment for the SHT31 thermostat.
        This method initializes common setup procedures and prints the test name.
        It also configures the command-line arguments required for the test.
        The command-line arguments include:
            - Module name ("supervise.py")
            - Thermostat type ("sht31")
            - Zone configuration (unit test zone from sht31_config)
            - Poll time in seconds (5)
            - Reconnect time in seconds (12)
            - Tolerance value (2)
            - Thermostat mode ("UNKNOWN_MODE")
            - Number of measurements (6)
        Attributes:
            unit_test_argv (list): List of command-line arguments for the test.
            mod (module): The SHT31 module.
            mod_config (module): The SHT31 configuration module.
        """
        self.setup_common()
        self.print_test_name()

        # argv list must be valid settings
        self.unit_test_argv = [
            "supervise.py",  # module
            "sht31",  # thermostat
            str(sht31_config.UNIT_TEST_ZONE),
            "5",  # poll time in sec
            "12",  # reconnect time in sec
            "2",  # tolerance
            "UNKNOWN_MODE",  # thermostat mode, no target
            "6",  # number of measurements
        ]
        self.mod = sht31
        self.mod_config = sht31_config


@unittest.skipIf(
    not utc.ENABLE_SHT31_TESTS,
    utc.SHT31_INTEGRATION_TESTS_DISABLED,
)
class FunctionalIntegrationTest(IntegrationTest, utc.FunctionalIntegrationTest):
    """
    Test functional performance of sht31.py.
    """

    def setUp(self):
        self.setUpIntTest()
        # test_GetMetaData input parameters
        self.trait_field = None
        self.metadata_field = sht31_config.API_TEMPF_MEAN
        self.metadata_type = float

    def test_print_select_data_from_all_zones(self) -> None:
        """Check all emulated zones without contacting configured devices."""
        with patch.object(
            sht31_config,
            "get_available_zones",
            return_value=[sht31_config.UNIT_TEST_ZONE],
        ):
            super().test_print_select_data_from_all_zones()


@unittest.skipIf(
    not utc.ENABLE_SHT31_TESTS,
    utc.SHT31_INTEGRATION_TESTS_DISABLED,
)
class SuperviseIntegrationTest(IntegrationTest, utc.SuperviseIntegrationTest):
    """
    Test supervise functionality of sht31.py.
    """

    def setUp(self):
        super().setUp()
        self.setUpIntTest()


@unittest.skipIf(
    not utc.ENABLE_SHT31_TESTS,
    utc.SHT31_INTEGRATION_TESTS_DISABLED,
)
class PerformanceIntegrationTest(IntegrationTest, utc.PerformanceIntegrationTest):
    """
    Test performance of sht31.py.
    """

    def setUp(self):
        super().setUp()
        self.setUpIntTest()
        # network timing measurement
        # mean timing = 0.5 sec per measurement plus 0.75 sec overhead
        self.timeout_limit = 6.0 * 0.1 + (sht31_config.MEASUREMENTS * 0.5 + 0.75)

        # temperature and humidity repeatability measurements
        # settings below are tuned short term repeatability assessment
        # assuming sht31_config.measurements = 10
        self.temp_stdev_limit = 0.5  # 1 sigma temp repeatability limit in F
        self.temp_repeatability_measurements = 30  # number of temp msmts.
        self.humidity_stdev_limit = 0.5  # 1 sigma humid repeat. limit %RH
        self.humidity_repeatability_measurements = 30  # number of temp msmts.
        self.poll_interval_sec = 1  # delay between repeatability measurements


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
