"""Tests for physical integration test opt-in configuration."""

# built-in imports
import json
import os
import shutil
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
SUITE_FLAGS = (
    "ENABLE_FUNCTIONAL_INTEGRATION_TESTS",
    "ENABLE_PERFORMANCE_INTEGRATION_TESTS",
    "ENABLE_SUPERVISE_INTEGRATION_TESTS",
    "ENABLE_FLASK_INTEGRATION_TESTS",
)


class PhysicalTestConfigurationTest(unittest.TestCase):
    """Verify opt-ins are independent and fail closed."""

    def test_suite_flags_at_import(self) -> None:
        """Check defaults, file precedence, environment fallback and skips."""
        code = (
            "import json, sys; from pathlib import Path; "
            "from src import site_settings; "
            "site_settings.DEFAULT_SITE_SETTINGS_PATH = Path(sys.argv[1]); "
            "from tests import unit_test_common as utc; "
            "from tests import test_sht31_flask_server_integration as flask; "
            f"flags = {SUITE_FLAGS!r}; "
            "classes = (utc.FunctionalIntegrationTest, "
            "utc.PerformanceIntegrationTest, utc.SuperviseIntegrationTest, "
            "flask.TestSht31FlaskClientAzure); "
            "print(json.dumps([[getattr(utc, f) for f in flags], "
            "[getattr(c, '__unittest_skip__', False) for c in classes]]))"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            child_env = os.environ.copy()
            for flag in (*FLAGS, *SUITE_FLAGS):
                child_env.pop(flag, None)
            child_env["ENABLE_SHT31_TESTS"] = "true"
            child_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
            cases = (
                ("", {}, [True, False, True, True]),
                (
                    "[tests]\n"
                    "ENABLE_FUNCTIONAL_INTEGRATION_TESTS = false\n"
                    "ENABLE_PERFORMANCE_INTEGRATION_TESTS = true\n"
                    "ENABLE_SUPERVISE_INTEGRATION_TESTS = false\n"
                    "ENABLE_FLASK_INTEGRATION_TESTS = false\n",
                    dict.fromkeys(SUITE_FLAGS, "true"),
                    [False, True, False, False],
                ),
                ("[tests]\n", dict.fromkeys(SUITE_FLAGS, "false"), [False] * 4),
            )
            for contents, overrides, expected in cases:
                with self.subTest(contents=contents):
                    path.write_text(contents, encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, "-c", code, str(path)],
                        cwd=directory,
                        env={**child_env, **overrides},
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=60,
                    )
                    flags, skips = json.loads(result.stdout.strip().splitlines()[-1])
                    self.assertEqual(flags, expected)
                    self.assertEqual(skips, [not enabled for enabled in expected])

    def test_mocked_inputs_ignore_populated_site_ini(self) -> None:
        """Mocked credentials and flags remain isolated from a populated site."""
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("src", "tests"):
                (root / name).mkdir()
                for source in (project / name).glob("*.py"):
                    shutil.copyfile(source, root / name / source.name)
            shutil.copyfile(project / "site.ini.example", root / "site.ini.example")
            (root / "site.ini").write_text(
                "[blink]\nBLINK_2FA = site-value\n"
                "[weather]\nOPENWEATHER_API_KEY = site-weather\n"
                "[honeywell]\nTCC_USERNAME = site-user\nTCC_PASSWORD = site-pass\n"
                "ENABLE_HONEYWELL_TESTS = true\n"
                "[kumocloud]\nENABLE_KUMOCLOUD_TESTS = true\n"
                "[nest]\nNEST_ACCESS_TOKEN = site-access\n"
                "NEST_REFRESH_TOKEN = site-refresh\n",
                encoding="utf-8",
            )
            child_env = os.environ.copy()
            for flag in (*FLAGS, *SUITE_FLAGS):
                child_env.pop(flag, None)
            child_env["PYTHONPATH"] = str(root)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "unittest",
                    "tests.test_environment.EnvironmentTests."
                    "test_get_env_variable_2fa_masking",
                    "tests.test_honeywell_unit.Test.test_thermostat_class_init",
                    "tests.test_honeywell_unit.Test."
                    "test_thermostat_class_init_missing_env_vars",
                    "tests.test_nest_env_integration",
                    "tests.test_nest_env_token_cache_unit",
                    "tests.test_physical_test_configuration."
                    "PhysicalTestConfigurationTest."
                    "test_flags_are_independent_and_emulator_stays_enabled",
                ],
                cwd=root,
                env=child_env,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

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
                self.assertEqual(utc.integration_tests_enabled(FLAGS[0]), expected)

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
            "from pathlib import Path; from src import site_settings; "
            "site_settings.DEFAULT_SITE_SETTINGS_PATH = "
            "Path.cwd() / 'isolated-site.ini'; "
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
            for flag in SUITE_FLAGS:
                child_env.pop(flag, None)
            child_env.update(dict.fromkeys(FLAGS, "true"))
            child_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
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
            path = Path(directory) / "site.ini"
            path.write_text(f"[honeywell]\n{FLAGS[0]}=false\n", encoding="utf-8")
            with patch.object(
                env.site_settings, "DEFAULT_SITE_SETTINGS_PATH", path
            ), patch.dict(
                os.environ, {FLAGS[0]: "true", FLAGS[1]: "true"}, clear=True
            ):
                self.assertFalse(utc.integration_tests_enabled(FLAGS[0]))
                self.assertTrue(utc.integration_tests_enabled(FLAGS[1]))
                self.assertFalse(utc.integration_tests_enabled(FLAGS[2]))

    def test_flags_are_independent_and_emulator_stays_enabled(self) -> None:
        """Fresh imports enable only the requested physical test class."""
        with tempfile.TemporaryDirectory() as directory:
            child_env = os.environ.copy()
            for flag in (*FLAGS, *SUITE_FLAGS):
                child_env.pop(flag, None)
            code = (
                "import importlib, json; "
                "from pathlib import Path; from unittest.mock import patch; "
                "from src import site_settings; "
                "patch.object(site_settings, 'DEFAULT_SITE_SETTINGS_PATH', "
                "Path.cwd() / 'isolated-site.ini').start(); "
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
