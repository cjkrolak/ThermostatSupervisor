"""Start the SHT31 desktop server and its optional No-IP client."""

# built-in imports
import runpy
import subprocess
import sys

# third-party imports

# local imports
from src import sht31_config
from src import site_config
from src import site_settings


def main() -> None:
    """Start the fixed No-IP executable only when enabled, then run the server."""
    site_config.ensure_module_settings(vars(sht31_config))
    if site_settings.noip_enabled():
        try:
            subprocess.run(["/usr/local/bin/noip2"], check=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Warning: No-IP startup failed: {exc}", file=sys.stderr)
    runpy.run_module("src.sht31_flask_server", run_name="__main__")


if __name__ == "__main__":
    main()
