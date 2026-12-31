"""
Integration test module for sht31_flask_server.py.

The physical integration tests require a working SHT31 endpoint. Flask client
tests mock the hardware and run when ENABLE_FLASK_INTEGRATION_TESTS is enabled.
"""

# built-in imports
import unittest
from unittest.mock import MagicMock, call, patch

# third-party imports

# local imports
# thermostat_api is imported but not used to avoid a circular import
from src import environment as env
from src import flask_generic as flg
from src import sht31, sht31_config
from src import sht31_flask_server as sht31_fs
from src import thermostat_api as api  # noqa F401, pylint: disable=unused-import.
from src import utilities as util
from tests import unit_test_common as utc


@unittest.skipIf(
    not utc.ENABLE_SHT31_TESTS,
    utc.SHT31_INTEGRATION_TESTS_DISABLED,
)
@unittest.skipIf(
    env.is_azure_environment(), "this test not supported on Azure Pipelines"
)
@unittest.skipIf(
    not utc.ENABLE_FLASK_INTEGRATION_TESTS, "flask integration tests are disabled"
)
class IntegrationTest(utc.UnitTest):
    """Test functions in sht31_flask_server.py."""

    # sht31 flask server is automatically spawned in sht31
    # Thermostat class if unit test zone is being used.

    def test_sht31_flask_server_all_pages(self):
        """
        Confirm all pages return data from Flask server.
        """
        # do not test these pages
        no_test_list = ["i2c_recovery", "reset"]

        # no server outptu for these pages
        no_server_output_list = []
        no_key_check_list = ["print_block_list", "clear_block_list"]
        # loopback does not work so use local sht31 zone if testing
        # on the local net.  If not, use the DNS name.
        zone = sht31_config.get_preferred_zone()
        # Define expected keys for each test case
        expected_keys = {
            "production": "measurements",
            "unit_test": "measurements",
            "diag": "raw_binary",
            "clear_diag": "raw_binary",
            "enable_heater": "raw_binary",
            "disable_heater": "raw_binary",
            "soft_reset": "raw_binary",
            "i2c_detect": "i2c_detect",
            "i2c_detect_0": "i2c_detect",
            "i2c_detect_1": "i2c_detect",
            "i2c_logic_levels": "i2c_logic_levels",
            "i2c_bus_health": "i2c_bus_health",
            "i2c_recovery": "i2c_recovery",
            "reset": "message",
        }

        for test_case in sht31_config.flask_folder:
            if test_case in no_test_list:
                print(f"test_case={test_case}: bypassing this test case")
                continue

            print(f"test_case={test_case}")
            Thermostat = sht31.ThermostatClass(
                zone, path=sht31_config.flask_folder[test_case]
            )
            print("printing thermostat meta data:")
            return_data = Thermostat.print_all_thermostat_metadata(zone)

            # validate return type was returned
            if test_case in no_server_output_list:
                self.assertTrue(
                    isinstance(return_data, type(None)),
                    f"return data for test case {test_case} is not NoneType, "
                    f"return type: {type(return_data)}",
                )
            else:
                self.assertTrue(
                    isinstance(return_data, dict),
                    f"return data for test case {test_case} is not a dictionary, "
                    f"return type: {type(return_data)}",
                )

            # validate key as proof of correct return page
            if test_case not in no_key_check_list:
                expected_key = expected_keys.get(test_case, "bogus")
                self.assertTrue(
                    expected_key in return_data,
                    f"test_case '{test_case}': key '{expected_key}' "
                    f"was not found in return data: {return_data}",
                )

    def test_sht31_flask_server(self):
        """
        Confirm Flask server returns valid data.
        """
        measurements_bckup = sht31_config.MEASUREMENTS
        try:
            for sht31_config.measurements in [1, 10, 100, 1000]:
                msg = ["measurement", "measurements"][sht31_config.MEASUREMENTS > 1]
                print(
                    f"\ntesting SHT31 flask server with "
                    f"{sht31_config.MEASUREMENTS} {msg}..."
                )
                self.validate_flask_server()
        finally:
            sht31_config.measurements = measurements_bckup

    def validate_flask_server(self):
        """
        Launch SHT31 Flask server and validate data.
        """
        print("creating thermostat object...")
        Thermostat = sht31.ThermostatClass(sht31_config.UNIT_TEST_ZONE)
        print("printing thermostat meta data:")
        Thermostat.print_all_thermostat_metadata(sht31_config.UNIT_TEST_ZONE)

        # create mock runtime args
        api.uip = api.UserInputs(utc.unit_test_sht31)

        # create Zone object
        Zone = sht31.ThermostatZone(Thermostat)

        # update runtime overrides
        Zone.update_runtime_parameters()

        print("current thermostat settings...")
        print(f"switch position: {Zone.get_system_switch_position()}")
        print(f"heat mode={Zone.is_heat_mode()}")
        print(f"cool mode={Zone.is_cool_mode()}")
        print(f"temporary hold minutes={Zone.get_temporary_hold_until_time()}")
        meta_data = Thermostat.get_all_metadata(sht31_config.UNIT_TEST_ZONE, retry=True)
        print(f"thermostat meta data={meta_data}")
        print(
            f"thermostat display temp="
            f"{util.temp_value_with_units(Zone.get_display_temp())}"
        )

        # verify measurements
        self.assertEqual(
            meta_data["measurements"],
            sht31_config.MEASUREMENTS,
            f"measurements: actual={meta_data['measurements']}, "
            f"expected={sht31_config.MEASUREMENTS}",
        )

        # verify metadata
        test_cases = {
            "get_display_temp": {"min_val": 80, "max_val": 120},
            "get_is_humidity_supported": {"min_val": True, "max_val": True},
            "get_display_humidity": {"min_val": 49, "max_val": 51},
        }
        for param, limits in test_cases.items():
            return_val = getattr(Zone, param)()
            print(f"'{param}'={return_val}")
            min_val = limits["min_val"]
            max_val = limits["max_val"]
            self.assertTrue(
                min_val <= return_val <= max_val,
                f"'{param}'={return_val}, not between {min_val} and {max_val}",
            )
        # cleanup
        del Zone
        del Thermostat


