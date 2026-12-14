"""
Unit tests for `src.nest_config`.
"""

# built-in imports
import unittest

# third-party imports

# local imports
from src import nest_config
from src import utilities as util
from tests import unit_test_common as utc


class TestNestConfig(utc.UnitTest):
    """Validate Nest zone configuration is internally consistent."""

    def test_supported_configs_zones_include_four_zones(self) -> None:
        """Ensure Nest zones come from the site INI in numeric order."""
        self.assertEqual(nest_config.supported_configs["zones"], [0, 1, 2, 3])

    def test_metadata_covers_all_supported_zones(self) -> None:
        """Ensure `metadata` contains entries for every supported zone."""
        for zone in nest_config.supported_configs["zones"]:
            self.assertIn(zone, nest_config.metadata)
            zone_meta = nest_config.metadata[zone]
            self.assertIsInstance(zone_meta.get("zone_name"), str)
            self.assertTrue(zone_meta["zone_name"])

    def test_default_zone_is_first_supported_zone(self) -> None:
        """Ensure default zone remains the first entry in supported zones."""
        self.assertEqual(nest_config.default_zone, 0)
        self.assertEqual(
            nest_config.default_zone_name,
            nest_config.metadata[nest_config.default_zone]["zone_name"],
        )


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
