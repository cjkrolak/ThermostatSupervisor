"""
Unit test module for utilities.py.
"""

# built-in imports
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

# third-party imports

# local imports
from src import environment as env
from src import utilities as util
from tests import unit_test_common as utc


class FileAndLoggingTests(utc.UnitTest):
    """Test functions related to logging functions."""

    def setUp(self):
        super().setUp()
        util.log_msg.file_name = "unit_test.txt"  # type: ignore[attr-defined]

    def _capture_streams(self, callback):
        """Capture stdout and stderr while running a callback."""
        stdout_buffer = StringIO()
        stderr_buffer = StringIO()
        with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
            callback()
        return stdout_buffer.getvalue(), stderr_buffer.getvalue()

    def test_retry_summaries_point_to_full_capture(self) -> None:
        """Summaries identify the file containing each full retry message."""
        messages = [
            "execute_with_extended_retries: starting operation",
            "execute_with_extended_retries: trial 1 of 5",
            "execute_with_extended_retries: trial 1",
            "execute_with_extended_retries: other progress",
            "WARNING: exception on trial 1",
            "Traceback (most recent call last):\nexception details",
            "ERROR: exhausted 5 retries during operation",
            "<html>error details</html>",
        ]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(util, "FILE_PATH", directory):
                capture_path = os.path.abspath(
                    util.get_full_file_path(util.STDOUT_CAPTURE_FILE)
                )
                for message in messages:
                    with self.subTest(message=message):
                        stdout, _ = self._capture_streams(
                            lambda message=message: util.log_msg(
                                message, util.DUAL_STREAM_LOG
                            )
                        )
                        self.assertIn(capture_path, stdout)
                        with open(capture_path, encoding="utf-8") as capture:
                            self.assertIn(message, capture.read())

    def test_failed_capture_prints_full_message(self) -> None:
        """A failed capture prints details rather than a misleading file reference."""
        message = "Traceback (most recent call last):\nexception details"
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(util, "FILE_PATH", directory):
                with patch.object(
                    util, "manage_stdout_capture_file", return_value=False
                ):
                    stdout, _ = self._capture_streams(
                        lambda: util.log_msg(message, util.DUAL_STREAM_LOG)
                    )
        self.assertIn(message, stdout)
        self.assertNotIn("full traceback in log file", stdout)

    def test_log_msg_create_folder(self):
        """
        Confirm log_msg() will create folder if needed
        """
        # override data file path
        path_backup = util.FILE_PATH
        util.FILE_PATH = ".//unittest_data"

        file_name = "unit_test.txt"
        full_path = util.get_full_file_path(file_name)
        try:
            # remove directory if it already exists
            if os.path.exists(util.FILE_PATH):
                shutil.rmtree(util.FILE_PATH)

            # write to file and path that does not exist
            test_msg1 = "first test message from unit test"
            return_buffer = util.log_msg(
                test_msg1, mode=util.BOTH_LOG, file_name=file_name
            )
            self.assertEqual(return_buffer["status"], util.NO_ERROR)

            # confirm file exists
            file_size_bytes = os.path.getsize(full_path)
            self.assertGreater(file_size_bytes, 30)
        finally:
            # remove the directory
            shutil.rmtree(util.FILE_PATH)
            # restore original data file name
            util.FILE_PATH = path_backup

    def test_log_msg_write(self):
        """
        Confirm log_msg() can write and append to file.
        """
        file_name = "unit_test.txt"
        full_path = util.get_full_file_path(file_name)

        # delete unit test file if it exists
        self.delete_test_file(full_path)

        # write to file that does not exist
        test_msg1 = "first test message from unit test"
        return_buffer = util.log_msg(test_msg1, mode=util.BOTH_LOG, file_name=file_name)
        self.assertEqual(return_buffer["status"], util.NO_ERROR)

        # confirm file exists
        file_size_bytes = os.path.getsize(full_path)
        self.assertGreater(file_size_bytes, 30)

        # append to file that does exist
        test_msg2 = "second test message from unit test"
        return_buffer = util.log_msg(test_msg2, mode=util.BOTH_LOG, file_name=file_name)
        self.assertEqual(return_buffer["status"], util.NO_ERROR)

        # confirm file exists
        file_size_bytes = os.path.getsize(full_path)
        # file size estimate differs per platform, need to refine
        # self.assertEqual(file_size_bytes,
        #                 test_msg1_length + test_msg2_length)
        self.assertGreater(file_size_bytes, 60)

    def test_log_msg_modes(self):
        """
        Confirm log_msg modes work correctly.
        """
        print(f"keys={util.log_modes.keys()}")
        print(f"max range={range(max(util.log_modes.keys()))}")
        for mode in range(max(util.log_modes.keys()) * 2):
            print(f"testing log mode: '{mode}': {mode:04b}")
            mode_msg = util.log_modes.get(mode, "undefined combination")
            log_msg = f"to log mode '{mode}': {mode_msg}"
            print(f"printing '{log_msg}' to console")
            util.log_msg(f"logging '{log_msg}'", mode, func_name=1)

    def test_sanitize_log_message_redacts_sensitive_values(self):
        """_sanitize_log_message masks common secret-bearing fields."""
        bearer_token = "abc" + "123"
        password_value = "secret" + "123"
        refresh_token = "rtok" + "456"
        twofa_code = "123" + "456"
        access_token = "tok" + "789"
        private_key_value = "private" + "-key-material"
        pem_private_key = (
            "-----BEGIN "
            + "PRIVATE KEY-----\n"
            + "pem-placeholder\n"
            + "-----END "
            + "PRIVATE KEY-----"
        )
        spaced_private_key_value = "spaced" + "-key-material"
        msg = (
            "Authorization"
            + ": Bearer "
            + bearer_token
            + " "
            + "password"
            + "="
            + password_value
            + ' refresh_token: "'
            + refresh_token
            + '" 2FA code: '
            + twofa_code
            + ' "access_token": "'
            + access_token
            + '" private_key="'
            + private_key_value
            + '" "private key": "'
            + pem_private_key
            + '" private key="'
            + spaced_private_key_value
            + '"'
        )

        sanitized_msg = util._sanitize_log_message(msg)

        self.assertNotIn(bearer_token, sanitized_msg)
        self.assertNotIn(password_value, sanitized_msg)
        self.assertNotIn(refresh_token, sanitized_msg)
        self.assertNotIn(twofa_code, sanitized_msg)
        self.assertNotIn(access_token, sanitized_msg)
        self.assertNotIn(private_key_value, sanitized_msg)
        self.assertNotIn(pem_private_key, sanitized_msg)
        self.assertNotIn(spaced_private_key_value, sanitized_msg)
        self.assertIn("Authorization: ******", sanitized_msg)
        self.assertIn("******", sanitized_msg)
        self.assertIn('refresh_token: "******"', sanitized_msg)
        self.assertIn("2FA code: ******", sanitized_msg)
        self.assertIn('"access_token": "******"', sanitized_msg)
        self.assertIn('private_key="******"', sanitized_msg)
        self.assertIn('"private key": "******"', sanitized_msg)
        self.assertIn('private key="******"', sanitized_msg)

    def test_log_msg_redacts_sensitive_values_in_stdout_and_file(self):
        """log_msg writes redacted sensitive values to stdout and data logs."""
        file_name = "unit_test_redacted.txt"
        original_file_path = util.FILE_PATH
        temp_dir = tempfile.mkdtemp()
        util.FILE_PATH = temp_dir
        full_path = util.get_full_file_path(file_name)
        password_value = "secret" + "123"
        refresh_token = "rtok" + "456"
        private_key_value = "private" + "-key-material"
        pem_private_key = (
            "-----BEGIN "
            + "PRIVATE KEY-----\n"
            + "pem-placeholder\n"
            + "-----END "
            + "PRIVATE KEY-----"
        )
        msg = (
            "password"
            + "="
            + password_value
            + " "
            + "refresh_token"
            + "="
            + refresh_token
            + " private_key="
            + private_key_value
            + ' private key="'
            + pem_private_key
            + '"'
        )

        try:
            stdout, stderr = self._capture_streams(
                lambda: util.log_msg(msg, mode=util.BOTH_LOG, file_name=file_name)
            )

            self.assertIn("******", stdout)
            self.assertIn("refresh_token=******", stdout)
            self.assertIn("private_key=******", stdout)
            self.assertIn('private key="******"', stdout)
            self.assertNotIn(password_value, stdout)
            self.assertNotIn(refresh_token, stdout)
            self.assertNotIn(private_key_value, stdout)
            self.assertNotIn(pem_private_key, stdout)
            self.assertEqual("", stderr)

            with open(full_path, encoding="utf-8") as file_handle:
                file_contents = file_handle.read()

            self.assertIn("******", file_contents)
            self.assertIn("refresh_token=******", file_contents)
            self.assertIn("private_key=******", file_contents)
            self.assertIn('private key="******"', file_contents)
            self.assertNotIn(password_value, file_contents)
            self.assertNotIn(refresh_token, file_contents)
            self.assertNotIn(private_key_value, file_contents)
            self.assertNotIn(pem_private_key, file_contents)
        finally:
            util.FILE_PATH = original_file_path
            shutil.rmtree(temp_dir)

    def test_dual_stream_capture_file_redacts_sensitive_values(self):
        """DUAL_STREAM_LOG stores redacted values in the capture file."""
        original_file_path = util.FILE_PATH
        temp_dir = tempfile.mkdtemp()
        util.FILE_PATH = temp_dir
        capture_file = util.get_full_file_path(util.STDOUT_CAPTURE_FILE)
        bearer_token = "abc" + "123"
        client_secret = "secret" + "789"
        msg = (
            "Authorization"
            + ": Bearer "
            + bearer_token
            + " "
            + "client_secret"
            + "="
            + client_secret
        )

        try:
            stdout, stderr = self._capture_streams(
                lambda: util.log_msg(msg, mode=util.DUAL_STREAM_LOG)
            )

            self.assertIn("Authorization: ******", stdout)
            self.assertIn("client_secret=******", stdout)
            self.assertNotIn(bearer_token, stdout)
            self.assertNotIn(client_secret, stdout)
            self.assertEqual("", stderr)

            with open(capture_file, encoding="utf-8") as file_handle:
                file_contents = file_handle.read()

            self.assertIn("Authorization: ******", file_contents)
            self.assertIn("client_secret=******", file_contents)
            self.assertNotIn(bearer_token, file_contents)
            self.assertNotIn(client_secret, file_contents)
        finally:
            util.FILE_PATH = original_file_path
            shutil.rmtree(temp_dir)

    def test_get_file_size_bytes(self):
        """
        Confirm get_file_size_bytes() works as expected.
        """
        full_path = __file__  # this file

        # assuming file exists, should return non-zero value
        result = util.get_file_size_bytes(full_path)
        self.assertTrue(
            result > 0, f"file size for existing file is {result}, expected > 0"
        )

        # bogus file, should return zero value
        result = util.get_file_size_bytes("bogus.123")
        self.assertTrue(
            result == 0, f"file size for bogus file is {result}, expected == 0"
        )

    def test_log_rotate_file(self):
        """
        Confirm log_rotate_file() works as expected.
        """
        file_name = "unit_test.txt"
        full_path = util.get_full_file_path(file_name)
        file_size_bytes = util.get_file_size_bytes(full_path)

        # check while under max limit, should not rotate file
        file_size_bytes_same = util.log_rotate_file(
            full_path, file_size_bytes, file_size_bytes + 1
        )
        self.assertEqual(
            file_size_bytes,
            file_size_bytes_same,
            f"log_rotate_file under max limit, file size should "
            f"not change, expected size={file_size_bytes}, actual"
            f" size={file_size_bytes_same}",
        )

        # check while above max limit, should rotate file and return 0
        file_size_bytes_new = util.log_rotate_file(
            full_path, file_size_bytes, file_size_bytes - 1
        )
        expected_size = 0
        self.assertEqual(
            expected_size,
            file_size_bytes_new,
            f"log_rotate_file above max limit, file size should "
            f"be reset to 0, expected size={expected_size}, "
            f"actual size={file_size_bytes_new}",
        )

    def test_write_to_file(self):
        """
        Verify write_to_file() function.
        """
        file_name = "unit_test.txt"
        full_path = util.get_full_file_path(file_name)

        # delete unit test file if it exists
        self.delete_test_file(full_path)

        # test message
        msg = "unit test bogus message"
        print(f"test message={util.utf8len(msg)} bytes")

        # write to non-existing file, bytes written + EOF == bytes read
        bytes_written = util.write_to_file(full_path, 0, msg)
        bytes_expected = bytes_written + [0, 1][env.is_windows_environment()]
        bytes_present = util.get_file_size_bytes(full_path)
        self.assertEqual(
            bytes_expected,
            bytes_present,
            f"writing to non-existent file, bytes written="
            f"{bytes_expected}, file size={bytes_present}",
        )

        # write to existing file with reset, bytes written == bytes read
        bytes_written = util.write_to_file(full_path, 0, msg)
        bytes_expected = bytes_written + [0, 1][env.is_windows_environment()]
        bytes_present = util.get_file_size_bytes(full_path)
        self.assertEqual(
            bytes_expected,
            bytes_present,
            f"writing to existing file with override option, "
            f"bytes written={bytes_expected}, "
            f"file size={bytes_present}",
        )

        # write to existing file, bytes written < bytes read
        file_size_bytes = util.get_file_size_bytes(full_path)
        bytes_written = util.write_to_file(full_path, file_size_bytes, msg)
        bytes_expected = (
            bytes_written + file_size_bytes + [0, 1][env.is_windows_environment()]
        )
        bytes_present = util.get_file_size_bytes(full_path)
        self.assertEqual(
            bytes_expected,
            bytes_present,
            f"writing to existent file, bytes "
            f"expected={bytes_expected}, "
            f"file size={bytes_present}",
        )

    def test_get_full_file_path(self):
        """
        Verify get_full_file_path() function.
        """
        file_name = "dummy.txt"
        full_path = util.get_full_file_path(file_name)
        expected_value = util.FILE_PATH + "//" + file_name
        print(f"full path={full_path}")
        self.assertEqual(
            expected_value, full_path, f"expected={expected_value}, actual={full_path}"
        )

    def delete_test_file(self, full_path):
        """Delete the test file.

        inputs:
            full_path(str): full file path
        returns:
            (bool): True if file was deleted, False if it did not exist.
        """
        try:
            os.remove(full_path)
            print(f"unit test file '{full_path}' deleted.")
            return True
        except FileNotFoundError:
            print(f"unit test file '{full_path}' did not exist.")
            return False


