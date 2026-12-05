"""Package identifier file"""

from pathlib import Path

from deployment_start import configure_timezone

# Apply the setting before importing application modules or creating loggers.
configure_timezone(Path(__file__).resolve().parent.parent)

# package name
name = "Thermostatsupervisor"
__version__ = "1.0.17"
