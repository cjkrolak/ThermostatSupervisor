"""Verify integrations consume credentials from the shared site INI."""

# built-in imports
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# third-party imports

# local imports
from src import environment as env
from src import honeywell, kumocloud, kumolocal, nest
from src import site_settings
from src import utilities as util


class SiteCredentialTests(unittest.TestCase):
    """Exercise credential consumers without external network access."""

    def test_integration_settings_allow_credentials(self) -> None:
        """Credentials coexist with validated zone settings in one section."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(
                "[honeywell]\nTCC_USERNAME = tcc-user\n"
                "[honeywell.zone.0]\nzone_name = Living Room\n",
                encoding="utf-8",
            )
            zones, values, _ = site_settings.load_settings("honeywell", path)
            self.assertEqual(zones[0]["zone_name"], "Living Room")
            self.assertEqual(values["tcc_username"], "tcc-user")

    def test_thermostat_credentials_from_ini(self) -> None:
        """Honeywell and both Kumo clients receive configured credentials."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(
                "[honeywell]\nTCC_USERNAME = tcc-user\nTCC_PASSWORD = tcc-pass\n"
                "\n[kumocloud]\nKUMO_USERNAME = kumo-user\nKUMO_PASSWORD = kumo-pass\n",
                encoding="utf-8",
            )
            cases = (
                (honeywell, "pyhtcc.PyHTCC.__init__", "tcc"),
                (kumocloud, "tc.ThermostatCommon.__init__", "kc"),
                (kumolocal, "pykumo.KumoCloudAccount.__init__", "kc"),
            )
            with (
                patch.object(env.site_settings, "DEFAULT_SITE_SETTINGS_PATH", path),
                patch.dict(os.environ, {}, clear=True),
            ):
                for module, target, prefix in cases:
                    with self.subTest(module=module.__name__):
                        instance = module.ThermostatClass.__new__(
                            module.ThermostatClass
                        )
                        with patch(
                            f"{module.__name__}.{target}",
                            side_effect=RuntimeError("stop before network"),
                        ):
                            with self.assertRaises(RuntimeError):
                                instance.__init__(0)
                        expected = "tcc" if prefix == "tcc" else "kumo"
                        self.assertEqual(
                            getattr(instance, f"{prefix}_uname"), f"{expected}-user"
                        )
                        self.assertEqual(
                            getattr(instance, f"{prefix}_pwd"), f"{expected}-pass"
                        )

    def test_nest_client_credentials_from_ini(self) -> None:
        """Nest passes INI client credentials to the OAuth client."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(
                "[nest]\nGCLOUD_CLIENT_ID = client\n"
                "GCLOUD_CLIENT_SECRET = secret\nDAC_PROJECT_ID = project\n",
                encoding="utf-8",
            )
            with (
                patch.object(env.site_settings, "DEFAULT_SITE_SETTINGS_PATH", path),
                patch.dict(os.environ, {}, clear=True),
                patch.object(nest.nest_config, "use_credentials_file", False),
                patch.object(
                    nest.ThermostatClass, "_create_token_cache_from_env_if_needed"
                ),
                patch.object(
                    nest.nest, "Nest", side_effect=RuntimeError("stop")
                ) as client,
            ):
                with self.assertRaises(RuntimeError):
                    nest.ThermostatClass(0)
                self.assertEqual(client.call_args.kwargs["client_id"], "client")
                self.assertEqual(client.call_args.kwargs["client_secret"], "secret")
                self.assertEqual(client.call_args.kwargs["project_id"], "project")

    def test_flask_secret_from_ini(self) -> None:
        """Both Flask applications use the configured secret key."""
        from src import sht31_flask_server, supervisor_flask_server

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.ini"
            path.write_text(
                "[flask]\nSECRET_KEY = ini-secret\n", encoding="utf-8"
            )
            with (
                patch.object(env.site_settings, "DEFAULT_SITE_SETTINGS_PATH", path),
                patch.dict(os.environ, {"SECRET_KEY": "other"}, clear=True),
            ):
                for module in (sht31_flask_server, supervisor_flask_server):
                    with self.subTest(module=module.__name__):
                        self.assertEqual(
                            module.create_app().config["SECRET_KEY"], "ini-secret"
                        )


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
