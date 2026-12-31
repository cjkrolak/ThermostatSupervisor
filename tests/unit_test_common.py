"""
Common functions used in multiple unit tests.
"""

# built-in imports
import argparse
import os
import pprint
import sys
import threading
import time
import unittest
from datetime import datetime
from io import TextIOWrapper
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

# third-party imports
from str2bool import str2bool

# local imports
from src import emulator_config
from src import environment as env
from src import honeywell_config
from src import supervise as sup
from src import thermostat_api as api
from src import thermostat_common as tc
from src import utilities as util


def integration_tests_enabled(variable: str, default: str = "false") -> bool:
    """Read an integration test flag, using its default when absent."""
    value = env.get_env_variable(variable, default=default)["value"]
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


HONEYWELL_INTEGRATION_TESTS_DISABLED = "Honeywell integration tests are disabled"
KUMOCLOUD_INTEGRATION_TESTS_DISABLED = "KumoCloud integration tests are disabled"
KUMOLOCAL_INTEGRATION_TESTS_DISABLED = "Kumo Local integration tests are disabled"
MMM_INTEGRATION_TESTS_DISABLED = "3M50 integration tests are disabled"
SHT31_INTEGRATION_TESTS_DISABLED = "SHT31 integration tests are disabled"
BLINK_INTEGRATION_TESTS_DISABLED = "Blink integration tests are disabled"
NEST_INTEGRATION_TESTS_DISABLED = "Nest integration tests are disabled"


# enable modes
ENABLE_FUNCTIONAL_INTEGRATION_TESTS = integration_tests_enabled(
    "ENABLE_FUNCTIONAL_INTEGRATION_TESTS", "true"
)
ENABLE_PERFORMANCE_INTEGRATION_TESTS = integration_tests_enabled(
    "ENABLE_PERFORMANCE_INTEGRATION_TESTS"
)
ENABLE_SUPERVISE_INTEGRATION_TESTS = integration_tests_enabled(
    "ENABLE_SUPERVISE_INTEGRATION_TESTS", "true"
)
ENABLE_FLASK_INTEGRATION_TESTS = integration_tests_enabled(
    "ENABLE_FLASK_INTEGRATION_TESTS", "true"
)
ENABLE_HONEYWELL_TESTS = integration_tests_enabled("ENABLE_HONEYWELL_TESTS")
ENABLE_KUMOLOCAL_TESTS = integration_tests_enabled("ENABLE_KUMOLOCAL_TESTS")
ENABLE_KUMOCLOUD_TESTS = integration_tests_enabled("ENABLE_KUMOCLOUD_TESTS")
ENABLE_MMM_TESTS = integration_tests_enabled("ENABLE_MMM_TESTS")
ENABLE_SHT31_UNIT_TESTS = True  # unit tests use mocks, no hardware required
ENABLE_SHT31_TESTS = integration_tests_enabled("ENABLE_SHT31_TESTS")
ENABLE_BLINK_TESTS = integration_tests_enabled("ENABLE_BLINK_TESTS")
ENABLE_NEST_TESTS = integration_tests_enabled("ENABLE_NEST_TESTS")

# generic argv list for unit testing
unit_test_emulator = emulator_config.argv

unit_test_sht31 = [
    "supervise.py",  # module
    "sht31",  # thermostat
    ["99", "1"][env.is_azure_environment()],  # zone
    "19",  # poll time in sec
    "359",  # reconnect time in sec
    "3",  # tolerance
    "OFF_MODE",  # thermostat mode
    "2",  # number of measurements
]

unit_test_honeywell = honeywell_config.argv

unit_test_argv = unit_test_emulator
unit_test_argv_file = ".//tests//unit_test_argv.txt"


class TestMetricsTracker:
    """Tracks and reports cumulative test metrics during test suite execution."""

    def __init__(self):
        """Initialize the test metrics tracker."""
        self.suite_start_time = None
        self.previous_test_name = None
        self.previous_test_start_time = None
        self.total_tests_completed = 0
        self.total_tests_passed = 0
        self.total_tests_failed = 0
        self.failed_tests = []
        self.central_tz = ZoneInfo("US/Central")

    def start_suite(self):
        """Mark the start of the test suite."""
        self.suite_start_time = time.time()

    def start_test(self, _test_name):
        """Mark the start of a test."""
        if self.suite_start_time is None:
            self.start_suite()
        self.previous_test_start_time = time.time()

    def complete_test(self, test_name, test_passed, error_message=None):
        """
        Complete a test and update metrics.

        Args:
            test_name (str): Name of the completed test
            test_passed (bool): Whether the test passed
            error_message (str): Error message if test failed
        """
        self.total_tests_completed += 1
        if test_passed:
            self.total_tests_passed += 1
        else:
            self.total_tests_failed += 1
            self.failed_tests.append(
                {"name": test_name, "error": error_message or "Test failed"}
            )

        # Print metrics after each test completion
        self.print_test_metrics(test_name)
        self.previous_test_name = test_name

    def print_test_metrics(self, _current_test_name):
        """Print cumulative test metrics and previous test information."""
        if self.suite_start_time is None:
            return

        # Calculate elapsed time for entire suite
        suite_elapsed_seconds = time.time() - self.suite_start_time
        suite_elapsed_minutes = suite_elapsed_seconds / 60.0

        # Get Central US timestamp
        central_time = datetime.now(self.central_tz)
        timestamp_str = central_time.strftime("%Y-%m-%d %H:%M:%S %Z")

        # Print cumulative metrics in one row
        print(
            f"\n{timestamp_str} | Suite: {suite_elapsed_minutes:.1f}min | "
            f"Completed: {self.total_tests_completed} | "
            f"Passed: {self.total_tests_passed} | "
            f"Failed: {self.total_tests_failed}"
        )

        # Print previous test info if available
        if (
            self.previous_test_name is not None
            and self.previous_test_start_time is not None
        ):
            prev_test_elapsed = time.time() - self.previous_test_start_time
            print(
                f"Previous test: {self.previous_test_name} | "
                f"Time: {prev_test_elapsed:.3f}s"
            )

        # Print failing tests if any
        if self.failed_tests:
            print(f"Failed tests ({len(self.failed_tests)}):")
            for failed_test in self.failed_tests:
                print(f"  - {failed_test['name']}: {failed_test['error']}")

        print("-" * 80)


