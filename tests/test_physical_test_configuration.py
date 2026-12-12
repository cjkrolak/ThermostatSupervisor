"""Tests for physical integration test opt-in configuration."""

# built-in imports
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# third-party imports

# local imports
from src import environment as env
from src import utilities as util
from tests import unit_test_common as utc

FLAGS = (
    "ENABLE_HONEYWELL_TESTS",
    "ENABLE_KUMOCLOUD_TESTS",
    "ENABLE_KUMOLOCAL_TESTS",
    "ENABLE_MMM_TESTS",
    "ENABLE_SHT31_TESTS",
    "ENABLE_BLINK_TESTS",
    "ENABLE_NEST_TESTS",
)


class PhysicalTestConfigurationTest(unittest.TestCase):
    """Verify opt-ins are independent and fail closed."""

    def test_explicit_truthy_values(self) -> None:
        """Only recognized values enable an endpoint."""
        for value, expected in (
            ("true", True),
            (" YES ", True),
            ("1", True),
            ("On", True),
            ("false", False),
            ("", False),
            ("$(ENABLE_HONEYWELL_TESTS)", False),
            ("invalid", False),
        ):
            with self.subTest(value=value), patch.object(
                env, "get_env_variable", return_value={"value": value}
            ):
                self.assertEqual(utc.physical_tests_enabled(FLAGS[0]), expected)

    def test_integration_skip_messages_are_standardized(self) -> None:
        """Check disabled-device reasons independently of the caller's settings."""
        cases = (
            (
                "honeywell",
                "FunctionalIntegrationTest",
                "Honeywell integration tests are disabled",
            ),
            (
                "kumocloud",
                "FunctionalIntegrationTest",
                "KumoCloud integration tests are disabled",
            ),
            (
                "kumolocal",
                "FunctionalIntegrationTest",
                "Kumo Local integration tests are disabled",
            ),
            ("mmm", "FunctionalIntegrationTest", "3M50 integration tests are disabled"),
            (
                "sht31",
                "FunctionalIntegrationTest",
                "SHT31 integration tests are disabled",
            ),
            (
                "sht31_flask_server",
                "IntegrationTest",
                "SHT31 integration tests are disabled",
            ),
            (
                "sht31_flask_server",
                "TestSht31FlaskClientAzure",
                "SHT31 integration tests are disabled",
            ),
            (
                "blink",
                "FunctionalIntegrationTest",
                "Blink integration tests are disabled",
            ),
            (
                "nest",
                "FunctionalIntegrationTest",
                "Nest integration tests are disabled",
            ),
        )
        code = (
            "import importlib, json, sys; from unittest.mock import patch; "
            "from tests import unit_test_common as utc; "
            f"patch.multiple(utc, **dict.fromkeys({FLAGS!r}, False)).start(); "
            "patch('src.environment.is_azure_environment', "
            "return_value=sys.argv[1] == 'azure').start(); "
            f"cases = {cases!r}; "
            "classes = [getattr(importlib.import_module("
            "'tests.test_' + name + '_integration'), cls) "
            "for name, cls, _ in cases]; "
            "print(json.dumps([getattr(c, '__unittest_skip_why__', None) "
            "for c in classes]))"
        )
        with tempfile.TemporaryDirectory() as directory:
            child_env = os.environ.copy()
            child_env.update(dict.fromkeys(FLAGS, "true"))
            child_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
            with open(os.path.join(directory, "supervisor-env.txt"), "w"):
                pass
            for platform in ("local", "azure"):
                with self.subTest(platform=platform):
                    result = subprocess.run(
                        [sys.executable, "-c", code, platform],
                        cwd=directory,
                        env=child_env,
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    reasons = json.loads(result.stdout.strip().splitlines()[-1])
                    self.assertEqual(reasons, [case[2] for case in cases])

    def test_file_precedence_and_environment_fallback(self) -> None:
        """Credential file settings take precedence over environment settings."""
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "supervisor-env.txt")
            with open(path, "w", encoding="utf-8") as file:
                file.write(f"{FLAGS[0]}=false\n")
            with patch.object(env, "SUPERVISOR_ENV_FILE_NAME", path), patch.dict(
                os.environ, {FLAGS[0]: "true", FLAGS[1]: "true"}, clear=True
            ):
                self.assertFalse(utc.physical_tests_enabled(FLAGS[0]))
                self.assertTrue(utc.physical_tests_enabled(FLAGS[1]))
                self.assertFalse(utc.physical_tests_enabled(FLAGS[2]))

    def test_flags_are_independent_and_emulator_stays_enabled(self) -> None:
        """Fresh imports enable only the requested physical test class."""
        with tempfile.TemporaryDirectory() as directory:
            child_env = os.environ.copy()
            for flag in FLAGS:
                child_env.pop(flag, None)
            code = (
                "import importlib, json; "
                "names = ('honeywell', 'kumocloud', 'kumolocal', 'mmm', "
                "'sht31', 'blink', 'nest', 'emulator'); "
                "modules = [importlib.import_module("
                "'tests.test_' + name + '_integration') for name in names]; "
                "classes = [m.FunctionalIntegrationTest for m in modules]; "
                "print(json.dumps([[getattr(c, '__unittest_skip__', False) "
                "for c in classes], modules[1].kumocloud_import_error is not None, "
                "getattr(importlib.import_module('tests.test_honeywell_unit').Test, "
                "'__unittest_skip__', False), "
                "getattr(modules[5].BlinkSpamMitigationTest, "
                "'__unittest_skip__', False)]))"
            )
            # Use an empty configuration file to isolate the process environment.
            with open(os.path.join(directory, "supervisor-env.txt"), "w"):
                pass
            child_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
            for enabled in (None, *FLAGS):
                with self.subTest(enabled=enabled):
                    run_env = child_env.copy()
                    if enabled:
                        run_env[enabled] = "true"
                    result = subprocess.run(
                        [sys.executable, "-c", code],
                        cwd=directory,
                        env=run_env,
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    (
                        skips,
                        missing_kumo,
                        honeywell_unit_skip,
                        blink_unit_skip,
                    ) = json.loads(result.stdout.strip().splitlines()[-1])
                    expected = [flag != enabled for flag in FLAGS] + [False]
                    expected[1] |= missing_kumo
                    self.assertEqual(skips, expected)
                    self.assertFalse(honeywell_unit_skip)
                    self.assertFalse(blink_unit_skip)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
