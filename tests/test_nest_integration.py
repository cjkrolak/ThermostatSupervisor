"""
Integration test module for nest.py.

This test requires connection to nest thermostat.
"""

# built-in imports
import unittest
from unittest import mock

# third-party imports

# local imports
from src import nest, nest_config
from src import utilities as util
from tests import unit_test_common as utc


class IntegrationTest(utc.IntegrationTest):
    """
    Test functions in nest.py.
    """

    def setUpIntTest(self):
        """Setup common to integration tests."""
        self.setup_common()
        self.print_test_name()

        # argv list must be valid settings
        self.unit_test_argv = [
            "supervise.py",  # module
            "nest",  # thermostat
            "0",  # zone
            "30",  # poll time in sec
            "1000",  # reconnect time in sec
            "2",  # tolerance
            "UNKNOWN_MODE",  # thermostat mode, no target
            "3",  # number of measurements
        ]
        self.mod = nest
        self.mod_config = nest_config


@unittest.skipIf(
    not utc.ENABLE_NEST_TESTS,
    utc.NEST_INTEGRATION_TESTS_DISABLED,
)
class FunctionalIntegrationTest(IntegrationTest, utc.FunctionalIntegrationTest):
    """
    Test functional performance of nest.py.
    """

    def setUp(self):
        super().setUp()
        self.setUpIntTest()
        # test_GetMetaData input parameters
        self.trait_field = "Info"
        self.metadata_field = "customName"
        self.metadata_type = str


@unittest.skipIf(
    not utc.ENABLE_NEST_TESTS,
    utc.NEST_INTEGRATION_TESTS_DISABLED,
)
class SuperviseIntegrationTest(IntegrationTest, utc.SuperviseIntegrationTest):
    """
    Test supervise functionality of nest.py.
    """

    def setUp(self):
        super().setUp()
        self.setUpIntTest()


@unittest.skipIf(
    not utc.ENABLE_NEST_TESTS,
    utc.NEST_INTEGRATION_TESTS_DISABLED,
)
class PerformanceIntegrationTest(IntegrationTest, utc.PerformanceIntegrationTest):
    """
    Test performance of nest.py.
    """

    def setUp(self):
        super().setUp()
        self.setUpIntTest()
        # network timing measurement
        self.timeout_limit = 30
        self.timing_measurements = 30
        self.Thermostat, self.Zone = self.setup_thermostat_zone()
        self.timing_func = self.Zone.refresh_zone_info  # type: ignore[attr-defined]

        # temperature and humidity repeatability measurements
        # temperature and humidity data are int values
        # settings below are tuned for 12 minutes, 4 measurements per minute.
        self.temp_stdev_limit = 2.0  # 1 sigma temp repeatability limit in F
        self.temp_repeatability_measurements = 48  # number of temp msmts.
        self.humidity_stdev_limit = 2.0  # 1 sigma humid repeat. limit %RH
        self.humidity_repeatability_measurements = 48  # number of temp msmts.
        self.poll_interval_sec = (
            nest_config.cache_period_sec + 0.5
        )  # delay between repeatability measurements


class PerformanceSetupUnitTest(unittest.TestCase):
    """Verify Nest timing is bound to the initialized zone."""

    def test_timing_function_uses_initialized_zone(self) -> None:
        """Create the timing callback only after the zone exists."""
        case = PerformanceIntegrationTest("test_network_timing")
        zone = mock.Mock()
        thermostat = mock.Mock()
        with (
            mock.patch.object(IntegrationTest, "setUp"),
            mock.patch.object(case, "setUpIntTest"),
            mock.patch.object(
                case, "setup_thermostat_zone", return_value=(thermostat, zone)
            ),
        ):
            case.setUp()
        self.assertIs(case.Zone, zone)
        self.assertIs(case.timing_func, zone.refresh_zone_info)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
