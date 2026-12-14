"""Unit tests for installation-specific INI configuration."""

# built-in imports
import tempfile
import unittest
from pathlib import Path

# third-party imports

# local imports
from src import utilities as util
from src.site_settings import load_settings


class TestSiteSettings(unittest.TestCase):
    """Validate INI metadata, required values, and malformed settings."""

    def load_text(self, contents: str, alias: str) -> object:
        """Load settings from a temporary INI file."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(contents, encoding="utf-8")
            return load_settings(alias, path)

    def test_loads_zone_metadata_and_zip_codes(self) -> None:
        """Preserve sparse zone IDs, literal percent signs, and leading zeroes."""
        zones, values, policy = self.load_text(
            "[blink]\nzip_code=00123\n"
            "[blink.zone.8]\nzone_name=Camera 100%\nzip_code=00456\n"
            "[blink.zone.12]\nzone_name=Remote Camera\n",
            "blink",
        )
        self.assertEqual(zones[8]["zone_name"], "Camera 100%")
        self.assertEqual(zones[8]["zip_code"], "00456")
        self.assertEqual(set(zones), {8, 12})
        self.assertEqual(values["zip_code"], "00123")
        self.assertEqual(policy, {})

    def test_missing_file_or_integration_section_is_actionable(self) -> None:
        """Include the INI path and missing integration in configuration errors."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.ini"
            with self.assertRaisesRegex(ValueError, "cannot read site settings"):
                load_settings("nest", path)
            path.write_text("[blink]\n", encoding="utf-8")
            message = r"missing required section \[nest\]"
            with self.assertRaisesRegex(ValueError, message):
                load_settings("nest", path)

    def test_zone_requirements_and_unknown_keys(self) -> None:
        """Require device-specific network settings and reject unknown keys."""
        with self.assertRaisesRegex(ValueError, "requires key 'ip_address'"):
            self.load_text(
                "[kumolocal]\n[kumolocal.zone.0]\nzone_name=Living Room\n",
                "kumolocal",
            )
        with self.assertRaisesRegex(ValueError, "host_name' or 'ip_address"):
            self.load_text(
                "[mmm50]\n[mmm50.zone.0]\nzone_name=Main\n",
                "mmm50",
            )
        with self.assertRaisesRegex(ValueError, "invalid key 'unexpected'"):
            self.load_text(
                "[nest]\n[nest.zone.0]\nzone_name=Upstairs\nunexpected=value\n",
                "nest",
            )

    def test_zip_and_duplicate_zone_validation(self) -> None:
        """Reject malformed ZIP codes and numeric duplicate zone identifiers."""
        with self.assertRaisesRegex(ValueError, "five US digits"):
            self.load_text(
                "[nest]\n[nest.zone.0]\nzone_name=Room\nzip_code=1234\n",
                "nest",
            )
        with self.assertRaisesRegex(ValueError, "duplicate zone number"):
            self.load_text(
                "[nest]\n[nest.zone.01]\nzone_name=Room\n"
                "[nest.zone.1]\nzone_name=Other\n",
                "nest",
            )

    def test_sht31_hardware_values_are_checked(self) -> None:
        """Reject invalid GPIO, unsupported keys, and the reserved test zone."""
        with self.assertRaisesRegex(ValueError, "key 'sda_pin'"):
            self.load_text(
                "[sht31]\nsda_pin=31\n"
                "[sht31.zone.0]\nzone_name=Sensor\n",
                "sht31",
            )
        with self.assertRaisesRegex(ValueError, "invalid key 'noip_command'"):
            self.load_text(
                "[sht31]\nnoip_command=./noip\n"
                "[sht31.zone.0]\nzone_name=Sensor\n",
                "sht31",
            )
        with self.assertRaisesRegex(ValueError, "requires server_cert and server_key"):
            self.load_text(
                "[sht31]\nserver_protocol=https\n"
                "[sht31.zone.0]\nzone_name=Sensor\nip_address=192.0.2.1\n",
                "sht31",
            )
        with self.assertRaisesRegex(ValueError, "reserved for unit tests"):
            self.load_text(
                "[sht31]\n[sht31.zone.99]\nzone_name=Sensor\n",
                "sht31",
            )

    def test_temperature_policy_bounds_and_defaults(self) -> None:
        """Parse valid per-brand policies and reject out-of-range controls."""
        zones, _, policy = self.load_text(
            "[nest]\nmax_heat_setpoint=68\nsafety_heat_temperature=46\n"
            "[nest.zone.0]\nzone_name=Upstairs\n",
            "nest",
        )
        self.assertEqual(zones[0]["zone_name"], "Upstairs")
        self.assertEqual(policy["max_heat_setpoint"], 68)
        self.assertEqual(policy["safety_heat_temperature"], 46)
        with self.assertRaisesRegex(ValueError, "whole number"):
            self.load_text(
                "[nest]\nmax_heat_setpoint=86\n"
                "[nest.zone.0]\nzone_name=Upstairs\n",
                "nest",
            )


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
