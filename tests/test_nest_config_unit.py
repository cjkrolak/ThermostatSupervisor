"""Tests for Nest configuration loaded from site settings."""

import unittest
from unittest.mock import patch

from src import nest_config, site_config


class TestNestConfig(unittest.TestCase):
    """Verify Nest zone numbers and names come from settings."""

    def test_nonconsecutive_zones_and_default(self) -> None:
        """The first configured zone becomes the default without hardcoded IDs."""
        zones = {8: {"zone_name": "Upstairs"}, 12: {"zone_name": "Downstairs"}}
        replacements = {
            "metadata": {},
            "supported_configs": dict(nest_config.supported_configs),
            "argv": list(nest_config.argv),
        }
        with patch.dict(vars(nest_config), replacements), patch.object(
            site_config.site_settings, "load_settings", return_value=(zones, None)
        ):
            site_config.load_module_settings(vars(nest_config))
            self.assertEqual(nest_config.supported_configs["zones"], [8, 12])
            self.assertEqual(nest_config.default_zone, 8)
            self.assertEqual(nest_config.default_zone_name, "Upstairs")
            self.assertEqual(nest_config.argv[2], "8")
