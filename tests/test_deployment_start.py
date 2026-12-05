"""Tests for deployment initialization and safe Raspberry Pi startup."""

import io
import os
from pathlib import Path
import runpy
import subprocess
import sys
import unittest
from typing import Optional, Tuple
from unittest.mock import patch

import deployment_start as startup


class DeploymentSettingsTests(unittest.TestCase):
    """Validate INI parsing, timezone precedence, and No-IP safety."""

    def settings(self, text: str) -> Tuple[Optional[str], Optional[str]]:
        """Read fictitious INI content without creating files."""
        with patch.object(Path, "open", return_value=io.StringIO(text)):
            return startup.deployment_settings(Path("site.ini"))

    def test_timezone_precedence_and_noip(self) -> None:
        """Use INI over TZ and preserve an explicitly configured No-IP path."""
        with patch.dict(os.environ, {"TZ": "UTC"}):
            self.assertEqual(
                self.settings(
                    "[deployment]\ntimezone=Europe/London\n"
                    "[sht31]\ni2c_bus=1\nnoip_enabled=true\n"
                    "noip_command=/opt/noip client\n"
                ),
                ("Europe/London", "/opt/noip client"),
            )

    def test_missing_file_and_environment_fallback(self) -> None:
        """Missing config uses TZ if set, otherwise the system-local timezone."""
        with patch.object(Path, "open", side_effect=FileNotFoundError):
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(startup.deployment_settings(Path("site.ini")),
                                 (None, None))
            with patch.dict(os.environ, {"TZ": "Europe/Paris"}, clear=True):
                self.assertEqual(startup.deployment_settings(Path("site.ini")),
                                 ("Europe/Paris", None))

    def test_unreadable_file_and_invalid_environment(self) -> None:
        """Unreadable config and invalid environment timezones fail clearly."""
        with patch.object(Path, "open", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(ValueError, "cannot read settings"):
                startup.deployment_settings(Path("site.ini"))
        with patch.dict(os.environ, {"TZ": "Bad/Timezone"}, clear=True):
            with self.assertRaisesRegex(ValueError, "invalid timezone"):
                self.settings("")

    def test_missing_iana_data_reports_clear_error(self) -> None:
        """Explain that a valid zone may be unavailable without IANA data."""
        with patch.object(startup, "ZoneInfo",
                          side_effect=startup.ZoneInfoNotFoundError("missing")):
            with self.assertRaisesRegex(ValueError, "IANA timezone data"):
                startup.validate_timezone("Europe/London")

    def test_timezone_initialization_ignores_noip_and_calls_tzset(self) -> None:
        """Configure local time even when unrelated No-IP settings are invalid."""
        contents = (
            "[deployment]\ntimezone=Europe/London\n"
            "[sht31]\nnoip_enabled=invalid\n"
        )
        with patch.object(Path, "open", return_value=io.StringIO(contents)), \
                patch.object(startup.time, "tzset", create=True) as tzset, \
                patch.dict(os.environ, {}, clear=True):
            self.assertEqual(startup.configure_timezone(Path("project")),
                             "Europe/London")
            self.assertEqual(os.environ["TZ"], "Europe/London")
            tzset.assert_called_once_with()

    def test_timezone_override_without_tzset_is_rejected(self) -> None:
        """Fail clearly rather than silently ignoring an explicit timezone."""
        with patch.object(Path, "open",
                          return_value=io.StringIO("[deployment]\ntimezone=UTC\n")), \
                patch.object(startup.time, "tzset", None, create=True), \
                patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "unsupported.*tzset"):
                startup.configure_timezone(Path("project"))
        with patch.object(Path, "open", side_effect=FileNotFoundError), \
                patch.object(startup.time, "tzset", None, create=True), \
                patch.dict(os.environ, {"TZ": "UTC"}, clear=True):
            with self.assertRaisesRegex(ValueError, "unsupported.*tzset"):
                startup.deployment_settings(Path("project/site.ini"))

    def test_system_timezone_without_tzset_is_supported(self) -> None:
        """Allow platforms without tzset when there is no explicit timezone."""
        with patch.object(Path, "open", side_effect=FileNotFoundError), \
                patch.object(startup.time, "tzset", None, create=True), \
                patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(startup.configure_timezone(Path("project")))

    def test_timezone_initialization_preserves_system_default(self) -> None:
        """Do not change TZ or reset local time when neither setting exists."""
        with patch.object(Path, "open", side_effect=FileNotFoundError), \
                patch.object(startup.time, "tzset", create=True) as tzset, \
                patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(startup.configure_timezone(Path("project")))
            self.assertNotIn("TZ", os.environ)
            tzset.assert_not_called()

    def test_invalid_settings(self) -> None:
        """Reject invalid INI, timezones, booleans, paths, and unknown keys."""
        cases = (
            "[deployment]\ntimezone=Not/AZone\n",
            "[deployment]\ntimezone=../invalid\n",
            "[deployment]\ntimezone=\n",
            "[deployment]\ntimzone=UTC\n",
            "[sht31]\nnoip_enabled=perhaps\n",
            "[sht31]\nnoip_enabled=true\n",
            "[sht31]\nnoip_command=relative\n",
            "[sht31]\nnoip_command=\n",
            "[DEFAULT]\ntimezone=UTC\n",
            "[deployment\ntimezone=UTC\n",
        )
        for contents in cases:
            with self.subTest(contents=contents), self.assertRaises(ValueError):
                self.settings(contents)

    def test_noip_is_disabled_by_default(self) -> None:
        """An executable path alone never opts a machine into No-IP startup."""
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                self.settings("[sht31]\nnoip_command=/opt/noip\n"),
                (None, None),
            )

    def test_legacy_section_requires_migration(self) -> None:
        """Do not silently disable existing No-IP settings after migration."""
        for contents in (
            "[raspberry_pi]\nnoip_enabled=true\nnoip_command=/opt/noip\n",
            "[raspberry_pi]\n[sht31]\nnoip_enabled=false\n",
        ):
            with self.subTest(contents=contents):
                with self.assertRaisesRegex(ValueError, r"move \[raspberry_pi\]"):
                    self.settings(contents)

    def test_noip_runs_without_shell_and_failure_is_nonfatal(self) -> None:
        """Treat shell metacharacters as literal path data and tolerate failure."""
        with patch.object(startup.subprocess, "run",
                          side_effect=subprocess.CalledProcessError(1, "noip")) as run:
            startup.start_noip("/opt/noip;not-a-command")
        run.assert_called_once_with(
            ["/opt/noip;not-a-command"], check=True, timeout=15
        )

    def test_desktop_argument_escapes_special_characters(self) -> None:
        """Protect desktop field codes and expansion characters in paths."""
        self.assertEqual(startup.desktop_argument('/a/$x"%;`\\'),
                         '"/a/\\\\$x\\\\"%%;\\\\`\\\\\\\\"')
        with self.assertRaises(ValueError):
            startup.desktop_argument("/bad\npath")

    def test_desktop_install_uses_project_and_user_home(self) -> None:
        """Create a desktop entry for the current user without shell syntax."""
        with patch.object(Path, "home", return_value=Path("/home/user")), \
                patch.object(Path, "read_text",
                             return_value="Exec=@EXEC@\n"), \
                patch.object(Path, "mkdir") as mkdir, \
                patch.object(Path, "write_text") as write:
            startup.install_desktop(Path("/project with spaces"))
        mkdir.assert_called_once_with(parents=True, exist_ok=True)
        self.assertIn('"/project with spaces/deployment_start.py" --sht31',
                      write.call_args.args[0])

    def test_main_sets_timezone_before_exec(self) -> None:
        """Pass original arguments through to Python after initialization."""
        with patch.object(startup, "deployment_settings",
                          return_value=("Europe/London", None)), \
                patch.object(startup.os, "chdir"), \
                patch.object(startup.os, "execv") as execute, \
                patch.dict(os.environ, {}, clear=True):
            startup.main(["src.supervise", "emulator"])
            self.assertEqual(os.environ["TZ"], "Europe/London")
            self.assertEqual(os.environ["PYTHONPATH"],
                             str(Path(startup.__file__).resolve().parent))
            execute.assert_called_once_with(
                sys.executable, [sys.executable, "-m", "src.supervise", "emulator"]
            )

    def test_main_preserves_system_timezone(self) -> None:
        """Do not add TZ to the child environment when no override is set."""
        with patch.object(startup, "deployment_settings",
                          return_value=(None, None)), \
                patch.object(startup.os, "chdir"), \
                patch.object(startup.os, "execv"), \
                patch.dict(os.environ, {}, clear=True):
            startup.main(["src.supervise"])
            self.assertNotIn("TZ", os.environ)

    def test_main_installs_desktop_without_starting_application(self) -> None:
        """Installation does not start No-IP or a Python application."""
        with patch.object(startup, "install_desktop") as install, \
                patch.object(startup.os, "execv") as execute:
            self.assertEqual(startup.main(["--install-desktop"]), 0)
        install.assert_called_once_with(Path(startup.__file__).resolve().parent)
        execute.assert_not_called()

    def test_application_package_initializes_timezone_before_imports(self) -> None:
        """Direct Python and WSGI imports initialize the installation timezone."""
        project = Path(__file__).resolve().parent.parent
        with patch.object(startup, "configure_timezone") as configure:
            runpy.run_path(str(project / "src" / "__init__.py"))
        configure.assert_called_once_with(project)

    def test_supervisor_gunicorn_config_initializes_timezone(self) -> None:
        """Direct Gunicorn configuration initializes the master process timezone."""
        project = Path(__file__).resolve().parent.parent
        with patch.object(startup, "configure_timezone") as configure:
            runpy.run_path(str(project / "gunicorn.supervisor.conf.py"))
        configure.assert_called_once_with(project)

    def test_main_starts_noip_only_for_sht31(self) -> None:
        """Run No-IP for Pi login, never for a regular container command."""
        with patch.object(startup, "deployment_settings",
                          return_value=("UTC", "/opt/noip")), \
                patch.object(startup.os, "chdir"), \
                patch.object(startup.os, "execv") as execute, \
                patch.object(startup, "start_noip") as noip, \
                patch.dict(os.environ, {}, clear=True):
            startup.main(["src.supervise"])
            noip.assert_not_called()
            startup.main(["--sht31"])
            noip.assert_called_once_with("/opt/noip")
            execute.assert_called_with(
                sys.executable, [sys.executable, "-m", "src.sht31_flask_server"]
            )

    def test_sht31_launch_reads_combined_section(self) -> None:
        """Launch No-IP from the same section that contains sensor settings."""
        contents = (
            "[sht31]\ni2c_bus=1\nserver_port=5050\n"
            "noip_enabled=true\nnoip_command=/opt/noip\n"
        )
        with patch.object(Path, "open", return_value=io.StringIO(contents)), \
                patch.object(startup.os, "chdir"), \
                patch.object(startup.os, "execv") as execute, \
                patch.object(startup, "start_noip") as noip, \
                patch.dict(os.environ, {}, clear=True):
            startup.main(["--sht31"])
        noip.assert_called_once_with("/opt/noip")
        execute.assert_called_once_with(
            sys.executable, [sys.executable, "-m", "src.sht31_flask_server"]
        )

    def test_missing_module_fails(self) -> None:
        """Refuse an empty module invocation rather than executing Python."""
        with patch.object(startup, "deployment_settings",
                          return_value=("UTC", None)), \
                patch.object(startup.os, "chdir"), \
                patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "module is required"):
                startup.main([])


if __name__ == "__main__":
    unittest.main()
