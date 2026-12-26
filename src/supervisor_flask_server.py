"""
Flask server for displaying supervisor output on web page.
"""

# built-in libraries
# built-in imports
import argparse
import html
import secrets
import sys
import webbrowser
from subprocess import DEVNULL, PIPE, STDOUT, Popen
from typing import Any, Dict, List

# third-party imports
from flask import Flask, Response
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect

# local imports
from src import environment as env
from src import flask_generic as flg
from src import ssl_certificate
from src import supervise as sup
from src import thermostat_api as api
from src import utilities as util

# flask server
if env.is_windows_environment():
    # win server from Eclipse IDE:
    #     loopback will work to itself but not remote clients
    #     local IP works both itself and to remote Linux client.
    # win server from command line:
    #
    flask_ip_address = env.get_local_ip()
else:
    # Linux server from Thoney IDE: must update Thonny to run from root
    #   page opens on both loopback Linux and remote Win client, but
    #       no data loads.
    # flask_ip_address = '127.0.0.1'  # almost works from Linux client
    flask_ip_address = "0.0.0.0"
    # on Linux both methds are returning correct page header, but no data
FLASK_PORT = 5001  # note: ports below 1024 require root access on Linux
FLASK_USE_HTTPS = False  # HTTPS requires a cert to be installed.
if FLASK_USE_HTTPS:
    # Try to use generated SSL certificate, fallback to adhoc if needed
    FLASK_SSL_CERT = ssl_certificate.get_ssl_context(
        cert_file="supervisor_server.crt",
        key_file="supervisor_server.key",
        fallback_to_adhoc=True,
    )
    flask_kwargs = {"ssl_context": FLASK_SSL_CERT}
    FLASK_URL_PREFIX = "https://"
else:
    FLASK_SSL_CERT = None
    flask_kwargs = {}
    FLASK_URL_PREFIX = "http://"
flask_url = FLASK_URL_PREFIX + flask_ip_address + ":" + str(FLASK_PORT) + "/data"

argv = []  # supervisor runtime args list


class _SupervisorArgumentParser(argparse.ArgumentParser):
    """Report invalid supervisor arguments without terminating a web worker."""

    def error(self, message: str) -> None:
        """Reject invalid arguments."""
        raise ValueError(message)


def _validate_supervisor_values(values: Dict[str, Any]) -> None:
    """Validate string values and confine the input file to the working directory."""
    thermostat = values["thermostat_type"]
    if thermostat is not None and thermostat not in api.SUPPORTED_THERMOSTATS:
        raise ValueError("invalid thermostat type")
    if values["target_mode"] is not None:
        modes = {
            mode
            for config in api.SUPPORTED_THERMOSTATS.values()
            for mode in config.get("modes", [])
        }
        if values["target_mode"] not in modes:
            raise ValueError("invalid thermostat mode")
    if values["input_file"] is not None:
        values["input_file"] = util.safe_cli_path(values["input_file"])


def _supervisor_command(runtime_args: List[str]) -> List[str]:
    """Build a command using only recognized supervisor options."""
    options = (
        ("thermostat_type", "t", str),
        ("zone", "z", int),
        ("poll_time", "p", int),
        ("connection_time", "c", int),
        ("tolerance", "d", int),
        ("target_mode", "m", str),
        ("measurements", "n", int),
        ("input_file", "f", str),
    )
    parser = _SupervisorArgumentParser(add_help=False, allow_abbrev=False)
    for name, short, value_type in options:
        parser.add_argument(f"--{name}", f"-{short}", type=value_type)

    # Positional values are converted to fixed option names before parsing.
    if runtime_args and not runtime_args[0].startswith("-"):
        if runtime_args[0].isdecimal() and int(runtime_args[0]) in (
            api.SUPPORTED_THERMOSTATS[api.DEFAULT_THERMOSTAT]["zones"]
        ):
            runtime_args = [api.DEFAULT_THERMOSTAT] + runtime_args
        if len(runtime_args) > len(options):
            raise ValueError("too many supervisor arguments")
        runtime_args = [
            f"--{option[0]}={value}" for option, value in zip(options, runtime_args)
        ]
    values = vars(parser.parse_args(runtime_args))
    _validate_supervisor_values(values)

    return [sys.executable, "-u", "-m", "src.supervise"] + [
        f"--{name}={values[name]}" for name, _, _ in options if values[name] is not None
    ]


def create_app():
    """Create the flask object."""
    app_ = Flask(__name__)

    # Set a secret key for CSRF protection
    # In production, configure a persistent secret key.
    secret_key = env.get_config_value("SECRET_KEY")
    if not secret_key:
        # Generate a random secret key for development/testing

        secret_key = secrets.token_hex(32)
    app_.config["SECRET_KEY"] = secret_key

    # override JSONEncoder
    # Note: json_encoder is deprecated in Flask 2.2+, but still functional
    app_.json_encoder = flg.CustomJSONEncoder  # type: ignore[attr-defined]

    return app_


# create the flask app
app = create_app()
# Initialize rate limiter
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["200 per day", "60 per hour"],
    storage_uri=env.get_flask_limiter_storage_uri(),
)
csrf = CSRFProtect(app)  # enable CSRF protection
ip_ban = flg.initialize_ipban(app)  # hacker BlockListing agent
flg.set_flask_cookie_config(app)
flg.print_flask_config(app)


@app.route("/favicon.ico")
def favicon():
    """Faviocon displayed in browser tab."""
    return app.send_static_file("honeywell.ico")


@app.route("/data")
@limiter.limit("1 per minute")
def index():
    """index route"""
    runtime_argv = argv or ["supervisor_flask_server"]
    try:
        command = _supervisor_command(runtime_argv[1:])
    except ValueError:
        return Response("Invalid supervisor arguments", status=400)

    def run_supervise():
        supervisor_argv = [runtime_argv[0]] + command[4:]
        sup.argv = supervisor_argv
        api.uip = api.UserInputs(supervisor_argv)
        thermostat_type = api.uip.get_user_inputs(
            api.uip.zone_name, api.input_flds.thermostat_type
        )
        zone = api.uip.get_user_inputs(api.uip.zone_name, api.input_flds.zone)
        measurement_cnt = api.uip.get_user_inputs(
            api.uip.zone_name, api.input_flds.measurements
        )
        title = (
            f"{thermostat_type} thermostat zone {zone}, "
            f"{measurement_cnt} measurements"
        )
        yield f"<!doctype html><title>{title}</title>"

        with Popen(
            command,
            stdin=DEVNULL,
            stdout=PIPE,
            stderr=STDOUT,
            bufsize=1,
            universal_newlines=True,
        ) as p_out:
            if p_out.stdout is not None:
                for i, line in enumerate(p_out.stdout):
                    print(f"DEBUG: line {i}: {line}", file=sys.stderr)
                    yield "<code>{}</code>".format(html.escape(line.rstrip("\n")))
                    yield "<br>\n"

    return Response(run_supervise(), mimetype="text/html")


if __name__ == "__main__":
    argv = sys.argv[:]
    # enable logging to STDERR for Flask
    util.log_stdout_to_stderr = True

    # show the page in browser
    webbrowser.open(flask_url, new=2)
    flg.schedule_ipban_block_list_report(ip_ban, debug_mode=False)
    app.run(
        host=flask_ip_address,
        port=FLASK_PORT,
        debug=False,  # True causes 2 tabs to open, enables auto-reload
        threaded=True,  # threaded=True may speed up rendering on web page
        ssl_context=FLASK_SSL_CERT,
    )