# Global test metrics tracker instance
_test_metrics_tracker = TestMetricsTracker()

# Thread-local storage for runner metrics flag to avoid race conditions
_thread_locals = threading.local()


class PatchMeta(type):
    """A metaclass to patch all inherited classes."""

    def __init__(cls, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # mock argv to prevent azure runtime args from polluting test.
        patch.object(*cls.patch_args)(  # type: ignore[attr-defined]
            cls
        )  # noqa e501, pylint:disable=undefined-variable


class UnitTest(unittest.TestCase, metaclass=PatchMeta):
    """Extensions to unit test framework."""

    # mock argv to prevent unit test runtime arguments from polluting tests
    # that use argv parameters.  Azure pipelines is susceptible to this issue.
    __metaclass__ = PatchMeta
    patch_args = (sys, "argv", [os.path.realpath(__file__)])

    mod: Any = None  # imported module
    mod_config: Any = None  # module config
    thermostat_type: Any = None  # thermostat type
    zone_number: Any = None  # zone number
    Thermostat: Any = None  # thermostat instance
    Zone: Any = None  # zone instance
    uip: Any = None  # user inputs instance

    original_thermostat_config: Any = None
    user_inputs_backup = None
    is_off_mode_bckup = None

    def setUp(self):
        """Default setup method."""
        self.print_test_name()
        # Start tracking this test
        _test_metrics_tracker.start_test(self.id())
        # Only set unit_test_argv if not already populated by a subclass
        # (e.g., IntegrationTest.setUpIntTest()).
        # Empty list [] is treated as "not set" since class variable default
        # is [].
        if not hasattr(self, "unit_test_argv") or not self.unit_test_argv:
            self.unit_test_argv = unit_test_argv
        self.thermostat_type = self.unit_test_argv[1]
        self.zone_number = self.unit_test_argv[2]
        util.unit_test_mode = True
        example = Path(__file__).resolve().parent.parent / "site.ini.example"
        for config_module in api.config_modules:
            if config_module.ALIAS != "site":
                api.site_config.load_module_settings(config_module.__dict__, example)

    def tearDown(self):
        """Default teardown method."""
        # Capture test result before printing
        test_passed = self._get_test_result()
        error_message = self._get_error_message() if not test_passed else None

        self.print_test_result()

        # Complete test tracking only if not using runner metrics
        use_runner = getattr(_thread_locals, "use_runner_metrics", False)
        if not use_runner:
            _test_metrics_tracker.complete_test(self.id(), test_passed, error_message)

    def setup_thermostat_zone(self) -> tuple[Any, Any]:
        """
        Create a Thermostat and Zone instance for unit testing if needed.

        This function is called at the beginning of integration tests.
        """
        # parse runtime arguments
        api.uip = api.UserInputs(self.unit_test_argv)

        # create new Thermostat and Zone instances
        if not isinstance(
            self.Thermostat, self.mod.ThermostatClass
        ) or not isinstance(self.Zone, self.mod.ThermostatZone):
            util.log_msg.debug = True  # type: ignore[attr-defined]
            thermostat_type = api.uip.get_user_inputs(
                api.uip.zone_name, api.input_flds.thermostat_type
            )
            zone_number = api.uip.get_user_inputs(
                api.uip.zone_name, api.input_flds.zone
            )

            # create class instances
            self.Thermostat, self.Zone = tc.create_thermostat_instance(
                thermostat_type,
                zone_number,
                self.mod.ThermostatClass,  # type: ignore[attr-defined]
                self.mod.ThermostatZone,  # type: ignore[attr-defined]
            )

        # update runtime parameters
        if hasattr(self, "Zone") and self.Zone is not None:
            self.Zone.update_runtime_parameters()

        # return the instances
        return self.Thermostat, self.Zone

    def setup_mock_thermostat_zone(self):
        """Setup mock thermostat settings."""
        # Save original thermostat configuration
        self.original_thermostat_config = None
        if self.thermostat_type in api.thermostats:
            self.original_thermostat_config = api.thermostats[
                self.thermostat_type
            ].copy()

        api.thermostats[self.thermostat_type] = {  # dummy unit test thermostat
            "required_env_variables": {
                "GMAIL_USERNAME": None,
                "GMAIL_PASSWORD": None,
            },
        }
        self.user_inputs_backup = getattr(api.uip, "user_inputs", None)
        # parse runtime arguments
        api.uip = api.UserInputs(self.unit_test_argv)

        self.Thermostat = tc.ThermostatCommon()
        self.Zone = tc.ThermostatCommonZone()
        self.Zone.update_runtime_parameters()
        self.Zone.current_mode = self.Zone.OFF_MODE
        self.is_off_mode_bckup = self.Zone.is_off_mode
        self.Zone.is_off_mode = lambda *_, **__: 1

    def teardown_mock_thermostat_zone(self):
        """Tear down the mock thermostat settings."""
        # Restore original thermostat configuration instead of deleting
        if (
            hasattr(self, "original_thermostat_config")
            and self.original_thermostat_config is not None
        ):
            api.thermostats[self.thermostat_type] = self.original_thermostat_config
        api.uip.user_inputs = self.user_inputs_backup  # type: ignore[assignment]
        self.Zone.is_off_mode = self.is_off_mode_bckup  # type: ignore[attr-defined]

    def print_test_result(self):
        """Print unit test result to console."""
        if hasattr(self, "_outcome") and hasattr(getattr(self, "_outcome"), "errors"):
            # These two methods have no side effects
            result = self.defaultTestResult()
            # Python 3.4 - 3.10
            getattr(self, "_feedErrorsToResult")(  # type: ignore[attr-defined]
                result, getattr(getattr(self, "_outcome"), "errors")
            )
        elif hasattr(self, "_outcome") and hasattr(getattr(self, "_outcome"), "result"):
            # These two methods have no side effects
            # Python 3.11
            result = getattr(
                getattr(self, "_outcome"), "result"
            )  # type: ignore[attr-defined]
        else:  # Python 3.2 - 3.3 or 3.0 - 3.1 and 2.7
            raise OSError("this code is designed to work on Python 3.4+")
        error = self.list2reason(result.errors)
        failure = self.list2reason(result.failures)
        result_ok = not error and not failure

        # Demo:   report short info immediately (not important)
        if not result_ok:
            typ, text = ("ERROR", error) if error else ("FAIL", failure)
            # type: ignore[union-attr]
            if text:
                msg = [x for x in text.split("\n")[1:] if not x.startswith(" ")][0]
                print(f"\n{typ}: {self.id()}\n     {msg}")

    def list2reason(self, exc_list):
        """Parse reason from list."""
        if exc_list and exc_list[-1][0] is self:
            return exc_list[-1][1]
        else:
            return None

    def print_test_name(self):
        """Print out the unit test name to the console."""
        print("\n")
        print("-" * 60)
        print(f"testing '{self.id()}'")  # util.get_function_name(2))
        print("-" * 60)

    def _get_test_result(self):
        """
        Get the test result (pass/fail) for the current test.

        Returns:
            bool: True if test passed, False otherwise
        """
        try:
            # type: ignore[attr-defined]  # Python 3.4 - 3.10
            if hasattr(self, "_outcome") and hasattr(
                getattr(self, "_outcome"), "errors"
            ):
                result = self.defaultTestResult()
                # type: ignore[attr-defined]
                getattr(self, "_feedErrorsToResult")(
                    result, getattr(getattr(self, "_outcome"), "errors")
                )
            # type: ignore[attr-defined]  # python 3.11
            elif hasattr(self, "_outcome") and hasattr(
                getattr(self, "_outcome"), "result"
            ):
                result = getattr(getattr(self, "_outcome"), "result")
            else:  # Python 3.2 - 3.3 or 3.0 - 3.1 and 2.7
                return True  # Assume pass if we can't determine

            error = self.list2reason(result.errors)
            failure = self.list2reason(result.failures)
            return not (error or failure)
        except AttributeError:
            # If we can't determine result, assume pass
            return True

    def _get_error_message(self):
        """
        Get error message for the current test if it failed.

        Returns:
            str: Error message or None if test passed
        """
        try:
            # type: ignore[attr-defined]  # Python 3.4 - 3.10
            if hasattr(self, "_outcome") and hasattr(
                getattr(self, "_outcome"), "errors"
            ):
                result = self.defaultTestResult()
                # type: ignore[attr-defined]
                getattr(self, "_feedErrorsToResult")(
                    result, getattr(getattr(self, "_outcome"), "errors")
                )
            # type: ignore[attr-defined]  # python 3.11
            elif hasattr(self, "_outcome") and hasattr(
                getattr(self, "_outcome"), "result"
            ):
                result = getattr(getattr(self, "_outcome"), "result")
            else:  # Python 3.2 - 3.3 or 3.0 - 3.1 and 2.7
                return None

            error = self.list2reason(result.errors)
            failure = self.list2reason(result.failures)

            if error:
                return f"ERROR: {error}"
            elif failure:
                return f"FAIL: {failure}"
            else:
                return None
        except AttributeError:
            return None

    def _truncate_sys_modules(self, max_chars=500):
        """
        Create truncated string representation of sys.modules.

        Args:
            max_chars (int): Maximum number of characters to include

        Returns:
            str: Truncated representation with metadata
        """
        full_repr = str(sys.modules)
        full_length = len(full_repr)

        if full_length <= max_chars:
            return full_repr

        truncated = full_repr[:max_chars]
        return (
            f"{truncated}... [OUTPUT TRUNCATED: showing {max_chars} of "
            f"{full_length} characters]"
        )

    def assertModuleIn(self, module_name, msg=None):
        """
        Assert that a module is in sys.modules.

        This method avoids printing the entire sys.modules dict on failure.

        Args:
            module_name (str): Name of the module to check
            msg (str): Optional custom message
        """
        if module_name not in sys.modules:
            truncated_modules = self._truncate_sys_modules()
            error_msg = (
                f"'{module_name}' not found in sys.modules. "
                f"Available modules (truncated): {truncated_modules}"
            )
            if msg:
                error_msg = f"{msg}\n{error_msg}"
            self.fail(error_msg)

    def assertModuleNotIn(self, module_name, msg=None):
        """
        Assert that a module is NOT in sys.modules.

        This method avoids printing the entire sys.modules dict on failure.

        Args:
            module_name (str): Name of the module to check
            msg (str): Optional custom message
        """
        if module_name in sys.modules:
            truncated_modules = self._truncate_sys_modules()
            error_msg = (
                f"'{module_name}' unexpectedly found in sys.modules. "
                f"All modules (truncated): {truncated_modules}"
            )
            if msg:
                error_msg = f"{msg}\n{error_msg}"
            self.fail(error_msg)


class IntegrationTest(UnitTest):
    """Common integration test framework."""

    Thermostat = None  # Thermostat object instance
    Zone = None  # Zone object instance
    mod = None  # module object
    mod_config = None  # config object
    unit_test_argv = []  # populated during setup
    timeout_limit = 30  # 6 sigma timing upper limit in sec.
    timing_measurements = 10  # number of timing measurements.
    timing_func = None  # function used for timing measurement.
    temp_stdev_limit = 1  # 1 sigma temp repeatability limit in F
    temp_repeatability_measurements = 10  # number of temp msmts.
    humidity_stdev_limit = 1  # 1 sigma humid repeatability limit %RH
    humidity_repeatability_measurements = 10  # number of humid msmts.
    poll_interval_sec = 0  # delay between repeat measurements

    def setUp(self):
        """Setup method for integration tests."""
        self.setUpIntTest()  # must be called before setUp()
        super().setUp()
        self.setup_common()
        self.Thermostat, self.Zone = self.setup_thermostat_zone()

    def setUpIntTest(self):
        """Test attributes specific to integration tests."""

    def setup_common(self):
        """Test attributes common to all integration tests."""


@unittest.skipIf(
    not ENABLE_FUNCTIONAL_INTEGRATION_TESTS, "functional integration tests are disabled"
)
class FunctionalIntegrationTest(IntegrationTest):
    """Functional integration tests."""

    metadata_field = None  # thermostat-specific
    metadata_type = str  # thermostat-specific
    trait_field = None  # thermostat-specific

    def test_a_thermostat_basic_checkout(self):
        """
        Verify thermostat_basic_checkout on target thermostat.

        This test also creates the class instances so it should be run
        first in the integration test sequence.
        """
        api.uip = api.UserInputs(self.unit_test_argv)

        IntegrationTest.Thermostat, IntegrationTest.Zone = tc.thermostat_basic_checkout(
            api.uip.get_user_inputs(api.uip.zone_name, api.input_flds.thermostat_type),
            api.uip.get_user_inputs(api.uip.zone_name, api.input_flds.zone),
            self.mod.ThermostatClass,  # type: ignore[attr-defined]
            self.mod.ThermostatZone,  # type: ignore[attr-defined]
        )

    def test_print_select_data_from_all_zones(self):
        """
        Verify print_select_data_from_all_zones on target thermostat.
        """
        api.uip = api.UserInputs(self.unit_test_argv)

        (
            IntegrationTest.Thermostat,
            IntegrationTest.Zone,
        ) = tc.print_select_data_from_all_zones(
            api.uip.get_user_inputs(api.uip.zone_name, api.input_flds.thermostat_type),
            self.mod_config.get_available_zones(),  # type: ignore[attr-defined]
            self.mod.ThermostatClass,  # type: ignore[attr-defined]
            self.mod.ThermostatZone,  # type: ignore[attr-defined]
            display_wifi=True,
            display_battery=True,
        )

    def _test_status_display(self, test_cases, display_func):
        """Helper function to verify status display functions."""
        for test_case in test_cases:
            print(f"test case={test_case}")
            result = display_func(test_case[0])
            self.assertEqual(
                result,
                test_case[1],
                f"test case={test_case[0]}, "
                f"expected={test_case[1]}, actual={result}",
            )

    def test_get_wifi_status_display(self):
        """
        Verify get_wifi_status_display on target thermostat.
        """
        test_cases = [
            (True, "ok"),
            (False, "weak"),
            (None, "unknown"),
            (util.BOGUS_BOOL, "weak"),  # same as False
            ("bad string", "unknown"),
        ]
        self._test_status_display(test_cases, tc.get_wifi_status_display)

    def test_get_battery_status_display(self):
        """
        Verify get_battery_status_display on target thermostat.
        """
        test_cases = [
            (True, "ok"),
            (False, "bad"),
            (None, "unknown"),
            (util.BOGUS_BOOL, "bad"),  # same as False
            ("bad string", "unknown"),
        ]
        self._test_status_display(test_cases, tc.get_battery_status_display)

    def test_report_heating_parameters(self):
        """
        Verify report_heating_parameters().
        """
        # setup class instances
        self.Thermostat, self.Zone = self.setup_thermostat_zone()

        # type: ignore[attr-defined]
        for test_case in self.mod_config.supported_configs["modes"]:
            print("-" * 80)
            print(f"test_case='{test_case}'")
            with patch.object(
                self.Zone,
                "get_system_switch_position",  # noqa e501, pylint:disable=undefined-variable
                # type: ignore[attr-defined]
                return_value=self.Zone.system_switch_position[test_case],
            ):
                # type: ignore[attr-defined]
                self.Zone.report_heating_parameters(
                    # type: ignore[attr-defined]
                    self.Zone.system_switch_position[test_case]
                )
            print("-" * 80)

    def _test_get_metadata(self, trait=None, parameter=None):
        """
        Helper function to verify get_metadata().
        """
        # setup class instances
        self.Thermostat, self.Zone = self.setup_thermostat_zone()

        expected_return_type = dict if parameter is None else self.metadata_type
        # type: ignore[attr-defined]
        metadata = self.Thermostat.get_metadata(
            # type: ignore[attr-defined]
            zone=self.Thermostat.zone_name,
            trait=trait,
            parameter=parameter,
        )
        self.assertIsInstance(
            metadata,
            expected_return_type,
            f"parameter='{parameter}', metadata is type '{type(metadata)}', "
            f"expected type '{expected_return_type}'",
        )
        return metadata

    def test_get_all_meta_data(self):
        """
        Verify get_all_metadata().
        """
        metadata = self._test_get_metadata()
        self.assertIsInstance(
            metadata,
            dict,
            f"metadata is type '{type(metadata)}', expected type '{dict}'",
        )

    def test_get_meta_data(self):
        """
        Verify get_metadata().
        """
        # test None case
        self._test_get_metadata()

        # test parameter case
        metadata = self._test_get_metadata(
            trait=self.trait_field, parameter=self.metadata_field
        )
        self.assertIsInstance(
            metadata,
            self.metadata_type,
            f"parameter='{self.metadata_field}', value={metadata}, metadata is type "
            f"'{type(metadata)}', expected type '{self.metadata_type}'",
        )


@unittest.skipIf(
    not ENABLE_SUPERVISE_INTEGRATION_TESTS, "supervise integration test is disabled"
)
class SuperviseIntegrationTest(IntegrationTest):
    """Supervise integration tests common to all thermostat types."""

    def test_supervise(self):
        """
        Verify supervisor loop on target thermostat.
        """
        # setup class instances
        self.Thermostat, self.Zone = self.setup_thermostat_zone()

        return_status = sup.exec_supervise(debug=True, argv_list=self.unit_test_argv)
        self.assertTrue(return_status, f"return status={return_status}, expected True")


@unittest.skipIf(
    not ENABLE_PERFORMANCE_INTEGRATION_TESTS,
    "performance integration tests are disabled",
)
class PerformanceIntegrationTest(IntegrationTest):
    """Performance integration tests common to all thermostat types."""

    def test_network_timing(self):
        """
        Verify network timing..
        """
        # setup class instances
        self.Thermostat, self.Zone = self.setup_thermostat_zone()

        # measure thermostat response time
        measurements = self.timing_measurements
        print(
            # type: ignore[attr-defined]
            f"{self.Zone.thermostat_type} Thermostat zone "
            # type: ignore[attr-defined]
            f"{self.Zone.zone_name} response times for {measurements} "
            f"measurements..."
        )
        # type: ignore[attr-defined]
        meas_data = self.Zone.measure_thermostat_repeatability(
            measurements, func=self.timing_func, measure_response_time=True
        )
        print("network timing stats (sec)")
        ppp = pprint.PrettyPrinter(indent=4)
        ppp.pprint(meas_data)

        # fail test if any measurement fails the limit.
        self.assertLessEqual(
            meas_data["max"],
            self.timeout_limit,
            f"max value observed ({meas_data['max']}) is greater than timeout"
            f" setting ({self.timeout_limit})",
        )

        # fail test if thermostat timing margin is poor vs. 6 sigma value
        self.assertLessEqual(
            meas_data["6sigma_upper"],
            self.timeout_limit,
            f"6 sigma timing margin ({meas_data['6sigma_upper']}) is greater "
            f"than timeout setting ({self.timeout_limit})",
        )

    def test_temperature_repeatability(self):
        """
        Verify temperature repeatability.
        """
        # setup class instances
        self.Thermostat, self.Zone = self.setup_thermostat_zone()

        # measure thermostat temp repeatability
        measurements = self.temp_repeatability_measurements
        print(
            # type: ignore[attr-defined]
            f"{self.Zone.thermostat_type} Thermostat zone "
            # type: ignore[attr-defined]
            f"{self.Zone.zone_name} temperature repeatability for "
            f"{measurements} measurements with {self.poll_interval_sec} "
            f"sec delay between each measurement..."
        )
        # type: ignore[attr-defined]
        meas_data = self.Zone.measure_thermostat_repeatability(
            measurements, self.poll_interval_sec
        )
        print("temperature repeatability stats (°F)")
        ppp = pprint.PrettyPrinter(indent=4)
        ppp.pprint(meas_data)

        # fail test if thermostat temp repeatability is poor
        act_val = meas_data["stdev"]
        self.assertLessEqual(
            act_val,
            self.temp_stdev_limit,
            f"temperature stdev ({act_val}) is greater than temp repeatability"
            f" limit ({self.temp_stdev_limit})",
        )

    def test_humidity_repeatability(self):
        """
        Verify humidity repeatability.
        """
        # setup class instances
        self.Thermostat, self.Zone = self.setup_thermostat_zone()

        # check for humidity support
        if not self.Zone.get_is_humidity_supported():  # type: ignore[attr-defined]
            print("humidity not supported on this thermostat, exiting")
            return

        # measure thermostat humidity repeatability
        measurements = self.temp_repeatability_measurements
        print(
            # type: ignore[attr-defined]
            f"{self.Zone.thermostat_type} Thermostat zone "
            # type: ignore[attr-defined]
            f"{self.Zone.zone_name} humidity repeatability for "
            f"{measurements} measurements with {self.poll_interval_sec} "
            f"sec delay betweeen each measurement..."
        )
        # type: ignore[attr-defined]
        meas_data = self.Zone.measure_thermostat_repeatability(
            # type: ignore[attr-defined]
            measurements,
            self.poll_interval_sec,
            self.Zone.get_display_humidity,
        )
        print("humidity repeatability stats (%RH)")
        ppp = pprint.PrettyPrinter(indent=4)
        ppp.pprint(meas_data)

        # fail test if thermostat humidity repeatability is poor
        act_val = meas_data["stdev"]
        self.assertLessEqual(
            act_val,
            self.humidity_stdev_limit,
            f"humidity stdev ({act_val}) is greater than humidity "
            f"repeatability limit ({self.humidity_stdev_limit})",
        )


class RuntimeParameterTest(UnitTest):
    """Runtime parameter tests."""

    uip = None
    mod = None
    test_fields = []  # placeholder, will be populated by child classes
    test_fields_with_file = None  # placeholder, will be populated by child
    parent_key = util.default_parent_key  # will be updated during inheritance.

    def setUp(self):
        self.print_test_name()
        util.log_msg.file_name = "unit_test.txt"  # type: ignore[attr-defined]
        self.initialize_user_inputs()

    def tearDown(self):
        self.print_test_result()

    def get_test_list(self, test_fields):
        """
        Return the test list with string elements.

        inputs:
            test_fields(list of tuples): test field mapping.
        returns:
            (list): list of test fields."""
        test_list = []
        for k, _ in test_fields:
            test_list.append(k)
        return test_list

    def get_expected_vals_dict(self, parent_key):
        """
        Return the expected values dictionary.

        inputs:
            parent_key(str, int): parent key for dict.
        """
        expected_values = {}
        expected_values[parent_key] = {}
        # element 0 (script) is omitted from expected_values dict.
        for x in range(1, len(self.test_fields)):
            expected_values[parent_key][self.test_fields[x][1]] = self.test_fields[x][0]
        return expected_values

    def get_named_list(self, test_fields, flag):
        """
        Return the named parameter list.

        inputs:
            test_fields(list of tuples): test field mapping.
            flag(str): flag.
        returns:
            (list): named parameter list
        """
        test_list_named_flag = []
        # script placeholder for 0 element
        test_list_named_flag.append(test_fields[0][1])

        # element 0 (script) is omitted from expected_values dict.
        for field in range(1, len(test_fields)):
            test_list_named_flag.append(
                self.uip.get_user_inputs(
                    list(self.uip.user_inputs.keys())[0], test_fields[field][1], flag
                )
                + "="
                + str(test_fields[field][0])
            )
        return test_list_named_flag

    def parse_user_inputs_dict(self, key):
        """
        Parse the user_inputs_dict into list matching
        order of test_list.

        inputs:
            key(str): key within user_inputs to parse.
        returns:
            (list) of actual values.
        """
        actual_values = []
        for _, test_field in enumerate(self.test_fields):
            actual_values.append(
                self.uip.get_user_inputs(
                    list(self.uip.user_inputs.keys())[0], key, test_field[1]
                )
            )
        return actual_values

    def verify_parsed_values(self, parent_key=None):
        """
        Verify values were parsed correctly by comparing to expected values.

        inputs:
            parent_key(str, int): parent_key for dict.
        """
        if self.uip.using_input_file:
            expected_values = self.uip.user_inputs_file
        else:
            expected_values = self.get_expected_vals_dict(parent_key)

        for local_parent_key, child_dict in expected_values.items():
            for c_key, _ in child_dict.items():
                self.assertEqual(
                    expected_values[local_parent_key][c_key],
                    self.uip.get_user_inputs(local_parent_key, c_key),
                    f"expected({type(expected_values[local_parent_key][c_key])})"
                    f" {expected_values[local_parent_key][c_key]} != "
                    f"actual("
                    f"{type(self.uip.get_user_inputs(local_parent_key, c_key))})"
                    f" {self.uip.get_user_inputs(local_parent_key, c_key)}",
                )

    def initialize_user_inputs(self):
        """
        Re-initialize user_inputs dict.
        """
        print(f"{util.get_function_name()}:initializing user_inputs with defaults...")
        self.uip = self.mod.UserInputs(suppress_warnings=True)
        print(f"{util.get_function_name()}:user_inputs have been initialized.")
        self.uip.suppress_warnings = False  # reset back to default
        for parent_key in self.uip.user_inputs:
            for child_key in self.uip.user_inputs[parent_key]:
                self.uip.set_user_inputs(parent_key, child_key, None)

    def test_parse_argv_list(self):
        """
        Verify test parse_argv_list() returns expected
        values when input known values.
        """
        test_list = self.get_test_list(self.test_fields)
        print(f"test_list={test_list}")
        self.uip = self.mod.UserInputs(test_list, "unit test parser")
        print(f"user_inputs={self.uip.user_inputs}")
        self.verify_parsed_values(self.uip.default_parent_key)

    def test_parser(self):
        """
        Generic test for argparser.
        """
        parser = argparse.ArgumentParser()
        parser.add_argument("-a", type=int)
        parser.add_argument("--b", type=int)
        # Test single flag with equals format
        argv = ["-a=1"]
        args = parser.parse_args(argv)
        assert args.a == 1

        # Test double dash flags (now working)
        argv = ["-a", "1", "--b", "2"]
        args = parser.parse_args(argv)
        assert args.a == 1
        assert args.b == 2

    def test_parser_input_file(self):
        """
        Generic test for argparser with input file.
        """
        input_file = unit_test_argv_file
        parser = argparse.ArgumentParser()
        parser.add_argument("-f", type=argparse.FileType("r", encoding="UTF-8"))
        argv = ["-f" + input_file]  # space after sflag is appended onto str
        args = parser.parse_args(argv)
        print(f"args returned: {' '.join(f'{k}={v}' for k, v in vars(args).items())}")

    def test_is_valid_file(self):
        """
        Verify is_valid_file() works as expected.
        """
        self.uip = self.mod.UserInputs()
        test_cases = [
            # Test case format: (filename, expected_result)
            (None, SystemExit),  # None should fail
            ("", SystemExit),  # Empty string should fail
            ("nonexistent.txt", SystemExit),  # Non-existent file should fail
            (unit_test_argv_file, TextIOWrapper),  # Existing file should pass
            (
                os.path.dirname(unit_test_argv_file),
                (PermissionError, IsADirectoryError),
            ),  # Directory should fail permission on Windows, IsADirectory on Linux
        ]

        for test_case in test_cases:
            filename, expected = test_case
            print(f"test case: filename='{filename}', expected={expected}")
            if expected != TextIOWrapper:
                with self.assertRaises(expected):
                    self.uip.is_valid_file(filename)
            else:
                actual = self.uip.is_valid_file(filename)
                self.assertIsInstance(
                    actual,
                    expected,
                    f"filename='{filename}', expected type={expected}, "
                    f"actual type={type(actual)}",
                )

    def test_parse_named_arguments_sflag(self):
        """
        Verify test parse_named_arguments() returns expected
        values when input known values with sflag.
        """
        # build the named sflag list
        self.uip = self.mod.UserInputs()
        named_sflag_list = self.get_named_list(self.test_fields, "sflag")
        print(f"sflag_list={named_sflag_list}")

        # clear out user inputs
        self.initialize_user_inputs()

        # parse named sflag list
        # override parent key since list input is provided.
        print("parsing named argument list")
        self.uip = self.mod.UserInputs(
            named_sflag_list, "unittest parsing named sflag arguments"
        )
        print(f"in test default parent key={self.uip.default_parent_key}")
        self.verify_parsed_values(self.uip.default_parent_key)

    def test_parse_named_arguments_lflag(self):
        """
        Verify test parse_named_arguments() returns expected
        values when input known values with sflag.
        """

    def parse_named_arguments(self, test_list, label_str):
        """
        Verify test parse_named_arguments() returns expected
        values when input known values.

        inputs:
            test_list(list): list of named arguments
            label_str(str): description pass-thru
        """
        print(f"testing named arg list='{test_list}")
        self.uip = self.mod.UserInputs(test_list, label_str)
        print(f"user_inputs={self.uip.user_inputs}")
        self.verify_parsed_values(util.default_parent_key)

    def test_parse_runtime_parameters(self):
        """
        Test the upper level function for parsing.
        """
        self.parse_runtime_parameters(self.test_fields)

    def test_parse_runtime_parameters_from_file(self):
        """
        Test the upper level function for parsing.
        """
        if self.test_fields_with_file is not None:
            self.parse_runtime_parameters(self.test_fields_with_file)
        else:
            print("self.test_list_file has not been setup yet, skipping this test.")

    def parse_runtime_parameters(self, test_fields):
        """
        Test the upper level function for parsing.

        inputs:
            test_fields(list of tuples): test field mapping.
        """
        print("test 1, user_inputs=None, will raise error")
        self.uip = self.mod.UserInputs()
        try:
            self.uip.user_inputs = None
            with self.assertRaises(ValueError):
                self.uip.parse_runtime_parameters(argv_list=None)
        finally:
            self.uip = self.mod.UserInputs()
        print("passed test 1")

        # initialize parser so that lower level functions can be tested.
        self.uip = self.mod.UserInputs(help_description="unit test parsing")

        print("test 2, input list, will parse list")
        self.initialize_user_inputs()
        test_list = self.get_test_list(test_fields)
        print(f"test2 test_list={test_list}")
        self.uip.parse_runtime_parameters(argv_list=test_list)
        self.verify_parsed_values(self.uip.default_parent_key)

        print("test 3, input named parameter list, will parse list")
        self.initialize_user_inputs()
        self.uip.parse_runtime_parameters(
            argv_list=self.get_named_list(test_fields, "sflag")
        )
        self.verify_parsed_values(self.uip.default_parent_key)

        print("test 4, input dict, will parse sys.argv argument list")
        self.initialize_user_inputs()
        with patch.object(
            sys, "argv", self.get_test_list(test_fields)
        ):  # noqa e501, pylint:disable=undefined-variable
            self.uip.parse_runtime_parameters(argv_list=None)
        self.verify_parsed_values(self.uip.default_parent_key)

        print("test 5, input dict, will parse sys.argv named args")
        self.initialize_user_inputs()
        with patch.object(
            sys, "argv", self.get_named_list(test_fields, "sflag")
        ):  # noqa e501, pylint:disable=undefined-variable
            self.uip.parse_runtime_parameters()
        self.verify_parsed_values(self.uip.default_parent_key)

    def test_validate_argv_inputs(self):
        """
        Verify validate_argv_inputs() works as expected.
        """
        test_cases = {
            "fail_missing_value": {
                "value": None,
                "type": int,
                "default": 1,
                "valid_range": range(0, 4),
                "expected_value": 1,
                "required": False,
            },
            "fail_datatype_error": {
                "value": "5",
                "type": int,
                "default": 2,
                "valid_range": range(0, 10),
                "expected_value": 2,
                "required": False,
            },
            "TypeError_bool": {
                "value": True,
                "type": bool,
                "default": False,
                "valid_range": [0, 1, False, True],
                "expected_value": True,
                "required": False,
            },
            "fail_out_of_range_int": {
                "value": 6,
                "type": int,
                "default": 3,
                "valid_range": range(0, 3),
                "expected_value": 3,
                "required": False,
            },
            "fail_out_of_range_str": {
                "value": "6",
                "type": str,
                "default": "4",
                "valid_range": ["a", "b"],
                "expected_value": "4",
                "required": False,
            },
            "in_range_int": {
                "value": 7,
                "type": int,
                "default": 4,
                "valid_range": range(0, 10),
                "expected_value": 7,
                "required": False,
            },
            "in_range_str": {
                "value": "8",
                "type": str,
                "default": "5",
                "valid_range": ["a", "8", "abc"],
                "expected_value": "8",
                "required": False,
            },
        }

        child_key = "test_case"
        for test_case, test_dict in test_cases.items():
            print(f"test case='{test_case}'")
            result_dict = None
            if "TypeError" in test_case:
                with self.assertRaises(TypeError):
                    result_dict = self.uip.validate_argv_inputs(
                        {self.parent_key: {child_key: test_dict}}
                    )
                print(
                    f"test case='{test_case}' did not throw an exception as expected"
                    f", result_dict={result_dict}"
                )
            else:
                result_dict = self.uip.validate_argv_inputs(
                    {self.parent_key: {child_key: test_dict}}
                )
                actual_value = result_dict[self.parent_key][child_key]["value"]

                if "fail_" in test_case:
                    expected_value = result_dict[self.parent_key][child_key]["default"]
                else:
                    expected_value = result_dict[self.parent_key][child_key][
                        "expected_value"
                    ]

                self.assertEqual(
                    expected_value,
                    actual_value,
                    f"test case ({test_case}), "
                    f"expected={expected_value}, "
                    f"actual={actual_value}",
                )


# user input fields
BOOL_FLD = "bool_field"
INT_FLD = "int_field"
FLOAT_FLD = "float_field"
STR_FLD = "str_field"
REQUIRED_FLD = "required_field"
INPUT_FILE_FLD = "input_file"
uip = {}


class UserInputs(util.UserInputs):
    """Manage runtime arguments for generic unit testing."""

    def __init__(self, argv_list=None, help_description=None, suppress_warnings=False):
        """
        UserInputs constructor for generic unit testing.

        inputs:
            argv_list(list): override runtime values
            help_description(str): description field for help text
            suppress_warnings(bool): suppress warnings
        """
        self.argv_list = argv_list
        self.help_description = help_description
        self.suppress_warnings = suppress_warnings
        self.user_inputs_parent = util.default_parent_key

        # initialize parent class
        super().__init__(argv_list, help_description, suppress_warnings)

    def initialize_user_inputs(self, parent_keys=None):
        """
        Populate user_inputs dict.
        """
        # define the user_inputs dict.
        self.user_inputs = {
            self.user_inputs_parent: {
                BOOL_FLD: {
                    "order": 1,  # index in the argv list
                    "value": None,
                    "type": lambda x: bool(str2bool(str(x).strip())),
                    "default": False,
                    "valid_range": [True, False, 1, 0],
                    "sflag": "-b",
                    "lflag": "--" + BOOL_FLD,
                    "help": "bool input parameter",
                    "required": False,
                },
                INT_FLD: {
                    "order": 2,  # index in the argv list
                    "value": None,
                    "type": int,
                    "default": 49,
                    "valid_range": range(0, 99),
                    "sflag": "-i",
                    "lflag": "--" + INT_FLD,
                    "help": "int input parameter",
                    "required": False,
                },
                FLOAT_FLD: {
                    "order": 3,  # index in the argv list
                    "value": None,
                    "type": float,
                    "default": 59.0,
                    "valid_range": None,
                    "sflag": "-l",
                    "lflag": "--" + FLOAT_FLD,
                    "help": "float input parameter",
                    "required": False,
                },
                STR_FLD: {
                    "order": 4,  # index in the argv list
                    "value": None,
                    "type": str,
                    "default": "this is a string",
                    "valid_range": None,
                    "sflag": "-s",
                    "lflag": "--" + STR_FLD,
                    "help": "str input parameter",
                    "required": False,
                },
                REQUIRED_FLD: {
                    "order": 5,  # index in the argv list
                    "value": "required",
                    "type": str,
                    "default": "this is a required string",
                    "valid_range": None,
                    "sflag": "-r",
                    "lflag": "--" + REQUIRED_FLD,
                    "help": "required input parameter",
                    "required": True,
                },
                INPUT_FILE_FLD: {
                    "order": 6,  # index in the argv list
                    "value": unit_test_argv_file,
                    "type": str,
                    "default": "this is an input file",
                    "valid_range": None,
                    "sflag": "-f",
                    "lflag": "--" + INPUT_FILE_FLD,
                    "help": "input file parameter",
                    "required": False,
                },
            }
        }
        self.valid_sflags = [
            self.user_inputs[self.user_inputs_parent][k]["sflag"]
            for k in self.user_inputs[self.user_inputs_parent]
        ]


class CumulativeTimeTrackingResult(unittest.TextTestResult):
    """
    Custom test result class that tracks and reports cumulative time.

    This class extends unittest.TextTestResult to add cumulative time tracking
    for all tests, regardless of whether they inherit from the custom UnitTest
    class.
    """

    def __init__(self, stream: Any, descriptions: bool, verbosity: int) -> None:
        """Initialize the cumulative time tracking result."""
        super().__init__(stream, descriptions, verbosity)
        self.suite_start_time = time.time()
        self.test_start_time = None
        self.previous_test_name = None
        self.previous_test_time = None
        self.tests_completed = 0
        self.tests_passed = 0
        self.tests_failed = 0
        self.failed_tests = []
        self.active_test = None
        self.central_tz = ZoneInfo("US/Central")

    def startTest(self, test: Any) -> None:
        """Called when a test is about to run."""
        super().startTest(test)
        self.active_test = test
        self.test_start_time = time.time()

    def stopTest(self, test: Any) -> None:
        """Report metrics once the whole test, including subtests, has finished."""
        super().stopTest(test)
        self.tests_completed += 1
        self._record_test_completion(test)
        self._print_cumulative_metrics(test)
        self.active_test = None
        self.test_start_time = None

    def addSuccess(self, test: Any) -> None:
        """Called when a test passes."""
        super().addSuccess(test)
        self.tests_passed += 1

    def addError(self, test: Any, err: Any) -> None:
        """Called when a test has an error."""
        super().addError(test, err)
        self._record_failure(test, err, "ERROR")
        self._report_fixture_outcome(test)

    def addFailure(self, test: Any, err: Any) -> None:
        """Called when a test fails."""
        super().addFailure(test, err)
        self._record_failure(test, err, "FAIL")
        self._report_fixture_outcome(test)

    def addSubTest(self, test: Any, subtest: Any, err: Any) -> None:
        """Record each failing subtest without counting it as a completed test."""
        super().addSubTest(test, subtest, err)
        if err is not None:
            label = "FAIL" if issubclass(err[0], test.failureException) else "ERROR"
            self._record_failure(subtest, err, label)

    def _record_failure(self, test: Any, err: Any, label: str) -> None:
        """Record one failure or error, including its test or subtest identity."""
        self.tests_failed += 1
        error_msg = str(err[1]) if err and err[1] is not None else "Test failed"
        self.failed_tests.append({"name": str(test), "error": f"{label}: {error_msg}"})

    def addSkip(self, test: Any, reason: str) -> None:
        """Called when a test is skipped."""
        super().addSkip(test, reason)
        self._report_fixture_outcome(test)

    def _report_fixture_outcome(self, test: Any) -> None:
        """Report class or module fixture outcomes that have no test lifecycle."""
        if self.active_test is None:
            self._print_cumulative_metrics(test)

    def _record_test_completion(self, test):
        """Record completion of a test for tracking."""
        if self.test_start_time is not None:
            self.previous_test_time = time.time() - self.test_start_time
            self.previous_test_name = str(test)

    def _print_cumulative_metrics(self, _test):
        """Print cumulative test metrics after each test."""
        # Calculate elapsed time for entire suite
        suite_elapsed_seconds = time.time() - self.suite_start_time
        suite_elapsed_minutes = suite_elapsed_seconds / 60.0

        # Get Central US timestamp
        central_time = datetime.now(self.central_tz)
        timestamp_str = central_time.strftime("%Y-%m-%d %H:%M:%S %Z")

        # Print cumulative metrics
        print(
            f"\n{timestamp_str} | Suite: {suite_elapsed_minutes:.1f}min | "
            f"Completed: {self.tests_completed} | "
            f"Passed: {self.tests_passed} | "
            f"Failed: {self.tests_failed}"
        )

        # Print previous test info if available
        if self.previous_test_name is not None and self.previous_test_time is not None:
            print(
                f"Previous test: {self.previous_test_name} | "
                f"Time: {self.previous_test_time:.3f}s"
            )

        # Print failing tests if any
        if self.failed_tests:
            print(f"Failed tests ({len(self.failed_tests)}):")
            for failed_test in self.failed_tests:
                print(f"  - {failed_test['name']}: {failed_test['error']}")

        print("-" * 80)


class CumulativeTimeTestRunner(unittest.TextTestRunner):
    """
    Custom test runner that uses CumulativeTimeTrackingResult.

    This runner ensures all tests report cumulative time, regardless of
    their base class.
    """

    resultclass = CumulativeTimeTrackingResult

    def run(self, test):
        """Run tests with runner-based metrics enabled."""
        # Use thread-local storage to avoid race conditions
        _thread_locals.use_runner_metrics = True
        try:
            return super().run(test)
        finally:
            _thread_locals.use_runner_metrics = False


def run_all_tests():
    """
    Run all enabled unit tests.
    """
    # discover all unit test files in current directory
    print("discovering tests...")
    suite = unittest.TestLoader().discover(".", pattern="test_*.py")

    # run all unit tests with cumulative time tracking
    result = CumulativeTimeTestRunner(verbosity=2).run(suite)

    # flush stdout so that the following output will be at the end
    sys.stdout.flush()
    print("-" * 80)
    print(f"skipped tests({len(result.skipped)}):")
    for name, reason in result.skipped:
        print(name, reason)
    print("-" * 80)

    # set exit code
    if result.wasSuccessful():
        sys.exit(0)
    else:
        sys.exit(1)


def parse_unit_test_runtime_parameters():
    """
    Parse runtime parameters passed in to unit test modules.

    unit test runtime args:
    0 = script_name
    1 = enable integration tests (default = enabled)
    """
    # parameter 1: enable integration tests
    global_par = "ENABLE_FUNCTIONAL_INTEGRATION_TESTS"
    enable_flag = getattr(sys.modules[__name__], global_par)

    # parse runtime parameters
    if len(sys.argv) > 1:
        enable_int_test_flags = ["1", "t", "true"]
        enable_flag = bool(sys.argv[1].lower() in enable_int_test_flags)

    # update global parameter
    setattr(sys.modules[__name__], global_par, enable_flag)
    print(f"integration tests are {['disabled', 'enabled'][enable_flag]}")
    return enable_flag


def mock_exception(exception_type, exception_args):
    """
    Mock an exception.

    inputs:
        exception_type(obj): exception type
        exception_args(list): exception arguments.
    returns:
        None, raises an exception.
    """
    raise exception_type(*exception_args)


def omit_env_vars(target_list):
    """
    Create mock env var dict with specified env vars omitted.

    inputs:
        target_list(ist): env vars to omit.
    returns;
        (dict): env var dict.
    """
    modified_environ = {k: v for k, v in os.environ.items() if k not in target_list}
    return modified_environ


if __name__ == "__main__":
    parse_unit_test_runtime_parameters()
    print(
        f"DEBUG: ENABLE_FUNCTIONAL_INTEGRATION_TESTS="
        f"{ENABLE_FUNCTIONAL_INTEGRATION_TESTS}"
    )
    print(
        f"DEBUG: ENABLE_PERFORMANCE_INTEGRATION_TESTS="
        f"{ENABLE_PERFORMANCE_INTEGRATION_TESTS}"
    )
    run_all_tests()