class MetricsTests(utc.UnitTest):
    """Test functions related temperature/humidity metrics."""

    def setUp(self):
        super().setUp()
        util.log_msg.file_name = "unit_test.txt"  # type: ignore[attr-defined]

    def _verify_temp_value_with_units(self, test_case, precision, disp_unit):
        """Helper to verify temperature value formatting."""
        print(
            f"test case: value={test_case}, precision="
            f"{precision}, units={disp_unit}"
        )
        if test_case is None:
            formatted = "None"
        elif "°" in str(test_case):
            # pass-thru for already formatted values
            formatted = f"{test_case}"
        else:
            if isinstance(test_case, str):
                formatted = f"{float(test_case):.{precision}f}"
            else:
                formatted = f"{test_case:.{precision}f}"
        if "°" in str(test_case):
            # pass-thru for already formatted values
            expected_val = f"{test_case}"
        else:
            expected_val = f"{formatted}°{disp_unit}"
        actual_val = util.temp_value_with_units(test_case, disp_unit, precision)
        self.assertEqual(
            expected_val,
            actual_val,
            f"test case: {test_case}, expected_val="
            f"{expected_val}, actual_val="
            f"{actual_val}",
        )

    def test_temp_value_with_units(self):
        """Verify function attaches units as expected."""

        for test_case in [44, -1, 101, 2, "13", "-13", None, "13°F"]:
            for precision in [0, 1, 2]:
                for disp_unit in ["F", "c"]:
                    self._verify_temp_value_with_units(test_case, precision, disp_unit)

        # test failing case
        with self.assertRaises(ValueError):
            util.temp_value_with_units(-13, "bogus", 1)

    def test_humidity_value_with_units(self):
        """Verify function attaches units as expected."""

        test_cases = [44, -1, 101, 2, "13", "-13", None, "45%RH"]
        precisions = [0, 1, 2]
        disp_units = ["RH"]

        for test_case in test_cases:
            for precision in precisions:
                for disp_unit in disp_units:
                    print(
                        f"test case: value={test_case}, precision="
                        f"{precision}, units={disp_unit}"
                    )

                    expected_val = self._format_humidity_value(
                        test_case, precision, disp_unit
                    )

                    actual_val = util.humidity_value_with_units(
                        test_case, disp_unit, precision
                    )
                    print(f"expected={expected_val}, actual={actual_val}")
                    self.assertEqual(
                        expected_val,
                        actual_val,
                        f"test case: {test_case}, expected_val="
                        f"{expected_val}, type {type(expected_val)}, actual_val="
                        f"{actual_val}, type {type(actual_val)}",
                    )

        # test failing case
        with self.assertRaises(ValueError):
            util.humidity_value_with_units(-13, "bogus", 1)

    def _format_humidity_value(self, test_case, precision, disp_unit):
        """Helper function to format humidity values."""
        if test_case is None:
            return "None"  # cast to string
        elif "%" in str(test_case):
            return f"{test_case}"
        else:
            if isinstance(test_case, str):
                formatted = f"{float(test_case):.{precision}f}"
            else:
                formatted = f"{test_case:.{precision}f}"
            return f"{formatted}%{disp_unit}"

    def test_c_to_f(self):
        """Verify C to F calculations."""

        # int and float cases
        for tempc in [0, -19, 34, 101, -44.1, None]:
            tempf = util.c_to_f(tempc)
            if tempc is None:
                expected_tempf = None  # pass-thru
            else:
                expected_tempf = tempc * 9.0 / 5 + 32
            self.assertEqual(
                expected_tempf,
                tempf,
                f"test case {tempc}: expected={expected_tempf}, actual={tempf}",
            )

        # verify exception cases
        for tempc in ["0", "", "*"]:
            with self.assertRaises(TypeError):
                util.c_to_f(tempc)  # noqa: PLR0133

    def test_f_to_c(self):
        """Verify F to C calculations."""

        # int and float cases
        for tempf in [0, -19, 34, 101, -44.1, None]:
            tempc = util.f_to_c(tempf)
            if tempf is None:
                expected_tempc = None  # pass-thru
            else:
                expected_tempc = (tempf - 32) * 5 / 9.0
            self.assertEqual(
                expected_tempc,
                tempc,
                f"test case {tempf}: expected={expected_tempc}, actual={tempc}",
            )

        # verify exception case
        for tempf in ["0", "", "*"]:
            with self.assertRaises(TypeError):
                util.f_to_c(tempf)  # noqa: PLR0133
            # self.assertEqual(expected_tempc, tempc, "test case %s: "
            #                  "expected=%s, actual=%s" %
            #                  (tempf, expected_tempc, tempc))


