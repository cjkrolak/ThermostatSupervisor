"""Focused tests for installation settings, with all file access mocked."""

import io
import unittest
from pathlib import Path
from typing import Dict, Optional, Tuple
from unittest.mock import patch

from src.site_settings import load_settings


class SiteSettingsTests(unittest.TestCase):
    """Exercise valid and invalid INI settings without a real installation."""

    def setUp(self) -> None:
        """Use a fictitious directory so tests never touch the filesystem."""
        self.path = Path("test-site-config") / "site.ini"

    def load(
        self, contents: str, alias: str = "nest"
    ) -> Tuple[Dict[int, Dict[str, str]], Optional[str]]:
        """Load INI text through a mocked file in the fictitious directory."""
        with patch.object(Path, "open", return_value=io.StringIO(contents)):
            return load_settings(alias, self.path)

    def assert_invalid(self, contents: str, alias: str, *details: str) -> None:
        """Check that errors identify the file and relevant setting."""
        with self.assertRaises(ValueError) as raised:
            self.load(contents, alias)
        message = str(raised.exception)
        self.assertIn(str(self.path), message)
        for detail in details:
            self.assertIn(detail, message)

    def test_complete_settings_and_no_interpolation(self) -> None:
        """Preserve all metadata, leading-zero ZIPs and literal percent signs."""
        zones, zipcode = self.load(
            "[nest]\nzip_code=01234\n"
            "[nest.zone.0]\nzone_name=Downstairs 100%\n"
            "host_name=thermostat.lan\nip_address=192.0.2.1\n"
            "zip_code=00001\nserial_number=ABC\n"
            "[nest.zone.2]\nzone_name=Upstairs\n"
            "[other]\nunrelated=value\n"
        )
        self.assertEqual(zipcode, "01234")
        self.assertEqual(
            zones,
            {
                0: {
                    "zone_name": "Downstairs 100%",
                    "host_name": "thermostat.lan",
                    "ip_address": "192.0.2.1",
                    "zip_code": "00001",
                    "serial_number": "ABC",
                },
                2: {"zone_name": "Upstairs"},
            },
        )

    def test_zip_is_optional_and_cloud_zone_ids_are_only_initial(self) -> None:
        """Allow no ZIP and return configured KumoCloud IDs without discovery."""
        self.assertEqual(
            self.load("[kumocloud]\n[kumocloud.zone.7]\nzone_name=Room\n", "kumocloud"),
            ({7: {"zone_name": "Room"}}, None),
        )

    def test_example_for_each_integration(self) -> None:
        """Load the real sample without substituting installation data."""
        path = Path(__file__).resolve().parent.parent / "site.ini.example"
        for alias in (
            "blink", "honeywell", "mmm50", "kumocloud", "kumolocal", "nest", "sht31"
        ):
            with self.subTest(alias=alias):
                zones, zipcode = load_settings(alias, path)
                self.assertTrue(zones)
                self.assertEqual(zipcode, "00000" if alias == "blink" else None)

    def test_example_has_distinct_zone_zip_codes(self) -> None:
        """The example shows distinct zone ZIPs and an optional fallback."""
        path = Path(__file__).resolve().parent.parent / "site.ini.example"
        zones, zipcode = load_settings("blink", path)
        self.assertEqual(zones[0]["zip_code"], "01234")
        self.assertEqual(zones[1]["zip_code"], "98765")
        self.assertNotIn("zip_code", zones[2])
        self.assertEqual(zipcode, "00000")

    def test_arbitrary_zone_numbers(self) -> None:
        """Preserve sparse, non-sequential zone IDs independent of ordering."""
        zones, _ = self.load(
            "[nest]\n[nest.zone.1042]\nzone_name=Large\n"
            "[nest.zone.0]\nzone_name=Zero\n[nest.zone.7]\nzone_name=Seven\n"
        )
        self.assertEqual(set(zones), {0, 7, 1042})

    def test_sht31_test_zone_is_reserved(self) -> None:
        """Reject the mock-server zone, even when written with leading zeroes."""
        for number in ("99", "099"):
            with self.subTest(number=number):
                section = f"sht31.zone.{number}"
                self.assert_invalid(
                    f"[sht31]\n[{section}]\nzone_name=Sensor\n",
                    "sht31", f"[{section}]", "99", "reserved", "unit tests",
                )
        self.assertEqual(
            set(self.load(
                "[sht31]\n[sht31.zone.98]\nzone_name=One\n"
                "[sht31.zone.100]\nzone_name=Two\n", "sht31"
            )[0]),
            {98, 100},
        )
        self.assertIn(99, self.load("[nest]\n[nest.zone.99]\nzone_name=Room\n")[0])

    def test_kumo_names_must_not_collide(self) -> None:
        """Reject name collisions used by cloud and local discovery mappings."""
        for alias in ("kumolocal", "kumocloud"):
            field = "ip_address=192.0.2.1\n" if alias == "kumolocal" else ""
            for first, second in (("Main Room", "main room"), ("Straße", "STRASSE")):
                with self.subTest(alias=alias, first=first):
                    self.assert_invalid(
                        f"[{alias}]\n[{alias}.zone.2]\nzone_name={first}\n{field}"
                        f"[{alias}.zone.9]\nzone_name={second}\n{field}",
                        alias, f"[{alias}.zone.2]", f"[{alias}.zone.9]", "zone_name",
                    )
        self.assert_invalid(
            "[kumolocal]\n[kumolocal.zone.2]\nzone_name=Main Room\n"
            "ip_address=192.0.2.1\n[kumolocal.zone.9]\nzone_name=main-room\n"
            "ip_address=192.0.2.2\n",
            "kumolocal", "[kumolocal.zone.2]", "[kumolocal.zone.9]", "zone_name",
        )
        for alias in ("kumolocal", "kumocloud"):
            field = "ip_address=192.0.2.1\n" if alias == "kumolocal" else ""
            zones, _ = self.load(
                f"[{alias}]\n[{alias}.zone.2]\nzone_name=Main\n{field}"
                f"[{alias}.zone.9]\nzone_name=Guest\n{field}", alias
            )
            self.assertEqual(set(zones), {2, 9})
        self.assertEqual(
            len(self.load(
                "[nest]\n[nest.zone.2]\nzone_name=Room\n"
                "[nest.zone.9]\nzone_name=room\n"
            )[0]),
            2,
        )

    def test_default_path(self) -> None:
        """Read site.ini from the project root when no path is specified."""
        text = "[nest]\n[nest.zone.0]\nzone_name=Room\n"
        with patch.object(Path, "open", return_value=io.StringIO(text)) as opened:
            load_settings("nest")
        self.assertEqual(opened.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(opened.call_args.args[0], "r")
        # A missing default file should identify the project-root path.
        with patch.object(Path, "open", side_effect=FileNotFoundError("missing")):
            with self.assertRaises(ValueError) as raised:
                load_settings("nest")
        self.assertIn(
            str(Path(__file__).resolve().parent.parent / "site.ini"),
            str(raised.exception),
        )

    def test_missing_file_or_section_and_malformed_ini(self) -> None:
        """Report file, missing alias section and parser errors."""
        with patch.object(Path, "open", side_effect=FileNotFoundError("missing")):
            with self.assertRaises(ValueError) as raised:
                load_settings("nest", self.path)
        self.assertIn(str(self.path), str(raised.exception))
        self.assert_invalid("[other]\n", "nest", "[nest]")
        self.assert_invalid("not an ini file\n", "nest", "cannot read")
        self.assert_invalid("[nest]\n[nest]\n", "nest", "nest")
        self.assert_invalid("[DEFAULT]\nzip_code=12345\n[nest]\n", "nest", "DEFAULT")

    def test_zone_numbers(self) -> None:
        """Reject absent, invalid, negative and numerically duplicate zone IDs."""
        self.assert_invalid("[nest]\n", "nest", "at least one")
        for section in ("nest.zone", "nest.zone.-1", "nest.zone.x", "nest.zone."):
            with self.subTest(section=section):
                self.assert_invalid(
                    f"[nest]\n[{section}]\nzone_name=X\n", "nest", section
                )
        self.assert_invalid(
            "[nest]\n[nest.zone.01]\nzone_name=X\n"
            "[nest.zone.1]\nzone_name=Y\n",
            "nest", "[nest.zone.1]", "duplicate",
        )
        # An excessive ID must be reported as a configuration error.
        enormous_section = "nest.zone." + "9" * 5000
        self.assert_invalid(
            f"[nest]\n[{enormous_section}]\nzone_name=X\n",
            "nest", enormous_section, "zone number",
        )
        self.assertEqual(
            self.load("[nest]\n[nest.zone.01]\nzone_name=X\n")[0],
            {1: {"zone_name": "X"}},
        )

    def test_invalid_keys_and_blank_values(self) -> None:
        """Reject unknown keys and blank required or optional fields."""
        self.assert_invalid("[nest]\nextra=x\n", "nest", "[nest]", "extra")
        self.assert_invalid(
            "[nest]\n[nest.zone.0]\nzone_name=X\nextra=x\n",
            "nest", "[nest.zone.0]", "extra",
        )
        self.assert_invalid(
            "[nest]\n[nest.zone.0]\n", "nest", "[nest.zone.0]", "zone_name"
        )
        for key in (
            "zone_name", "host_name", "ip_address", "zip_code", "serial_number"
        ):
            with self.subTest(key=key):
                prefix = "" if key == "zone_name" else "zone_name=X\n"
                self.assert_invalid(
                    f"[nest]\n[nest.zone.0]\n{prefix}{key}=  \n",
                    "nest", "[nest.zone.0]", key,
                )
        self.assert_invalid("[nest]\nzip_code= \n", "nest", "[nest]", "zip_code")

    def test_zip_codes(self) -> None:
        """Validate ZIPs in both alias and zone sections using ASCII digits."""
        for zipcode in ("1234", "123456", "1234a", "１２３４５", "12345-1234"):
            with self.subTest(zipcode=zipcode):
                self.assert_invalid(
                    f"[nest]\nzip_code={zipcode}\n", "nest", "[nest]", "zip_code"
                )
                self.assert_invalid(
                    f"[nest]\n[nest.zone.0]\nzone_name=X\nzip_code={zipcode}\n",
                    "nest", "[nest.zone.0]", "zip_code",
                )

    def test_device_specific_requirements(self) -> None:
        """Require only the documented network fields for each alias."""
        for alias, field in (
            ("mmm50", "host_name"), ("mmm50", "ip_address"),
            ("kumolocal", "ip_address"),
        ):
            with self.subTest(alias=alias, field=field):
                text = f"[{alias}]\n[{alias}.zone.0]\nzone_name=X\n{field}=device\n"
                self.assertEqual(self.load(text, alias)[0][0][field], "device")
        for alias, expected in (("mmm50", "host_name"), ("kumolocal", "ip_address")):
            with self.subTest(alias=alias):
                self.assert_invalid(
                    f"[{alias}]\n[{alias}.zone.0]\nzone_name=X\n",
                    alias, f"[{alias}.zone.0]", expected,
                )

    def test_sht31_host_validation(self) -> None:
        """Accept absent or valid sensor hosts and reject malformed hosts."""
        base = "[sht31]\n[sht31.zone.0]\nzone_name=X\n"
        self.assertEqual(self.load(base, "sht31")[0][0], {"zone_name": "X"})
        for host in ("none", "pi.local", "192.0.2.1", "::1", "pi.local."):
            with self.subTest(host=host):
                self.assertEqual(
                    self.load(base + f"host_name={host}\n", "sht31")[0][0][
                        "host_name"
                    ],
                    host,
                )
        for host in ("bad host", "https://host", "-bad", "host..name", "host:42"):
            with self.subTest(host=host):
                self.assert_invalid(
                    base + f"host_name={host}\n", "sht31",
                    "[sht31.zone.0]", "host_name",
                )


if __name__ == "__main__":
    unittest.main()
