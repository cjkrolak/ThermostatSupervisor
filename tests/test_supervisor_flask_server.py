"""Unit tests for supervisor_flask_server.py without network or thermostat access."""

# built-in imports
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

# third-party imports

# local imports
from src import supervisor_flask_server as sfs
from src import utilities as util
from tests import unit_test_common as utc


class IntegrationTest(utc.UnitTest):
    """Test registered supervisor routes with mocked subprocess output."""

    def setUp(self) -> None:
        """Use the routed application and isolate mutable supervisor state."""
        super().setUp()
        self.app = sfs.app
        self.enterContext(patch.dict(self.app.config, TESTING=True))
        self.enterContext(patch.object(sfs, "argv", utc.unit_test_argv))
        self.enterContext(patch.object(sfs.sup, "argv", []))
        self.enterContext(patch.object(sfs.api, "uip"))
        # Avoid rate-limit state leaking between repeated route tests.
        self.enterContext(patch.object(sfs.limiter, "enabled", False))
        self.mock_popen = self.enterContext(patch.object(sfs, "Popen"))
        self.mock_popen.return_value.__enter__.return_value.stdout = [
            "supervisor <output>\n"
        ]
        self.client = self.app.test_client()

    def test_supervisor_flask_server(self) -> None:
        """Confirm the browser URL resolves to the registered data endpoint."""
        path = urlsplit(sfs.flask_url).path
        self.assertEqual(path, "/data")
        with self.client.get(path, buffered=True) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "text/html")
            self.assertIn(
                f"<title>{utc.unit_test_argv[1]} thermostat zone "
                f"{utc.unit_test_argv[2]}, {utc.unit_test_argv[7]} "
                "measurements</title>",
                response.get_data(as_text=True),
            )

    def test_run_supervise_response(self) -> None:
        """Confirm the route passes runtime overrides to the subprocess."""
        with self.client.get("/data", buffered=True) as response:
            self.assertEqual(response.status_code, 200)
        command = self.mock_popen.call_args.args[0]
        self.assertEqual(
            command,
            [
                sys.executable,
                "-u",
                "-m",
                "src.supervise",
                "--thermostat_type=emulator",
                "--zone=0",
                "--poll_time=19",
                "--connection_time=359",
                "--tolerance=3",
                "--target_mode=OFF_MODE",
                "--measurements=2",
            ],
        )

    def test_wsgi_and_query_arguments_are_not_forwarded(self) -> None:
        """Ignore server process and HTTP query arguments under WSGI."""
        with patch.object(sfs, "argv", []), patch.object(
            sys, "argv", ["gunicorn", "--workers", "4"]
        ):
            with self.client.get("/data?args=--help", buffered=True) as response:
                self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.mock_popen.call_args.args[0],
            [sys.executable, "-u", "-m", "src.supervise"],
        )

    def test_named_arguments_are_canonicalized(self) -> None:
        """Recognized named options are emitted as separate fixed-name values."""
        args = ["server", "-t", "emulator", "--zone=0", "-n", "2"]
        with patch.object(sfs, "argv", args):
            with self.client.get("/data", buffered=True) as response:
                self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.mock_popen.call_args.args[0][4:],
            ["--thermostat_type=emulator", "--zone=0", "--measurements=2"],
        )

    def test_default_thermostat_with_positional_zone(self) -> None:
        """Preserve the supervisor's implicit default thermostat syntax."""
        command = sfs._supervisor_command(["0", "19"])
        self.assertEqual(
            command[4:],
            ["--thermostat_type=emulator", "--zone=0", "--poll_time=19"],
        )

    def test_invalid_arguments_never_start_process(self) -> None:
        """Reject unknown options, option injection and invalid values."""
        for args in (
            ["--unknown"],
            ["-n", "--help"],
            ["-n", "not-a-number"],
            ["-t", "emulator;echo injected"],
            ["-m", "OFF_MODE;echo injected"],
            ["emulator"] * 9,
            ["-f", "../outside.ini"],
        ):
            with self.subTest(args=args), patch.object(sfs, "argv", ["server"] + args):
                with self.client.get("/data", buffered=True) as response:
                    self.assertEqual(response.status_code, 400)
                self.mock_popen.assert_not_called()

    def test_input_file_is_bound_to_option_and_confined(self) -> None:
        """Allow local filenames with spaces while rejecting escaping symlinks."""
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as directory:
            path = Path(directory)
            local = path / "config with spaces.ini"
            local.touch()
            link = path / "escape.ini"
            link.symlink_to(Path(directory).parent.parent / "outside.ini")
            command = sfs._supervisor_command(["-f", str(local)])
            self.assertEqual(command[4:], [f"--input_file={local.resolve()}"])
            with self.assertRaises(ValueError):
                sfs._supervisor_command(["--input_file", str(link)])

    def test_input_file_is_used_by_route(self) -> None:
        """Keep supported input-file configuration working through the route."""
        with patch.object(sfs, "argv", ["server", "-f", utc.unit_test_argv_file]):
            with self.client.get("/data", buffered=True) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn("7 measurements", response.get_data(as_text=True))
        self.assertEqual(
            self.mock_popen.call_args.args[0][4:],
            [f"--input_file={Path(utc.unit_test_argv_file).resolve()}"],
        )

    def test_run_supervise_output(self) -> None:
        """Confirm streamed output is rendered and HTML-escaped."""
        with self.client.get("/data", buffered=True) as response:
            content = response.get_data(as_text=True)
            self.assertIn("<code>supervisor &lt;output&gt;</code>", content)
            self.assertIn("<br>\n", content)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