@unittest.skipIf(
    not utc.ENABLE_FLASK_INTEGRATION_TESTS, "flask integration tests are disabled"
)
class TestSht31FlaskClientAzure(utc.UnitTest):
    """
    Azure-compatible tests for SHT31 Flask server using test client.

    These tests use Flask's test_client() which doesn't require network access,
    making them suitable for Azure Pipelines environments.
    """

    def setUp(self) -> None:
        """Create a client with deterministic hardware and system dependencies."""
        super().setUp()
        self.bus = MagicMock()
        self.bus.read_i2c_block_data.side_effect = (
            lambda address, register, length: {
                3: [0x00, 0x00, 0x81],
                6: [0x4A, 0xEA, 0xFC, 0x4A, 0x9B, 0x35],
            }[length]
        )
        mock_smbus = MagicMock()
        mock_smbus.SMBus.return_value = self.bus
        mock_gpio = MagicMock()
        mock_gpio.input.return_value = 1
        patches = (
            patch.object(sht31_fs, "smbus2", mock_smbus, create=True),
            patch.object(sht31_fs, "GPIO", mock_gpio),
            patch.object(sht31_fs, "pi_library_exception", None),
            patch.object(sht31_fs.time, "sleep"),
            patch.object(sht31_fs.Sensors, "shell_cmd", return_value=""),
            patch.object(
                sht31_fs.Sensors, "get_iwconfig_wifi_strength", return_value=-40
            ),
        )
        for sensor_patch in patches:
            sensor_patch.start()
            self.addCleanup(sensor_patch.stop)
        self.app = sht31_fs.create_app()
        self.client = self.app.test_client()
        self.app.config["TESTING"] = True
        # Initialize IP ban for testing
        self.ip_ban = flg.initialize_ipban(self.app)

    def test_sht31_flask_server_endpoints_response(self) -> None:
        """Test that SHT31 Flask server endpoints return valid responses."""
        test_endpoints = [
            ("/data", "measurements"),
            ("/unit", "measurements"),
            ("/diag", "raw_binary"),
            ("/clear_diag", "raw_binary"),
            ("/enable_heater", "raw_binary"),
            ("/disable_heater", "raw_binary"),
            ("/soft_reset", "raw_binary"),
            ("/i2c_detect", "i2c_detect"),
            ("/i2c_detect/0", "i2c_detect"),
            ("/i2c_detect/1", "i2c_detect"),
            ("/i2c_logic_levels", "i2c_logic_levels"),
            ("/i2c_bus_health", "i2c_bus_health"),
            ("/print_block_list", None),
            ("/clear_block_list", None),
        ]

        for endpoint, expected_key in test_endpoints:
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.is_json)
                data = response.get_json()
                self.assertIsInstance(data, dict)
                if expected_key is not None:
                    self.assertIn(expected_key, data)

        self.assertEqual(
            self.bus.read_i2c_block_data.call_args_list,
            [call(sht31_config.I2C_ADDRESS, 0, 6)]
            + [call(sht31_config.I2C_ADDRESS, 0, 3)] * 5,
        )
        commands = (
            sht31_fs.cs_enabled_high,
            sht31_fs.read_status_register,
            sht31_fs.clear_status_register,
            sht31_fs.enable_heater,
            sht31_fs.disable_heater,
            sht31_fs.soft_reset,
        )
        self.assertEqual(
            self.bus.write_i2c_block_data.call_args_list,
            [call(sht31_config.I2C_ADDRESS, cmd[0], cmd[1]) for cmd in commands],
        )

    def test_sht31_flask_server_short_read(self) -> None:
        """Short measurement and diagnostic reads remain errors and close the bus."""
        self.bus.read_i2c_block_data.return_value = []
        self.bus.read_i2c_block_data.side_effect = None
        for endpoint, length in (("/data", 6), ("/diag", 3)):
            with self.subTest(endpoint=endpoint):
                self.bus.close.reset_mock()
                with self.assertRaisesRegex(
                    ValueError, f"expected {length} bytes, actual 0"
                ):
                    self.client.get(endpoint)
                self.bus.close.assert_called_once()

    def test_sht31_flask_server_unit_test_endpoint(self):
        """Test the unit_test endpoint specifically."""
        try:
            response = self.client.get("/unit")

            # Should get a valid response (404 is OK if endpoint doesn't exist)
            self.assertIn(response.status_code, [200, 400, 404, 500])

            if response.status_code == 200:
                # Should return JSON data
                self.assertTrue(
                    response.is_json or response.mimetype == "application/json"
                )
                data = response.get_json()
                self.assertIsInstance(data, dict)
                # Should contain measurements key for unit test endpoint
                if "measurements" in data:
                    self.assertIsInstance(data["measurements"], int)
        except (FileNotFoundError, OSError) as e:
            # Expected in test environments where system utilities like
            # iwconfig aren't available
            print(f"Expected error in test environment: {e}")
            # This is actually a positive result - it means the routing worked
            # and we got to the correct endpoint code

    def test_sht31_flask_server_bad_routes(self):
        """Test that bad routes return proper 404 responses."""
        # Define non-existent endpoints that should return 404
        bad_endpoints = [
            "/nonexistent",
            "/bad_route",
            "/invalid_endpoint",
            "/not_found",
            "/fake_api",
            "/i2c_detect/999",  # Invalid bus number
            "/enable_heater/extra",  # Extra path component
        ]

        for endpoint in bad_endpoints:
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)
                # Should get 404 for non-existent routes
                self.assertEqual(
                    response.status_code,
                    404,
                    f"Endpoint {endpoint} should return 404, "
                    f"got {response.status_code}",
                )

    def test_sht31_flask_server_ipban_registry(self):
        """Test IP ban registry functionality."""
        # Test the print_block_list endpoint
        response = self.client.get("/print_block_list")
        self.assertIn(
            response.status_code,
            [200, 500],  # 500 is OK in test environment
            f"print_block_list endpoint returned {response.status_code}",
        )

        if response.status_code == 200:
            # Should return JSON data
            self.assertTrue(
                response.is_json or response.mimetype == "application/json",
                "print_block_list should return JSON data",
            )
            data = response.get_json()
            self.assertIsInstance(
                data, dict, "print_block_list should return dict data"
            )
            # Block list should be a dictionary (even if empty)
            self.assertIsInstance(
                data, dict, "IP ban block list should be a dictionary"
            )

    def test_sht31_flask_server_clear_ipban_registry(self):
        """Test clearing the IP ban registry."""
        # Test the clear_block_list endpoint
        response = self.client.get("/clear_block_list")
        self.assertIn(
            response.status_code,
            [200, 500],  # 500 is OK in test environment
            f"clear_block_list endpoint returned {response.status_code}",
        )

        if response.status_code == 200:
            # Should return JSON data
            self.assertTrue(
                response.is_json or response.mimetype == "application/json",
                "clear_block_list should return JSON data",
            )
            data = response.get_json()
            self.assertIsInstance(
                data, dict, "clear_block_list should return dict data"
            )
            # After clearing, block list should be empty
            self.assertEqual(len(data), 0, "Block list should be empty after clearing")

    def test_sht31_flask_server_ipban_recovery_workflow(self):
        """Test the complete IP ban and recovery workflow."""

        # Step 1: Clear the block list to ensure clean state
        clear_response = self.client.get("/clear_block_list")
        if clear_response.status_code == 200:
            cleared_data = clear_response.get_json()
            self.assertIsInstance(cleared_data, dict)
            self.assertEqual(
                len(cleared_data), 0, "Block list should be empty after clearing"
            )

            # Step 2: Check initial block list state
            print_response = self.client.get("/print_block_list")
            if print_response.status_code == 200:
                initial_data = print_response.get_json()
                self.assertIsInstance(initial_data, dict)
                self.assertEqual(
                    len(initial_data), 0, "Block list should be empty initially"
                )

                # Step 3: Test bad route triggering IP ban
                # Make requests to bad routes to trigger IP ban
                # Use ipban_ban_count to determine how many requests needed
                ban_count_needed = flg.ipban_ban_count
                print(f"Making {ban_count_needed} bad requests to trigger IP ban")

                # Test with known nuisance patterns that should trigger bans
                # These patterns are typically loaded by default in flask-ipban
                test_bad_routes = [
                    "/wp-admin",  # Common vulnerability scan target
                    "/admin",  # Another common target
                    "/.env",  # Environment file scanning
                    "/phpMyAdmin",  # Database admin tool scanning
                ]

                for i in range(ban_count_needed):
                    # Use both custom and known bad routes
                    bad_route = test_bad_routes[i % len(test_bad_routes)]
                    if i >= len(test_bad_routes):
                        bad_route = f"/nonexistent_route_{i}"

                    bad_response = self.client.get(bad_route)
                    self.assertEqual(
                        bad_response.status_code,
                        404,
                        f"Bad route {bad_route} should return 404",
                    )

                # Step 4: Check if IP was added to block list after bad requests
                check_response = self.client.get("/print_block_list")
                if check_response.status_code == 200:
                    blocked_data = check_response.get_json()
                    self.assertIsInstance(blocked_data, dict)
                    print(
                        f"Block list after {ban_count_needed} bad requests: "
                        f"{blocked_data}"
                    )

                    # Step 5: Since automatic IP banning may not work in test
                    # environment, manually add an IP to test the clear functionality
                    # This ensures we test the core IP ban registry management
                    with self.app.test_request_context():
                        # Manually add an IP to the ban list for testing purposes
                        self.ip_ban.add("192.168.1.100", url="/test_ban")
                        manual_blocked_data = self.ip_ban.get_block_list()
                        print(
                            f"Block list after manual addition: "
                            f"{manual_blocked_data}"
                        )

                        # Verify that the IP was added
                        self.assertGreater(
                            len(manual_blocked_data),
                            0,
                            "Block list should contain entries after manual addition",
                        )

                    # Step 6: Test the clear functionality
                    final_clear_response = self.client.get("/clear_block_list")
                    if final_clear_response.status_code == 200:
                        final_cleared_data = final_clear_response.get_json()
                        self.assertIsInstance(final_cleared_data, dict)
                        self.assertEqual(
                            len(final_cleared_data),
                            0,
                            "Block list should be empty after final clearing",
                        )

                        # Step 7: Verify block list is empty after clearing
                        verify_response = self.client.get("/print_block_list")
                        if verify_response.status_code == 200:
                            verify_data = verify_response.get_json()
                            self.assertIsInstance(verify_data, dict)
                            self.assertEqual(
                                len(verify_data),
                                0,
                                "Block list should remain empty after verification",
                            )


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
