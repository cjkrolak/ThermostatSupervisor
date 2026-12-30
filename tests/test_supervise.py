"""
Unit test module for supervise.py.
"""

# built-in imports
import os
import subprocess
import sys
import unittest
from unittest import mock

# third-party imports

# local imports
from src import emulator_config
from src import environment as env
from src import supervise as sup
from src import utilities as util
from tests import unit_test_common as utc


class Test(utc.UnitTest):
    """Test functions in supervise.py."""

    def setUp(self):
        super().setUp()
        self.setup_mock_thermostat_zone()

    def tearDown(self):
        self.teardown_mock_thermostat_zone()
        super().tearDown()

    @unittest.skipIf(
        env.is_azure_environment(), "this test not supported on Azure Pipelines"
    )
    def test_supervisor(self):
        """Verify main supervisor loop."""
        child_flag = "THERMOSTAT_SUPERVISOR_UNIT_TEST_CHILD"
        if os.environ.get(child_flag) == "1":
            sup.supervisor(
                emulator_config.ALIAS, emulator_config.supported_configs["zones"][0]
            )
            return

        child_env = os.environ.copy()
        child_env[child_flag] = "1"
        # Two 19-second polls normally take about 38 seconds.
        subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "tests.test_supervise.Test.test_supervisor",
            ],
            check=True,
            env=child_env,
            timeout=120,
        )


class SupervisorTimeoutTest(unittest.TestCase):
    """Test supervisor behavior across long-running sessions."""

    def test_kumocloud_metadata_uses_configured_zone_id(self) -> None:
        """Print Kumo metadata using the configured zone ID."""
        mod = mock.Mock()
        mod.ALIAS = "kumocloud"
        thermostat = mock.Mock()
        zone = mock.Mock()
        mod.ThermostatClass.return_value = thermostat
        mod.ThermostatZone.return_value = zone

        with mock.patch.object(sup.util, "log_msg"):
            result = sup._initialize_supervisor_session(
                mod, zone_num=1, session_count=1, debug=True
            )

        self.assertEqual(result, (thermostat, zone))
        thermostat.print_all_thermostat_metadata.assert_called_once_with(
            1, configured_zone_id=True
        )

    def test_supervisor_continues_after_two_hours(self) -> None:
        """Continue reconnecting until the requested measurements are complete."""
        inputs = mock.Mock()
        inputs.zone_name = "zone"
        inputs.parent_keys = ["parent"]
        inputs.max_measurement_count_exceeded.side_effect = [False, False, True]
        inputs.get_user_inputs.side_effect = lambda _, key: {
            sup.api.input_flds.measurements: 52560,
            sup.api.input_flds.poll_time: 600,
        }.get(key, 0)
        zone = mock.Mock()
        zone.supervisor_loop.side_effect = [145, 146]
        thermostat = mock.Mock()
        clock = mock.Mock()
        clock.time.side_effect = [1000, 1001, 9001]

        with (
            mock.patch.object(sup.api, "uip", inputs),
            mock.patch.object(sup.api, "load_hardware_library"),
            mock.patch.object(sup.api, "verify_required_env_variables"),
            mock.patch.object(sup, "time", clock),
            mock.patch.object(
                sup, "_initialize_supervisor_session", return_value=(thermostat, zone)
            ),
            mock.patch.object(sup, "_cleanup_supervisor_objects"),
            mock.patch.object(sup.util, "log_msg") as log_msg,
        ):
            sup.supervisor("nest", "0")

        self.assertEqual(zone.supervisor_loop.call_count, 2)
        self.assertEqual(zone.supervisor_loop.call_args_list[1].args[2], 145)
        self.assertIn("145 measurements completed", log_msg.call_args.args[0])

    @unittest.skipIf(
        env.is_azure_environment(), "supervisor test not supported on Azure Pipelines"
    )
    def test_supervisor_unit_test_reports_timeout(self) -> None:
        """Report a stuck supervisor test as an error rather than succeeding."""
        with (
            mock.patch.dict(os.environ, {"THERMOSTAT_SUPERVISOR_UNIT_TEST_CHILD": "0"}),
            mock.patch.object(
                subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 120)
            ) as run,
            self.assertRaises(subprocess.TimeoutExpired),
        ):
            Test("test_supervisor").test_supervisor()

        self.assertEqual(run.call_args.kwargs["timeout"], 120)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