class MiscTests(utc.UnitTest):
    """Miscellaneous util tests."""

    def setUp(self):
        super().setUp()
        util.log_msg.file_name = "unit_test.txt"  # type: ignore[attr-defined]

    def test_get_function_name(self):
        """
        Confirm get_function_name works as expected.
        """
        for test in range(1, 4):
            print(f"get_function_name({test})={util.get_function_name(test)}")

        # default
        test = "<default>"
        print(f"testing util.get_function_name({test})")
        ev_1 = "test_get_function_name"
        result_1 = util.get_function_name()
        print(f"get_function_name({test})={result_1}")
        self.assertEqual(ev_1, result_1, f"expected={ev_1}, actual={result_1}")

        # test 1
        test = 1
        print(f"testing util.get_function_name({test})")
        ev_1 = "test_get_function_name"
        result_1 = util.get_function_name(test)
        print(f"get_function_name({test})={result_1}")
        self.assertEqual(
            ev_1, result_1, f"test{test}: expected={ev_1}, actual={result_1}"
        )

        # test 2
        test = 2
        print(f"testing util.get_function_name({test})")
        ev_1 = [
            "patched",  # mock patch decorator
        ]
        result_1 = util.get_function_name(test)
        print(f"get_function_name({test})={result_1}")
        self.assertTrue(
            result_1 in ev_1,
            f"test{test}: expected values={ev_1}, actual={result_1}",
        )

        # test 3
        test = 3
        print(f"testing util.get_function_name({test})")
        ev_1 = [
            "run",  # Linux
            "_callTestMethod",  # windows
        ]
        result_1 = util.get_function_name(test)
        print(f"get_function_name({test})={result_1}")
        self.assertTrue(
            result_1 in ev_1,
            f"test{test}: expected values={ev_1}, actual={result_1}",
        )

    def test_utf8len(self):
        """
        Verify utf8len().
        """
        for test_case in ["A", "BB", "ccc", "dd_d"]:
            print(f"testing util.utf8len({test_case})")
            expected_value = 1 * len(test_case)
            actual_value = util.utf8len(test_case)
            self.assertEqual(
                expected_value,
                actual_value,
                f"expected={expected_value}, actual={actual_value}",
            )

    def test_get_key_from_value(self):
        """Verify get_key_from_value()."""
        base_test_dict = {"A": 1, "B": 2, "C": 1}
        dict_test_dict = {"E": 4, "F": 5, "G": 6}
        test_dict = {}
        test_dict = base_test_dict  # add simple elements
        test_dict.update({"D": dict_test_dict})  # type: ignore[arg-type]
        test_dict.update({"L": [7, 8, 9, 10]})  # type: ignore[arg-type]
        print(f"test_dict={test_dict}")

        # test keys with distinctvalue, determinant case
        test_case = 2
        expected_val = ["B"]
        actual_val = util.get_key_from_value(test_dict, test_case)
        self.assertTrue(
            actual_val in expected_val,
            f"test case: {test_case}, expected_val={expected_val},"
            f" actual_val={actual_val}",
        )

        # test keys with same value, indeterminant case
        test_case = 1
        expected_val = ["A", "C"]
        actual_val = util.get_key_from_value(test_dict, test_case)
        self.assertTrue(
            actual_val in expected_val,
            f"test case: {test_case}, expected_val={expected_val},"
            f" actual_val={actual_val}",
        )

        # test keys with dictionary as value, search key
        test_case = "G"
        expected_val = ["D"]
        actual_val = util.get_key_from_value(test_dict, test_case)
        self.assertTrue(
            actual_val in expected_val,
            f"test case: {test_case}, expected_val={expected_val},"
            f" actual_val={actual_val}",
        )

        # test keys with dictionary as value, search value
        test_case = 6
        expected_val = ["D"]
        actual_val = util.get_key_from_value(test_dict, test_case)
        self.assertTrue(
            actual_val in expected_val,
            f"test case: {test_case}, expected_val={expected_val},"
            f" actual_val={actual_val}",
        )

        # test keys with list as value
        test_case = 10
        expected_val = ["L"]
        actual_val = util.get_key_from_value(test_dict, test_case)
        self.assertTrue(
            actual_val in expected_val,
            f"test case: {test_case}, expected_val={expected_val},"
            f" actual_val={actual_val}",
        )

        # test key not found
        with self.assertRaises(KeyError):
            print("attempting to input bad dictionary key, expect exception...")
            util.get_key_from_value(test_dict, "bogus_value")  # noqa: PLR0133

        # unsupported datatype
        test_dict.update({"NoneKey": None})  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            print(
                "attempting to input unsupported datatype, "
                "expect TypeError exception..."
            )
            util.get_key_from_value(test_dict, None)  # noqa: PLR0133

    def test_is_host_on_local_net(self):
        """
        Verify is_host_on_local_net() runs as expected.

        Test cases need to be site-agnostic or require some type
        of filtering to ensure they pass regardless of which LAN
        this test is running from.

        util.is_host_on_local_net is not reliable when passing
        in an IP address so most test cases are for hostname only.
        """
        test_cases = [
            # [host_name, ip_address, expected_result]
            # "testwifi.here" (Google wifi router) is excluded: some DNS
            # resolvers (e.g. Azure DevOps) resolve unknown hosts to a
            # parking IP, so the result is not site-agnostic.
            ["bogus_host", "192.168.86.145", False],  # bogus host
            ["bogus_host", None, False],  # bogus host without IP
            # ["dns.google", "8.8.8.8", True],  # should pass everywhere
            ["dns9.quad9.net", "9.9.9.9", True],  # quad9
        ]

        for test_case in test_cases:
            print(
                f"testing for '{test_case[0]}' at {test_case[1]}, expect "
                f"{test_case[2]}"
            )
            result, ip_address = util.is_host_on_local_net(
                test_case[0], test_case[1], True
            )
            # verify IP length returned
            if result:
                ip_length_symbol = ">="
                ip_length_min = 7
                self.assertTrue(
                    len(ip_address) >= ip_length_min,  # type: ignore[arg-type]
                    f"ip_address returned ({ip_address}) did not "
                    f"meet length expectations ("
                    f"{ip_length_symbol + str(ip_length_min)})",
                )
            else:
                self.assertTrue(
                    ip_address is None,
                    f"ip_address returned ({ip_address}) is not None",
                )

            # verify expected result
            self.assertEqual(
                result,
                test_case[2],
                f"test_case={test_case[0]}, expected="
                f"{test_case[2]}, actual={result}",
            )

    def test_is_host_on_local_net_additional_coverage(self):
        """Additional tests for is_host_on_local_net to improve coverage."""
        import socket
        from unittest.mock import patch

        # Test socket.herror exception path when IP is provided
        with patch("socket.gethostbyaddr") as mock_gethostbyaddr:
            mock_gethostbyaddr.side_effect = socket.herror("DNS name not set")

            result, ip = util.is_host_on_local_net("test_host", "192.168.1.1")
            self.assertFalse(result)
            self.assertIsNone(ip)

        # Test successful hostname to IP resolution with verbose output
        with patch("socket.gethostbyname") as mock_gethostbyname:
            with patch("builtins.print") as mock_print:
                mock_gethostbyname.return_value = "192.168.1.1"

                result, ip = util.is_host_on_local_net("test_host", verbose=True)

                self.assertTrue(result)
                self.assertEqual(ip, "192.168.1.1")
                mock_print.assert_called_with(
                    "host test_host found at 192.168.1.1 on local net"
                )

        # Test hostname resolution failure with verbose output
        with patch("socket.gethostbyname") as mock_gethostbyname:
            with patch("builtins.print") as mock_print:
                mock_gethostbyname.side_effect = socket.gaierror(
                    "Name resolution failed"
                )

                result, ip = util.is_host_on_local_net("bogus_host", verbose=True)

                self.assertFalse(result)
                self.assertIsNone(ip)

        # Test successful IP and hostname match
        with patch("socket.gethostbyaddr") as mock_gethostbyaddr:
            mock_gethostbyaddr.return_value = ("test_host", [], ["192.168.1.1"])

            result, ip = util.is_host_on_local_net("test_host", "192.168.1.1")

            self.assertTrue(result)
            self.assertEqual(ip, "192.168.1.1")

        # Test hostname mismatch with IP lookup
        with patch("socket.gethostbyaddr") as mock_gethostbyaddr:
            with patch("builtins.print") as mock_print:
                mock_gethostbyaddr.return_value = (
                    "different_host",
                    [],
                    ["192.168.1.1"],
                )

                result, ip = util.is_host_on_local_net("expected_host", "192.168.1.1")

                self.assertFalse(result)
                self.assertIsNone(ip)
                expected_msg = (
                    "DEBUG: expected host=expected_host, "
                    "actual host=('different_host', [], "
                    "['192.168.1.1'])"
                )
                mock_print.assert_called_with(expected_msg)


