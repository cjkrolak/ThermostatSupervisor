"""Regression tests for paths supplied to command-line tools."""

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
from src import site_supervise
from src import utilities as util

ROOT = Path(__file__).resolve().parent.parent


class TestCliPathSecurity(unittest.TestCase):
    """Verify CLI paths cannot escape the invocation directory."""

    def setUp(self) -> None:
        """Create a working directory and an outside sibling."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name) / "work"
        self.base.mkdir()
        self.outside = Path(self.temp.name) / "work-secret"
        self.outside.mkdir()
        (self.outside / "config").write_text("outside", encoding="utf-8")
        (self.base / "escape").symlink_to(self.outside, target_is_directory=True)

    def test_application_config_paths(self) -> None:
        """Both config loaders reject traversal, absolute paths and symlinks."""
        inputs = util.UserInputs.__new__(util.UserInputs)
        inputs.user_inputs_file = {}
        ini = self.base / "config.ini"
        ini.write_text("[test]\nvalue = yes\n", encoding="utf-8")
        config = self.base / "config.json"
        config.write_text('{"site_name": "test"}', encoding="utf-8")
        with patch("os.getcwd", return_value=str(self.base)), patch.object(
            util, "log_msg"
        ):
            inputs.parse_input_file(str(ini))
            self.assertEqual(inputs.user_inputs_file["test"]["value"], "yes")
            self.assertEqual(
                site_supervise.load_site_config_from_file(str(config)),
                {"site_name": "test"},
            )
            for path in (
                "../work-secret/config",
                str(self.outside / "config"),
                "escape/config",
            ):
                with self.subTest(path=path):
                    with self.assertRaises(ValueError):
                        inputs.parse_input_file(path)
                    with self.assertRaises(ValueError):
                        site_supervise.load_site_config_from_file(path)

    def test_css_cli_rejects_escape_and_processes_valid_file(self) -> None:
        """CSS CLI must not read or overwrite files outside its directory."""
        css = self.base / "style.css"
        css.write_text("a { color: red; background: blue }", encoding="utf-8")
        script = ROOT / "sort_css_properties.py"
        for path in (
            "../work-secret/config",
            str(self.outside / "config"),
            "escape/config",
        ):
            with self.subTest(path=path):
                result = subprocess.run(
                    [sys.executable, str(script), path],
                    cwd=self.base,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.outside / "config").read_text(), "outside")
        subprocess.run(
            [sys.executable, str(script), str(css)],
            cwd=self.base,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("background: blue; color: red", css.read_text())

    def test_site_supervisor_cli_confines_config_path(self) -> None:
        """The actual CLI accepts local configs and rejects paths outside cwd."""
        nested = self.base / "nested"
        nested.mkdir()
        config = nested / "site.json"
        config.write_text('{"site_name": "local", "thermostats": []}')
        outside = self.outside / "site.json"
        outside.write_text('{"site_name": "outside-marker", "thermostats": []}')
        (self.base / "outside.json").symlink_to(outside)
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT)

        for path in ("nested/site.json", str(config)):
            with self.subTest(path=path):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "src.site_supervise",
                        "--config",
                        path,
                        "--display-zones",
                    ],
                    cwd=self.base,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Site: local", result.stdout)

        for path in (
            "../work-secret/site.json",
            str(outside),
            "escape/site.json",
            "outside.json",
        ):
            with self.subTest(path=path):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "src.site_supervise",
                        "--config",
                        path,
                        "--display-zones",
                    ],
                    cwd=self.base,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("outside the allowed directory", result.stderr)
                self.assertNotIn("outside-marker", result.stdout)

    def test_sarif_cli_confines_input_and_output(self) -> None:
        """SARIF CLI rejects escaping input and output and accepts local paths."""
        script = ROOT / ".github" / "scripts" / "split-sarif-by-category.py"
        sarif = self.base / "input.sarif"
        sarif.write_text(
            json.dumps({"runs": [{"tool": {"driver": {"name": "x"}}}]}),
            encoding="utf-8",
        )
        for args in (
            ["../work-secret/config", "output"],
            [str(self.outside / "config"), "output"],
            ["escape/config", "output"],
            ["input.sarif", "../work-secret"],
            ["input.sarif", "escape"],
        ):
            with self.subTest(args=args):
                result = subprocess.run(
                    [sys.executable, str(script), *args],
                    cwd=self.base,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("outside the allowed directory", result.stderr)
        subprocess.run(
            [sys.executable, str(script), "input.sarif", "output"],
            cwd=self.base,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertTrue((self.base / "output" / "results-x.sarif").is_file())

    def test_sarif_output_symlink_cannot_escape(self) -> None:
        """A pre-existing output file symlink must not overwrite an outside file."""
        script = ROOT / ".github" / "scripts" / "split-sarif-by-category.py"
        sarif = self.base / "input.sarif"
        sarif.write_text(
            json.dumps({"runs": [{"tool": {"driver": {"name": "x"}}}]}),
            encoding="utf-8",
        )
        (self.base / "results-x.sarif").symlink_to(self.outside / "config")
        result = subprocess.run(
            [sys.executable, str(script), "input.sarif"],
            cwd=self.base,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.outside / "config").read_text(), "outside")

    def test_version_cli_rejects_escape(self) -> None:
        """Version updates must not access files outside the working directory."""
        script = ROOT / ".github" / "scripts" / "version_increment.py"
        for path in (
            "../work-secret/config",
            str(self.outside / "config"),
            "escape/config",
        ):
            with self.subTest(path=path):
                result = subprocess.run(
                    [sys.executable, str(script), "--init-file", path],
                    cwd=self.base,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertIn("outside the allowed directory", result.stderr)
        self.assertEqual((self.outside / "config").read_text(), "outside")


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
