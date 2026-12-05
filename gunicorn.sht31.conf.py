"""
Gunicorn configuration file for SHT31 Flask server
Usage: gunicorn --config gunicorn.sht31.conf.py \\
                src.sht31_wsgi:application
"""

# built-in imports
import multiprocessing
import platform
from pathlib import Path

# Third-party imports

# local imports
from deployment_start import configure_timezone
from src import sht31_settings

configure_timezone(Path(__file__).resolve().parent)
server_settings = sht31_settings.load_server_settings()
# Server socket
bind = f"0.0.0.0:{server_settings.get('server_port', 5000)}"
backlog = 2048

if server_settings.get("server_protocol", "http") == "https":
    if "server_cert" in server_settings:
        ssl_context = sht31_settings.server_ssl_certificate(server_settings)
    else:
        from src import ssl_certificate

        ssl_context = ssl_certificate.get_ssl_context(
            cert_file="sht31_server.crt",
            key_file="sht31_server.key",
            fallback_to_adhoc=False,
        )
    if not isinstance(ssl_context, tuple):
        raise ValueError("[sht31] key 'server_protocol': SSL certificates unavailable")
    certfile, keyfile = ssl_context

# Worker processes
# Limit workers to 1 on ARM processors due to memory constraints
machine = platform.machine().lower()
if any(arch in machine for arch in ["arm", "aarch"]):
    workers = 1
else:
    workers = multiprocessing.cpu_count() * 2 + 1
worker_class = "sync"
worker_connections = 1000
timeout = 30
keepalive = 2

# Restart workers after this many requests, with up to 50% jitter
max_requests = 1000
max_requests_jitter = 50

# Logging
loglevel = "info"
accesslog = "-"  # Log to stdout
errorlog = "-"  # Log to stderr
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s"'

# Process naming
proc_name = "sht31_flask"

# Daemon mode (set to False for development/testing)
daemon = False

# PID file
pidfile = "/tmp/sht31_flask.pid"

# User and group (uncomment and set for production deployment)
# user = "nobody"
# group = "nobody"

# Preload application for better performance
preload_app = True

# Enable worker recycling
max_worker_connections = 1000
