"""Regression tests for debug imports from sibling checkouts."""

# built-in imports
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# third-party imports

# local imports
from src import environment as env


class LocalCheckoutPathTests(unittest.TestCase):
    """Test checkout resolution without depending on an IDE or device."""

    def test_sibling_checkout_import_from_unrelated_working_directory(self) -> None:
        """Load a sibling module even when the IDE's working directory is elsewhere."""
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            source_file = workspace / "ThermostatSupervisor" / "src" / "environment.py"
            package_path = workspace / "test_thermostat_checkout" / "src"
            package_path.mkdir(parents=True)
            module_name = "test_local_thermostat_driver"
            (package_path / f"{module_name}.py").write_text(
                'MARKER = "local driver"\n', encoding="utf-8"
            )
            self.addCleanup(sys.modules.pop, module_name, None)

            with (
                patch.object(env, "__file__", str(source_file)),
                patch.object(sys, "path", sys.path.copy()),
                patch.object(os, "getcwd", return_value=str(workspace / "elsewhere")),
            ):
                path = env.get_sibling_checkout_path("test_thermostat_checkout", "src")
                self.assertEqual(Path(path), package_path.resolve())
                module = env.dynamic_module_import(module_name, path)

            self.assertEqual(module.MARKER, "local driver")