class SummaryMessageHelperTests(utc.UnitTest):
    """Tests for helper functions extracted from _create_summary_message."""

    def test_extract_token_after_found(self):
        """_extract_token_after returns token when marker is present."""
        parts = ["WARNING:", "exception", "on", "trial", "3", "of", "5"]
        result = util._extract_token_after(parts, "trial", offset=1)
        self.assertEqual(result, "3")

    def test_extract_token_after_not_found(self):
        """_extract_token_after returns empty string when marker is absent."""
        parts = ["no", "marker", "here"]
        result = util._extract_token_after(parts, "trial", offset=1)
        self.assertEqual(result, "")

    def test_extract_token_after_marker_at_end(self):
        """_extract_token_after returns empty string when marker is the last token."""
        parts = ["word", "trial"]
        result = util._extract_token_after(parts, "trial", offset=1)
        self.assertEqual(result, "")

    def test_extract_token_after_offset_two(self):
        """_extract_token_after supports arbitrary offset values."""
        parts = ["Delaying", "30", "seconds", "prior"]
        result = util._extract_token_after(parts, "Delaying", offset=2)
        self.assertEqual(result, "seconds")

    def test_summarize_retry_progress_starting(self):
        """_summarize_retry_progress handles 'starting' messages."""
        msg = "execute_with_extended_retries starting"
        result = util._summarize_retry_progress(msg)
        self.assertIn("Starting retry sequence", result)

    def test_summarize_retry_progress_trial_with_total(self):
        """_summarize_retry_progress formats trial progress with total."""
        msg = "execute_with_extended_retries trial 2 of 5 ..."
        result = util._summarize_retry_progress(msg)
        self.assertIn("2 of 5", result)

    def test_summarize_retry_progress_trial_without_total(self):
        """_summarize_retry_progress falls back when 'of' total is missing."""
        msg = "execute_with_extended_retries trial 2"
        result = util._summarize_retry_progress(msg)
        self.assertIn("[Retry] Operation in progress", result)

    def test_summarize_retry_progress_generic(self):
        """_summarize_retry_progress returns generic message otherwise."""
        msg = "execute_with_extended_retries something_else"
        result = util._summarize_retry_progress(msg)
        self.assertIn("[Retry] Operation in progress", result)

    def test_first_line_summary_short(self):
        """_first_line_summary returns first line unchanged when short."""
        msg = "short message"
        result = util._first_line_summary(msg)
        self.assertEqual(result, "short message")

    def test_first_line_summary_multiline(self):
        """_first_line_summary returns only the first line."""
        msg = "first line\nsecond line\nthird line"
        result = util._first_line_summary(msg)
        self.assertEqual(result, "first line")

    def test_first_line_summary_long_line_truncated(self):
        """_first_line_summary truncates lines longer than 80 characters."""
        long_line = "x" * 90
        result = util._first_line_summary(long_line)
        self.assertTrue(result.endswith("..."))
        self.assertEqual(len(result), 80)

    def test_first_line_summary_exactly_80_chars(self):
        """_first_line_summary does not truncate exactly 80-character lines."""
        line = "y" * 80
        result = util._first_line_summary(line)
        self.assertEqual(result, line)
        self.assertFalse(result.endswith("..."))

    def test_create_summary_message_retry_exception(self):
        """_create_summary_message handles 'WARNING: exception on trial'."""
        msg = "WARNING: exception on trial 3 something"
        result = util._create_summary_message(msg)
        self.assertIn("[Retry]", result)
        self.assertIn("trial 3", result)

    def test_create_summary_message_traceback(self):
        """_create_summary_message summarizes Traceback messages."""
        msg = "Traceback (most recent call last):\n  File ...\nException"
        result = util._create_summary_message(msg)
        self.assertIn("[Error]", result)

    def test_create_summary_message_html(self):
        """_create_summary_message summarizes HTML error responses."""
        msg = "<html><body>Error</body></html>"
        result = util._create_summary_message(msg)
        self.assertIn("[Response]", result)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
