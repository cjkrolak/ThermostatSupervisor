"""KumoCloud integration using local API for data."""

# built-in imports
import json
import logging
import os
import pprint
import time

# third-party imports
import requests

# local imports
from src import environment as env
from src import kumolocal_config
from src import thermostat_api as api
from src import thermostat_common as tc
from src import utilities as util

# pykumo
PYKUMO_DEBUG = False  # debug uses local pykumo repo instead of pkg
if PYKUMO_DEBUG and not env.is_azure_environment():
    mod_path = "..\\pykumo\\pykumo"
    if env.is_interactive_environment():
        mod_path = "..\\" + mod_path
    pykumo = env.dynamic_module_import("pykumo", mod_path)
else:
    import pykumo  # noqa E402, from path / site packages

# v3 cloud API settings, mirroring the working kumocloud.py implementation.
APPLICATION_JSON = "application/json"

# Legacy (v2) KumoCloud login endpoint, still served by geo-c.kumocloud.com.
# Used only as a fallback: since ~2026-08 the v3 API stopped returning the
# per-device 'password'/'cryptoSerial' needed for local control, while some
# accounts still receive them from v2. See
# https://github.com/dlarrick/pykumo/issues/78.
V2_LOGIN_URL = "https://geo-c.kumocloud.com/login"
V2_APP_VERSION = "2.2.0"
V2_TIMEOUT = (10, 30)  # (connect, read)

# Path for the local credential cache. Local (LAN) control needs a per-device
# 'password' and 'cryptoSerial' that the cloud may stop returning at any time;
# once obtained they remain valid, so they are persisted here to keep working
# installations running. The file is gitignored (./data is in .gitignore).
CREDENTIAL_CACHE_FILE = "./data/kumolocal_credential_cache.json"

# Fields persisted per device in the credential cache.
CREDENTIAL_CACHE_FIELDS = (
    "label",
    "password",
    "cryptoSerial",
    "mac",
    "unitType",
    "address",
)


def _write_credential_cache_sync(cache_data: dict) -> None:
    """Write the credential cache with owner-only permissions.

    The cache holds per-device local-control secrets, so os.open() with mode
    0o600 is used (mirroring blink.py's token cache) to keep the file
    owner-readable only on POSIX systems.

    inputs:
        cache_data(dict): serial -> credential dict to serialize as JSON.
    returns:
        None
    """
    os.makedirs(os.path.dirname(CREDENTIAL_CACHE_FILE), exist_ok=True)
    fd = os.open(
        CREDENTIAL_CACHE_FILE,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )
    try:
        file_obj = os.fdopen(fd, "w", encoding="utf-8")
    except Exception:
        os.close(fd)
        raise
    with file_obj:
        json.dump(cache_data, file_obj, indent=2)


class SupervisorLogHandler(logging.Handler):
    """Custom logging handler to redirect pykumo logs to supervisor logging."""

    def emit(self, record):
        """
        Emit a log record through the supervisor's log_msg function.

        inputs:
            record(LogRecord): The logging record to emit
        """
        try:
            # Format the message
            msg = self.format(record)

            # Map logging levels to supervisor log modes
            level_mapping = {
                logging.DEBUG: util.DEBUG_LOG + util.DATA_LOG,
                logging.INFO: util.DATA_LOG,
                logging.WARNING: util.DATA_LOG,
                logging.ERROR: util.DATA_LOG + util.STDERR_LOG,
                logging.CRITICAL: util.DATA_LOG + util.STDERR_LOG,
            }

            # Get the appropriate log mode, default to DATA_LOG for unknown levels
            log_mode = level_mapping.get(record.levelno, util.DATA_LOG)

            # Log through supervisor's logging system
            util.log_msg(f"[pykumo] {msg}", mode=log_mode, file_name="kumo_log.txt")
        except Exception:
            # Fallback to avoid breaking logging completely
            self.handleError(record)


class KumoCloudV3Compatible(pykumo.KumoCloudV3):  # type: ignore[name-defined]
    """KumoCloud v3 client using the same requests as kumocloud.py.

    kumocloud.py authenticates successfully against the KumoCloud v3 API while
    pykumo's stock v3 client ends up with zero configured units. The login
    request itself is identical in both clients; the differences are in the
    REST accessors used after login:

    * kumocloud.py reads device data from ``/v3/devices/{serial}`` while pykumo
      reads ``/v3/devices/{serial}/status``. When the ``/status`` variant
      returns nothing, ``cryptoSerial`` is never retrieved and pykumo discards
      every unit, logging "Setup complete: 0 units configured".
    * kumocloud.py requests zones from ``/v3/sites/{site_id}/zones/`` (trailing
      slash) while pykumo omits the trailing slash.
    * kumocloud.py sends browser style ``Accept``/``Accept-Language`` headers
      on every authenticated request.

    Only those accessors are overridden here, so pykumo's Socket.IO logic for
    retrieving the local device password is reused unchanged.
    """

    def _auth_headers(self) -> dict:
        """Return authenticated request headers matching kumocloud.py.

        returns:
            (dict): request headers including the bearer token.
        """
        headers = super()._auth_headers()
        headers.update(
            {
                "Accept": f"{APPLICATION_JSON}, text/plain, */*",
                "Accept-Language": "en-US, en",
            }
        )
        return headers

    def get_zones(self, site_id: str) -> list:
        """Return the zones for a site, preferring the kumocloud.py endpoint.

        inputs:
            site_id(str): site identifier.
        returns:
            (list): list of zone dicts, empty list if unavailable.
        """
        result = self._get(f"/v3/sites/{site_id}/zones/")
        if isinstance(result, list) and result:
            return result
        # fall back to pykumo's endpoint (no trailing slash)
        return super().get_zones(site_id)

    def get_device_status(self, serial: str):
        """Return device data, falling back to the kumocloud.py endpoint.

        pykumo only queries ``/v3/devices/{serial}/status``. If that response
        is missing (or lacks ``cryptoSerial``), the ``/v3/devices/{serial}``
        endpoint used by kumocloud.py is queried and merged in so local
        credentials can still be assembled.

        inputs:
            serial(str): device serial number.
        returns:
            (dict, None): merged device data, or None if nothing was returned.
        """
        status = super().get_device_status(serial)
        if isinstance(status, dict) and status.get("cryptoSerial"):
            return status

        device = self._get(f"/v3/devices/{serial}")
        if not isinstance(device, dict):
            return status

        merged = dict(status) if isinstance(status, dict) else {}
        for key, value in device.items():
            if value not in (None, "") and not merged.get(key):
                merged[key] = value
        return merged

    def get_all_device_credentials(self) -> dict:
        """Return credentials for all devices on the account.

        Supplements pykumo's Socket.IO password lookup with the password
        reported by the REST device endpoint when the Socket.IO round-trip
        does not return one.

        returns:
            (dict): serial -> credential dict.
        """
        devices = super().get_all_device_credentials()
        if not isinstance(devices, dict):
            return {}
        for serial, device in devices.items():
            if device.get("password"):
                continue
            status = self.get_device_status(serial)
            if isinstance(status, dict) and status.get("password"):
                device["password"] = status["password"]
        return devices


class ThermostatClass(
    pykumo.KumoCloudAccount, tc.ThermostatCommon  # type: ignore[name-defined]
):
    """KumoCloud thermostat functions."""

    def __init__(self, zone, verbose=True):
        """
        Constructor, connect to thermostat.

        inputs:
            zone(str):  zone of thermostat.
            verbose(bool): debug flag.
        """
        # KumoCloud server authentication credentials.
        self.KC_UNAME_KEY = "KUMO_USERNAME"
        self.KC_PASSWORD_KEY = "KUMO_PASSWORD"
        self.kc_uname = env.get_config_value(
            self.KC_UNAME_KEY, "<" + self.KC_UNAME_KEY + api.KEY_MISSING_SUFFIX
        )
        self.kc_pwd = env.get_config_value(
            self.KC_PASSWORD_KEY, "<" + self.KC_PASSWORD_KEY + api.KEY_MISSING_SUFFIX
        )

        # construct the superclass
        # call both parent class __init__
        self.args = [self.kc_uname, self.kc_pwd]
        # v3 authentication diagnostics, populated by _fetch_v3_device_credentials
        self.v3_login_ok = False
        self.v3_devices_discovered = 0
        self.v3_local_credentials_returned = 0
        # kumocloud account init sets the self._url
        pykumo.KumoCloudAccount.__init__(self, *self.args)  # type: ignore[attr-defined]
        tc.ThermostatCommon.__init__(self)

        # integrate pykumo logger with supervisor logging system
        self._setup_pykumo_logging()

        # set tstat type and debug flag
        self.thermostat_type = kumolocal_config.ALIAS
        self.verbose = verbose

        # configure zone info
        self.zone_number = int(zone)
        self.zone_name = self.get_zone_name()
        self.device_id = None  # initialize
        self.device_id = self.get_target_zone_id(self.zone_number)
        self.serial_number = None  # will be populated when unit is queried.

        # detect local network availability for this zone
        self.detect_local_network_availability()

    def _apply_configured_address_for_zone(self, zone_number, device_id):
        """Apply the configured local IP address to a single PyKumo device.

        The supervisor's zone numbering is configured in `kumolocal_config.metadata`.
        During a run, `ThermostatZone.get_zone_name()` queries the device and returns
        its name. Historically, this name was also written back into the global
        metadata dict. That mutation can break label->IP matching (and cause
        `device_authentication_error` responses) if a prior zone lookup mapped to a
        different device than expected.

        To keep address assignment deterministic and independent of any runtime name
        mutations, we always apply the per-zone configured IP directly to the
        selected device object.

        inputs:
            zone_number(int): supervisor zone number.
            device_id(obj): PyKumo device instance.
        returns:
            None
        """
        if not isinstance(zone_number, int):
            return
        zone_meta = kumolocal_config.metadata.get(zone_number)
        if not zone_meta:
            return
        ip_address = zone_meta.get("ip_address")
        if not ip_address or ip_address == "0.0.0.0":
            return
        try:
            # PyKumoBase stores the target address as a protected attribute.
            # Setting it here ensures the status query uses the correct adapter.
            if getattr(device_id, "_address", None) != ip_address:
                setattr(device_id, "_address", ip_address)
        except Exception as exc:
            util.log_msg(
                f"Warning: failed to apply configured IP {ip_address} for zone "
                f"{zone_number}: {exc}",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )

    def _get_configured_zone_ip_address(self, zone_number) -> str | None:
        """Return the configured local IP address for a zone when available.

        inputs:
            zone_number(int): supervisor zone number.
        returns:
            (str, None): configured IP address or None when unavailable.
        """
        if not isinstance(zone_number, int):
            return None
        zone_meta = kumolocal_config.metadata.get(zone_number)
        if not zone_meta:
            return None
        ip_address = zone_meta.get("ip_address")
        if not ip_address or ip_address == "0.0.0.0":
            return None
        return str(ip_address)

    def _get_device_by_configured_ip(self, kumos, zone_number):
        """Return the device whose current address matches the configured zone IP.

        inputs:
            kumos(dict): mapping of zone names to PyKumo device objects.
            zone_number(int): supervisor zone number.
        returns:
            (tuple[str, object] | tuple[None, None]): matched zone name and device.
        """
        configured_ip = self._get_configured_zone_ip_address(zone_number)
        if configured_ip is None:
            return None, None

        for candidate_zone_name, candidate_device_id in kumos.items():
            if getattr(candidate_device_id, "_address", None) == configured_ip:
                return candidate_zone_name, candidate_device_id

        return None, None

    def _normalize_zone_name(self, zone_name) -> str:
        """Return a normalized zone label for deterministic comparisons.

        inputs:
            zone_name(str | None): zone label to normalize.
        returns:
            (str): lowercase alphanumeric-only label.
        """
        if zone_name is None:
            return ""
        return "".join(c.lower() for c in str(zone_name) if c.isalnum())

    def _resolve_zone_number_for_device(self, device_name, local_address):
        """Resolve a discovered device back to the configured supervisor zone.

        inputs:
            device_name(str): zone label returned by Kumo Cloud.
            local_address(str | None): device address currently associated
                with the serial number.
        returns:
            (int | None): configured zone number, or None if no match exists.
        """
        if local_address:
            for zone_number, zone_meta in kumolocal_config.metadata.items():
                if zone_meta.get("ip_address") == local_address:
                    return zone_number

        if not isinstance(device_name, str) or not device_name.strip():
            return None

        exact_matches = [
            zone_number
            for zone_number, zone_meta in kumolocal_config.metadata.items()
            if zone_meta.get("zone_name") == device_name
        ]
        if len(exact_matches) == 1:
            return exact_matches[0]

        normalized_device_name = self._normalize_zone_name(device_name)
        if not normalized_device_name:
            return None

        normalized_matches = [
            zone_number
            for zone_number, zone_meta in kumolocal_config.metadata.items()
            if self._normalize_zone_name(zone_meta.get("zone_name"))
            == normalized_device_name
        ]
        if len(normalized_matches) == 1:
            return normalized_matches[0]

        return None

    def _setup_pykumo_logging(self):
        """
        Configure pykumo loggers to use supervisor logging system.

        This method sets up a custom handler that redirects pykumo log messages
        to the supervisor's log_msg function, ensuring all logging goes to the
        same destination.
        """
        # List of pykumo modules that have loggers
        pykumo_modules = [
            "pykumo.py_kumo_cloud_account",
            # v3 cloud client logs all authentication failures, so route it
            # through supervisor logging to make auth issues visible.
            "pykumo.py_kumo_cloud_account_v3",
            "pykumo.py_kumo",
            "pykumo.py_kumo_base",
            "pykumo.py_kumo_station",
        ]

        for module_name in pykumo_modules:
            try:
                # Get the logger for each pykumo module
                pykumo_logger = logging.getLogger(module_name)

                # Remove any existing handlers to avoid duplicate logging
                for handler in pykumo_logger.handlers[:]:
                    pykumo_logger.removeHandler(handler)

                # Add our custom handler
                supervisor_handler = SupervisorLogHandler()
                supervisor_handler.setLevel(logging.DEBUG)

                # Set a simple formatter
                formatter = logging.Formatter("%(name)s - %(levelname)s - %(message)s")
                supervisor_handler.setFormatter(formatter)

                pykumo_logger.addHandler(supervisor_handler)

                # Match pykumo log level to the main application's level:
                # DEBUG when debug mode is enabled, WARNING otherwise to
                # suppress INFO-level chatter from pykumo while still
                # surfacing warnings and errors.
                app_debug = getattr(util.log_msg, "debug", False)
                pykumo_log_level = logging.DEBUG if app_debug else logging.WARNING
                pykumo_logger.setLevel(pykumo_log_level)

                # Prevent propagation to avoid duplicate messages
                pykumo_logger.propagate = False

            except Exception as exc:
                # Log setup failure but don't break initialization
                util.log_msg(
                    f"Failed to setup logging for {module_name}: {exc}",
                    mode=util.DATA_LOG + util.STDERR_LOG,
                    func_name=1,
                )

    def get_zone_name(self):
        """
        Return the name associated with the zone number from metadata dict.

        inputs:
            None
        returns:
            (str) zone name
        """
        return kumolocal_config.metadata[self.zone_number]["zone_name"]

    def _apply_local_addresses(self):
        """Apply IP addresses from kumolocal_config.metadata to pykumo units.

        Matches each pykumo unit's label against zone names in
        kumolocal_config.metadata and sets the unit's address directly.
        This bypasses pykumo's probe_ip authentication, which may fail when
        the cloud-provided credentials cannot authenticate against the local
        device API.

        inputs:
            None
        returns:
            None
        """
        # Build normalized zone_name -> ip_address mapping from config
        name_to_ip = {}
        for meta in kumolocal_config.metadata.values():
            zone_name = meta.get("zone_name", "")
            ip = meta.get("ip_address", "")
            if zone_name and ip and ip != "0.0.0.0":
                normalized = "".join(c.lower() for c in zone_name if c.isalnum())
                name_to_ip[normalized] = ip

        if not name_to_ip:
            return

        # pylint: disable=access-member-before-definition
        for unit in self._units.values():
            label = unit.get("label", "")
            normalized_label = "".join(c.lower() for c in label if c.isalnum())
            ip = name_to_ip.get(normalized_label)
            if ip:
                unit["address"] = ip
                util.log_msg(
                    f"Applied local address {ip} for unit '{label}'",
                    mode=util.DEBUG_LOG + util.STDOUT_LOG,
                    func_name=1,
                )

    def _load_credential_cache(self) -> dict:
        """Return previously cached device credentials from disk.

        Local-control secrets do not rotate when the cloud stops publishing
        them, so a cache written by an earlier successful run keeps kumolocal
        working after the cloud-side change described in
        https://github.com/dlarrick/pykumo/issues/78.

        inputs:
            None
        returns:
            (dict): serial -> credential dict, empty dict when unavailable.
        """
        if not os.path.exists(CREDENTIAL_CACHE_FILE):
            return {}
        try:
            with open(CREDENTIAL_CACHE_FILE, "r", encoding="utf-8") as file_obj:
                cache = json.load(file_obj)
        except (json.JSONDecodeError, OSError) as exc:
            util.log_msg(
                f"kumolocal could not read credential cache: {exc}",
                mode=util.DATA_LOG + util.STDERR_LOG,
                func_name=1,
            )
            return {}
        if not isinstance(cache, dict):
            return {}
        return {
            serial: device
            for serial, device in cache.items()
            if isinstance(device, dict)
            and device.get("password")
            and device.get("cryptoSerial")
        }

    def _save_credential_cache(self, devices: dict) -> None:
        """Persist device credentials so future runs survive cloud changes.

        Only devices with complete local credentials are stored, and the file
        is rewritten only when its contents would change, to avoid needless
        writes on every refresh.

        inputs:
            devices(dict): serial -> credential dict.
        returns:
            None
        """
        cache = {
            serial: {field: device.get(field, "") for field in CREDENTIAL_CACHE_FIELDS}
            for serial, device in devices.items()
            if device.get("password") and device.get("cryptoSerial")
        }
        if not cache or cache == self._load_credential_cache():
            return
        try:
            _write_credential_cache_sync(cache)
        except OSError as exc:
            util.log_msg(
                f"kumolocal could not write credential cache: {exc}",
                mode=util.DATA_LOG + util.STDERR_LOG,
                func_name=1,
            )
            return
        util.log_msg(
            f"kumolocal cached local credentials for {len(cache)} device(s)",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )

    def _fetch_v2_device_credentials(self) -> dict:
        """Return device credentials from the legacy (v2) KumoCloud API.

        The v2 login response embeds the per-device local credentials in the
        same zoneTable structure that pykumo already parses, so the response is
        handed to pykumo's parser rather than re-implementing it. Per
        https://github.com/dlarrick/pykumo/issues/78 this endpoint returns null
        for invalid credentials and HTTP 500 for accounts migrated to the
        Comfort service, so both are reported without raising.

        inputs:
            None
        returns:
            (dict): serial -> credential dict, empty dict when unavailable.
        """
        response = self._post_v2_login()
        if response is None:
            return {}
        try:
            raw_json = response.json()
        except ValueError:
            return {}
        if not raw_json:
            # v2 returns 200/null for an unknown user or a bad password.
            util.log_msg(
                "kumolocal v2 fallback: login rejected (empty response)",
                mode=util.DATA_LOG + util.STDERR_LOG,
                func_name=1,
            )
            return {}
        units = self._extract_v2_units(raw_json)
        util.log_msg(
            f"kumolocal v2 fallback returned credentials for {len(units)} device(s)",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
        return units

    def _post_v2_login(self):
        """Post credentials to the legacy v2 login endpoint.

        inputs:
            None
        returns:
            (requests.Response, None): response, or None when unusable.
        """
        headers = {
            "Accept": f"{APPLICATION_JSON}, text/plain, */*",
            "Accept-Encoding": "gzip, deflate, br",
            "Accept-Language": "en-US,en;q=0.9",
            "Content-Type": APPLICATION_JSON,
        }
        body = {
            "username": self._username,
            "password": self._password,
            "appVersion": V2_APP_VERSION,
        }
        try:
            response = requests.post(
                V2_LOGIN_URL, headers=headers, json=body, timeout=V2_TIMEOUT
            )
        except requests.exceptions.RequestException as exc:
            util.log_msg(
                f"kumolocal v2 fallback request failed: {exc}",
                mode=util.DATA_LOG + util.STDERR_LOG,
                func_name=1,
            )
            return None
        if response.status_code == 500:
            # documented symptom of an account migrated to the Comfort service:
            # v2 authenticates, then fails rendering the legacy site payload.
            util.log_msg(
                "kumolocal v2 fallback unavailable (HTTP 500), which indicates"
                " this account has been migrated to the Comfort service",
                mode=util.DATA_LOG + util.STDERR_LOG,
                func_name=1,
            )
            return None
        if not response.ok:
            util.log_msg(
                f"kumolocal v2 fallback failed: HTTP {response.status_code}",
                mode=util.DATA_LOG + util.STDERR_LOG,
                func_name=1,
            )
            return None
        return response

    def _extract_v2_units(self, raw_json) -> dict:
        """Parse a legacy v2 login payload using pykumo's zoneTable parser.

        inputs:
            raw_json(list): raw v2 login response.
        returns:
            (dict): serial -> credential dict.
        """
        saved_kumo_dict = self._kumo_dict
        try:
            self._kumo_dict = raw_json
            return dict(self._extract_cached_units())
        finally:
            self._kumo_dict = saved_kumo_dict

    @staticmethod
    def _has_local_credentials(devices: dict) -> bool:
        """Return True when any device has complete local credentials.

        inputs:
            devices(dict): serial -> credential dict.
        returns:
            (bool): True if at least one device is usable for local control.
        """
        return any(
            device.get("password") and device.get("cryptoSerial")
            for device in devices.values()
        )

    @staticmethod
    def _merge_credentials(primary: dict, supplement: dict) -> dict:
        """Return primary devices with blank fields filled in from supplement.

        Devices present only in supplement are added. Existing values in
        primary always win, so fresh cloud data is never overwritten by older
        cached or v2 data.

        inputs:
            primary(dict): serial -> credential dict taking precedence.
            supplement(dict): serial -> credential dict used to fill gaps.
        returns:
            (dict): merged serial -> credential dict.
        """
        merged = {serial: dict(device) for serial, device in primary.items()}
        for serial, supplement_device in supplement.items():
            if serial not in merged:
                merged[serial] = dict(supplement_device)
                continue
            for field, value in supplement_device.items():
                if value and not merged[serial].get(field):
                    merged[serial][field] = value
        return merged

    def _collect_device_credentials(self, prefer_cache: bool = False) -> dict:
        """Return device credentials from the cloud, v2 fallback, and cache.

        Order of preference:
        1. cached credentials when ``prefer_cache`` is set and they are complete
        2. the kumocloud-compatible v3 API
        3. the legacy v2 API, when v3 returns no local credentials
        4. the on-disk cache, to fill any remaining gaps

        inputs:
            prefer_cache(bool): if True, skip the cloud when the cache is usable.
        returns:
            (dict): serial -> credential dict.
        """
        cached = self._load_credential_cache()
        if prefer_cache and self._has_local_credentials(cached):
            return cached

        devices = self._fetch_v3_device_credentials()
        if not self._has_local_credentials(devices):
            devices = self._merge_credentials(
                devices, self._fetch_v2_device_credentials()
            )
        return self._merge_credentials(devices, cached)

    def _fetch_v3_device_credentials(self) -> dict:
        """Return device credentials from the kumocloud-compatible v3 API.

        inputs:
            None
        returns:
            (dict): serial -> credential dict, empty dict on failure.
        """
        try:
            client = KumoCloudV3Compatible(self._username, self._password)
            # login explicitly so a credential-withholding account (which logs
            # in fine) can be distinguished from a genuine credential failure.
            self.v3_login_ok = bool(client.login())
            devices = client.get_all_device_credentials()
        except Exception as exc:  # pylint: disable=broad-except
            # any failure falls back to pykumo's stock setup path.
            util.log_msg(
                f"kumolocal v3 credential fetch failed: {exc}",
                mode=util.DATA_LOG + util.STDERR_LOG,
                func_name=1,
            )
            return {}
        if not isinstance(devices, dict):
            return {}
        self.v3_devices_discovered = len(devices)
        self.v3_local_credentials_returned = sum(
            1
            for device in devices.values()
            if device.get("password") and device.get("cryptoSerial")
        )
        return devices

    def _local_credentials_withheld(self) -> bool:
        """Return True when the cloud logged in but withheld local credentials.

        Local (LAN) control requires a per-device ``password`` and
        ``cryptoSerial``, which kumocloud never needs because it only uses the
        cloud JWT. Since mid-2026 the KumoCloud v3 API has stopped returning
        those two secrets for many accounts, so login and device discovery both
        succeed while no unit can be configured for local control. See
        https://github.com/dlarrick/pykumo/issues/78.

        inputs:
            None
        returns:
            (bool): True if login and discovery succeeded with no credentials.
        """
        return bool(
            getattr(self, "v3_login_ok", False)
            and getattr(self, "v3_devices_discovered", 0) > 0
            and getattr(self, "v3_local_credentials_returned", 0) == 0
        )

    def try_setup(self, candidate_ips=None, prefer_cache=False):
        """Set up the account using the kumocloud-compatible v3 auth flow.

        Overrides KumoCloudAccount.try_setup so kumolocal authenticates with
        the same v3 API requests that work for kumocloud, then falls back to
        the legacy v2 API and finally to the on-disk credential cache. If none
        of those yield usable credentials, pykumo's stock implementation is
        used so behavior is unchanged when the stock flow works.

        inputs:
            candidate_ips(dict): optional {mac: ip} map for DHCP discovery.
            prefer_cache(bool): if True, prefer cached units over cloud fetch.
        returns:
            (bool): True if at least one unit was configured.
        """
        devices = self._collect_device_credentials(prefer_cache)
        units = {
            serial: self._parse_unit(dict(device, serial=serial))
            for serial, device in devices.items()
            if device.get("password") and device.get("cryptoSerial")
        }
        if not units:
            return super().try_setup(
                candidate_ips=candidate_ips, prefer_cache=prefer_cache
            )

        self._units = units
        # store the v2-like cache structure pykumo expects for later reuse.
        zone_table = {
            serial: dict(device, serial=serial) for serial, device in devices.items()
        }
        self._kumo_dict = [{}, {}, {"children": [{"zoneTable": zone_table}]}]
        self._need_fetch = False
        # persist credentials so a later cloud-side change cannot break setup.
        self._save_credential_cache(devices)
        util.log_msg(
            f"kumolocal v3 authentication configured {len(units)} unit(s)",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
        return True

    def _fetch_if_needed(self):
        """Fetch configuration from server if not already done.

        Overrides KumoCloudAccount._fetch_if_needed to then apply
        locally-configured IP addresses from kumolocal_config.metadata
        directly to pykumo units. This ensures devices whose cloud-registered
        address is missing, empty, or stale are always reachable via the
        configured local IPs, regardless of whether pykumo's probe_ip
        authentication succeeds.

        try_setup() (which includes probe_ip for each device) is only called
        on first initialization or after reconnect (when self._units is empty).
        On periodic refreshes triggered by refresh_zone_info(), probe_ip is
        skipped to avoid unnecessary connection attempts and timeout warnings
        for devices that are temporarily unavailable.

        inputs:
            None
        returns:
            None
        """
        if self._need_fetch:  # pylint: disable=access-member-before-definition
            # pylint: disable=access-member-before-definition
            if not getattr(self, "_units", {}):
                # First initialization or after reconnect: run full cloud setup.
                # try_setup() fetches V3 credentials and calls probe_ip per device.
                self.try_setup()  # sets self._need_fetch = False internally
                # Apply local IPs only after full setup, not on every refresh.
                self._apply_local_addresses()
            else:
                # Credentials already loaded; skip try_setup/probe_ip on refresh.
                # pylint: disable=access-member-before-definition
                self._need_fetch = False

    def get_target_zone_id(self, zone=0):
        """
        Return the target zone ID.

        inputs:
            zone(int): zone number.
        returns:
            (obj): PyKumo object
        """
        # populate the zone dictionary
        # establish local interface to kumos, must be on local net
        # init_update_status=False avoids calling update_status() for every
        # zone at creation time; only the matched zone is updated below.
        kumos = self._make_pykumos_with_retry()
        matched_zone_name, device_id = self._resolve_zone_device(kumos, zone)
        if device_id is None:
            self._raise_zone_lookup_error(kumos, zone)

        self.zone_name = matched_zone_name
        # print zone name the first time it is known
        if self.device_id is None and self.verbose:
            util.log_msg(
                f"zone {zone} name='{self.zone_name}', device_id={device_id}",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )
        self.device_id = device_id

        # Ensure this zone's device uses the configured local IP address.
        self._apply_configured_address_for_zone(zone, device_id)

        # Fetch status only for the matched zone, not every zone in the account.
        # This prevents timeout warnings for unmonitored zones that are offline.
        if hasattr(device_id, "update_status"):
            device_id.update_status()

        # return the target zone object
        return self.device_id

    def _make_pykumos_with_retry(self, retries=1, retry_delay_sec=5):
        """Return pykumo zone dict, retrying once on a blank (auth) result.

        pykumo's KumoCloud V3 credential fetch involves a live cloud login
        plus a Socket.IO round-trip to obtain each device's local password.
        That round-trip can fail transiently (e.g. slow/lossy network) even
        when the account credentials are valid, unlike kumocloud.py's simpler
        token-only authentication. Retrying once before giving up avoids
        surfacing a spurious authentication error for a transient failure.

        inputs:
            retries(int): number of retry attempts after the initial attempt.
            retry_delay_sec(int): seconds to wait before each retry.
        returns:
            (dict): mapping of zone name to PyKumo object, may be empty.
        """
        kumos = self.make_pykumos(init_update_status=False)
        attempt = 0
        while not kumos and attempt < retries:
            if self._local_credentials_withheld():
                # login and discovery both worked; the cloud is deliberately
                # withholding local credentials, so retrying cannot help.
                break
            attempt += 1
            util.log_msg(
                "kumolocal returned no zones, retrying "
                f"({attempt}/{retries}) in {retry_delay_sec}s...",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )
            time.sleep(retry_delay_sec)
            # force a fresh fetch attempt on the underlying pykumo account
            self._need_fetch = True
            kumos = self.make_pykumos(init_update_status=False)
        return kumos

    def _resolve_zone_device(self, kumos, zone):
        """Resolve a device with compatibility fallbacks."""
        matched_zone_name, device_id = self._get_device_by_configured_ip(kumos, zone)
        if device_id is not None:
            return matched_zone_name, device_id

        device_id = kumos.get(self.zone_name)
        if device_id is not None:
            return self.zone_name, device_id

        matched_zone_name, device_id = self._get_device_by_normalized_zone_name(kumos)
        if device_id is not None:
            return matched_zone_name, device_id

        # Final fallback to zone order (0=first thermostat, 1=second, etc.)
        if isinstance(zone, int) and 0 <= zone < len(kumos):
            return list(kumos.items())[zone]
        return self.zone_name, None

    def _get_device_by_normalized_zone_name(self, kumos):
        """Return an exact or uniquely normalized match for the configured zone."""
        if not isinstance(self.zone_name, str) or not self.zone_name.strip():
            return self.zone_name, None

        exact_matches = [
            (candidate_zone_name, candidate_device_id)
            for candidate_zone_name, candidate_device_id in kumos.items()
            if candidate_zone_name == self.zone_name
        ]
        if len(exact_matches) == 1:
            return exact_matches[0]

        target_zone_name = self._normalize_zone_name(self.zone_name)
        if not target_zone_name:
            return self.zone_name, None

        normalized_matches = [
            (candidate_zone_name, candidate_device_id)
            for candidate_zone_name, candidate_device_id in kumos.items()
            if self._normalize_zone_name(candidate_zone_name) == target_zone_name
        ]
        if len(normalized_matches) == 1:
            return normalized_matches[0]
        if len(normalized_matches) > 1:
            raise KeyError(
                f"Configured zone name '{self.zone_name}' is ambiguous in "
                f"kumolocal zones: {[name for name, _ in normalized_matches]}"
            )

        return self.zone_name, None

    def _raise_zone_lookup_error(self, kumos, zone) -> None:
        """Raise an informative error for unresolved zone lookups.

        If no kumolocal zones were returned at all, the account failed to
        authenticate with (or fetch data from) the KumoCloud service, mirroring
        the AuthenticationError raised elsewhere in this module (see
        `_validate_kumocloud_serial_numbers`) and in kumocloud.py. Raising a
        plain KeyError in that case is misleading, since it looks like a zone
        name typo rather than an authentication/connectivity failure.

        When the cloud login succeeded and devices were discovered but no local
        credentials were returned, the credentials are the problem, not the
        account, so a distinct message is raised (see
        `_local_credentials_withheld`).
        """
        available_zone_names = list(kumos.keys())
        if not available_zone_names:
            if self._local_credentials_withheld():
                raise tc.AuthenticationError(
                    "kumolocal cloud login succeeded and "
                    f"{self.v3_devices_discovered} device(s) were discovered, "
                    "but no local credentials (password/cryptoSerial) were "
                    "available from the KumoCloud v3 API, the legacy v2 API, "
                    f"or the credential cache ({CREDENTIAL_CACHE_FILE}), so "
                    "local control cannot be established. Your account "
                    "credentials are valid; this is a server-side change on "
                    "the KumoCloud service, see "
                    "https://github.com/dlarrick/pykumo/issues/78."
                    " Use kumocloud instead of kumolocal until local"
                    " credentials are available again."
                )
            raise tc.AuthenticationError(
                "kumolocal meta data is blank, probably"
                " due to an Authentication Error,"
                " check your credentials."
            )
        valid_range = f"[0..{len(available_zone_names) - 1}]"
        raise KeyError(
            f"Configured zone name '{self.zone_name}' was not found in available "
            f"kumolocal zones: {available_zone_names}, and zone index {zone!r} "
            f"is out of valid range {valid_range}."
        )

    def detect_local_network_availability(self):
        """
        Detect if kumolocal devices are available on the local network.

        Updates kumolocal_config.metadata with detected network information.

        inputs:
            None
        returns:
            None (updates metadata dict)
        """
        try:
            serial_num_lst = self._get_indoor_units_list()
            if not serial_num_lst:
                return

            self._check_zones_availability(serial_num_lst)

        except Exception as exc:
            self._handle_detection_error(exc)

    def _get_indoor_units_list(self):
        """Get list of indoor units."""
        serial_num_lst = list(self.get_indoor_units())

        if not serial_num_lst and self.verbose:
            util.log_msg(
                "No kumolocal units found in kumocloud account",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )

        return serial_num_lst

    def _check_zones_availability(self, serial_num_lst):
        """Check availability for each discovered device."""
        for serial_number in serial_num_lst:
            self._process_zone_availability(serial_number)

    def _process_zone_availability(self, serial_number):
        """Process availability check for a single discovered device."""
        local_address = self.get_address(serial_number)
        device_name = self.get_name(serial_number)
        zone_idx = self._resolve_zone_number_for_device(device_name, local_address)
        if zone_idx is None:
            if self.verbose:
                util.log_msg(
                    f"Warning: could not map Kumo device '{device_name}' at "
                    f"{local_address} to a configured zone",
                    mode=util.DEBUG_LOG + util.STDOUT_LOG,
                    func_name=1,
                )
            return

        if self._has_valid_local_address(local_address):
            self._check_and_update_available_zone(zone_idx, device_name, local_address)
        else:
            self._update_unavailable_zone(zone_idx, device_name)

    def _has_valid_local_address(self, local_address):
        """Check if local address is valid."""
        return local_address and local_address != "0.0.0.0"

    def _check_and_update_available_zone(self, zone_idx, device_name, local_address):
        """Check and update zone with valid local address."""
        is_available, detected_ip = util.is_host_on_local_net(
            host_name=device_name,
            ip_address=local_address,
            verbose=self.verbose,
        )

        if self.verbose:
            print(f"is_available={is_available}, detected_ip={detected_ip}")

        self._update_zone_metadata(zone_idx, device_name, local_address, is_available)

    def _update_zone_metadata(self, zone_idx, device_name, local_address, is_available):
        """Update zone metadata with detection results."""
        zone_meta = kumolocal_config.metadata[zone_idx]
        zone_meta["host_name"] = device_name
        zone_meta["local_net_available"] = is_available

        if self.verbose:
            status = "available" if is_available else "not available"
            util.log_msg(
                f"Zone {zone_idx} ({device_name}): "
                f"local network {status} at {local_address}",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )

    def _update_unavailable_zone(self, zone_idx, device_name):
        """Update zone metadata for unavailable zone."""
        zone_meta = kumolocal_config.metadata[zone_idx]
        zone_meta["local_net_available"] = False

        if self.verbose:
            util.log_msg(
                f"Zone {zone_idx} ({device_name}): "
                f"no local address available from kumocloud",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )

    def _handle_detection_error(self, exc):
        """Handle detection errors."""
        if self.verbose:
            util.log_msg(
                f"Warning: local network detection failed: {exc}",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )

    def _get_indoor_unit_serial_numbers(self):
        """Fetch indoor unit serial numbers with timeout retry handling."""
        try:
            return list(self.get_indoor_units())
        except UnboundLocalError:
            util.log_msg(
                "WARNING: Kumocloud refresh failed due to timeout",
                mode=util.BOTH_LOG,
                func_name=1,
            )
            time.sleep(10)
            return list(self.get_indoor_units())

    def _validate_kumocloud_serial_numbers(self, serial_num_lst):
        """Validate serial numbers returned from Kumocloud."""
        if serial_num_lst:
            return
        raise tc.AuthenticationError(
            "pykumo meta data is blank, probably"
            " due to an Authentication Error,"
            " check your credentials."
        )

    def _log_kumocloud_unit_connection_data(self, serial_num_lst):
        """Log indoor unit serial numbers and connection details."""
        util.log_msg(
            f"indoor unit serial numbers: {str(serial_num_lst)}",
            mode=util.DEBUG_LOG + util.STDOUT_LOG,
            func_name=1,
        )
        for serial_number in serial_num_lst:
            util.log_msg(
                f"Unit {self.get_name(serial_number)}: address: "
                f"{self.get_address(serial_number)} credentials: "
                f"{self.get_credentials(serial_number)}",
                mode=util.DEBUG_LOG + util.STDOUT_LOG,
                func_name=1,
            )

    def _get_raw_zone_table(self, raw_data):
        """Extract zone table dictionary from nested raw metadata."""
        if raw_data is None:
            raise KeyError(
                "Raw JSON data is None - likely authentication " "or connection issue"
            )
        if len(raw_data) <= 2:
            raise KeyError(
                "Raw JSON data structure invalid - expected "
                f"at least 3 elements, got {len(raw_data)}"
            )
        level_2_data = raw_data[2]
        if "children" not in level_2_data:
            raise KeyError("Missing 'children' key in raw JSON data at level 2")
        children_data = level_2_data["children"]
        if not children_data:
            raise KeyError("Empty 'children' array in raw JSON data")
        first_child = children_data[0]
        if "zoneTable" not in first_child:
            raise KeyError("Missing 'zoneTable' key in first child of raw JSON data")
        return first_child["zoneTable"]

    def _get_zone_metadata_raw_json(self, serial_num_lst, zone):
        """Return raw metadata for a specific zone with detailed validation."""
        try:
            self.serial_number = serial_num_lst[zone]
        except IndexError as exc:
            raise IndexError(
                f"ERROR: Invalid Zone, index ({zone}) does "
                "not exist in serial number list "
                f"({serial_num_lst})"
            ) from exc

        try:
            zone_table = self._get_raw_zone_table(self.get_raw_json())
            zone_serial = serial_num_lst[zone]
            if zone_serial not in zone_table:
                available_zones = list(zone_table.keys())
                raise KeyError(
                    f"Zone serial number '{zone_serial}' not found "
                    f"in zoneTable. Available zones: {available_zones}"
                )
            return zone_table[zone_serial]
        except KeyError as exc:
            serial_info = (
                serial_num_lst[zone] if zone < len(serial_num_lst) else "unknown"
            )
            error_msg = (
                f"KeyError during metadata retrieval for zone {zone} "
                f"(serial: {serial_info}): {str(exc)}. This often "
                "occurs immediately after setting temperature when "
                "the thermostat metadata structure is temporarily "
                "inconsistent."
            )
            util.log_msg(
                f"ERROR: {error_msg}",
                mode=util.BOTH_LOG,
                func_name=1,
            )
            raise KeyError(error_msg) from exc

    def get_kumocloud_thermostat_metadata(self, zone=None, debug=False, retry=False):
        """Get all thermostat meta data for zone from kumocloud.

        inputs:
            zone(): specified zone, if None will print all zones.
            debug(bool): debug flag.
            retry(bool): if True will retry with extended retry mechanism
        returns:
            (dict): JSON dict
        """
        del debug  # unused

        def _get_metadata_internal():
            serial_num_lst = self._get_indoor_unit_serial_numbers()
            self._validate_kumocloud_serial_numbers(serial_num_lst)
            self._log_kumocloud_unit_connection_data(serial_num_lst)
            if zone is None:
                # returned cached raw data for all zones
                raw_json = self.get_raw_json()  # does not fetch results,
            else:
                raw_json = self._get_zone_metadata_raw_json(serial_num_lst, zone)
            return raw_json

        if retry:
            # Use standardized extended retry mechanism
            return util.execute_with_extended_retries(
                func=_get_metadata_internal,
                thermostat_type=getattr(self, "thermostat_type", "KumoLocal"),
                zone_name=str(getattr(self, "zone_name", zone)),
                number_of_retries=5,
                initial_retry_delay_sec=60,
                exception_types=(
                    UnboundLocalError,
                    tc.AuthenticationError,
                    IndexError,
                    KeyError,
                    ConnectionError,
                    TimeoutError,
                ),
                email_notification=None,  # KumoLocal doesn't import email_notification
            )
        else:
            # Single attempt without retry
            return _get_metadata_internal()

    def get_all_metadata(self, zone=None, retry=False):
        """Get all thermostat meta data for device_id from local API.

        inputs:
            zone(): specified zone
            retry(bool): if True will retry with extended retry mechanism.
        returns:
            (dict): dictionary of meta data.
        """
        return self.get_metadata(zone, retry=retry)

    def get_metadata(self, zone=None, trait=None, parameter=None, retry=False):
        """Get thermostat meta data for device_id from local API.

        inputs:
            zone(str or int): (unused) specified zone
            trait(str): trait or parent key, if None will assume a non-nested
                        dict
            parameter(str): target parameter, if None will return all.
            retry(bool): if True will retry with extended retry mechanism
        returns:
            (dict): dictionary of meta data.
        """
        del trait  # not used on Kumolocal
        del zone  # unused

        def _get_metadata_internal():
            # refresh device status
            self.device_id.update_status()  # type: ignore[attr-defined]
            meta_data = {}
            meta_data["status"] = (
                self.device_id.get_status()  # type: ignore[attr-defined]
            )
            # pylint: disable=protected-access
            meta_data["sensors"] = self.device_id._sensors  # type: ignore[attr-defined]
            # pylint: disable=protected-access
            meta_data["profile"] = self.device_id._profile  # type: ignore[attr-defined]
            if parameter is None:
                return meta_data
            else:
                return meta_data[parameter]

        if retry:
            # Use standardized extended retry mechanism
            return util.execute_with_extended_retries(
                func=_get_metadata_internal,
                thermostat_type="KumoLocal",
                zone_name=str(getattr(self, "zone_name", "unknown")),
                number_of_retries=5,
                initial_retry_delay_sec=60,
                exception_types=(
                    KeyError,
                    AttributeError,
                    ConnectionError,
                    TimeoutError,
                ),
                email_notification=None,  # KumoLocal doesn't import email_notification
            )
        else:
            # Single attempt without retry
            return _get_metadata_internal()

    def print_all_thermostat_metadata(self, zone):
        """Print all metadata for zone to the screen.

        inputs:
            zone(int): specified zone, if None will print all zones.
        returns:
            None, prints result to screen
        """
        self.exec_print_all_thermostat_metadata(self.get_all_metadata, [zone])

    def is_local_network_available(self, zone=None):
        """
        Check if kumolocal device is available on local network.

        inputs:
            zone(int): zone number, defaults to self.zone_number
        returns:
            bool: True if device is available on local network, False otherwise
        """
        zone_number = zone if zone is not None else self.zone_number
        if zone_number in kumolocal_config.metadata:
            value = kumolocal_config.metadata[zone_number].get(
                "local_net_available", False
            )
            # Handle case where value is None (not yet detected)
            return value if value is not None else False
        return False


class ThermostatZone(tc.ThermostatCommonZone):
    """
    KumoCloud single zone on local network.

    Class needs to be updated for multi-zone support.
    """

    def __init__(self, Thermostat_obj, verbose=True):
        """
        Zone constructor.

        inputs:
            Thermostat(obj): Thermostat class instance.
            verbose(bool): debug flag.
        """
        # construct the superclass, requires auth setup first
        super().__init__()

        # runtime parameter defaults
        self.poll_time_sec = 10 * 60  # default to 10 minutes
        self.connection_time_sec = 8 * 60 * 60  # default to 8 hours

        # server data cache expiration parameters
        self.fetch_interval_sec = 60  # age of server data before refresh
        self.last_fetch_time = time.time() - 2 * self.fetch_interval_sec

        # switch config for this thermostat
        self.system_switch_position[tc.ThermostatCommonZone.COOL_MODE] = "cool"
        self.system_switch_position[tc.ThermostatCommonZone.HEAT_MODE] = "heat"
        self.system_switch_position[tc.ThermostatCommonZone.OFF_MODE] = "off"
        self.system_switch_position[tc.ThermostatCommonZone.DRY_MODE] = "dry"
        self.system_switch_position[tc.ThermostatCommonZone.AUTO_MODE] = "auto"
        self.system_switch_position[tc.ThermostatCommonZone.FAN_MODE] = "vent"

        # zone info
        self.verbose = verbose
        self.thermostat_type = kumolocal_config.ALIAS
        self.device_id = Thermostat_obj.device_id
        self.Thermostat = Thermostat_obj
        self.zone_number = Thermostat_obj.zone_number
        self.zone_name = Thermostat_obj.zone_name
        self.zone_name = self.get_zone_name()

    def get_zone_name(self):
        """
        Return the name associated with the zone number from device memory.

        inputs:
            None
        returns:
            (str) zone name
        """
        self.refresh_zone_info()
        zone_name = self.device_id.get_name()
        return zone_name

    def get_display_temp(self) -> float:  # used
        """
        Refresh the cached zone information and return Indoor Temp in °F.

        inputs:
            None
        returns:
            (float): indoor temp in °F.
        """
        self.refresh_zone_info()
        return util.c_to_f(self.device_id.get_current_temperature())

    def get_display_humidity(self) -> float | None:
        """
        Refresh the cached zone information and return IndoorHumidity.

        inputs:
            None
        returns:
            (float, None): indoor humidity in %RH, None if not supported.
        """
        self.refresh_zone_info()
        return self.device_id.get_current_humidity()

    def get_is_humidity_supported(self) -> bool:  # used
        """
        Refresh the cached zone information and return the
          True if humidity sensor data is trustworthy.

        inputs:
            None
        returns:
            (booL): True if is in humidity sensor is available and not faulted.
        """
        return self.get_display_humidity() is not None

    def is_heat_mode(self) -> int:
        """
        Refresh the cached zone information and return the heat mode.

        inputs:
            None
        returns:
            (int) heat mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.HEAT_MODE))

    def is_cool_mode(self) -> int:
        """
        Refresh the cached zone information and return the cool mode.

        inputs:
            None
        returns:
            (int): cool mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.COOL_MODE))

    def is_dry_mode(self) -> int:
        """
        Refresh the cached zone information and return the dry mode.

        inputs:
            None
        returns:
            (int): dry mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.DRY_MODE))

    def is_fan_mode(self) -> int:
        """
        Refresh the cached zone information and return the fan mode.

        inputs:
            None
        returns:
            (int): fan mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.FAN_MODE))

    def is_auto_mode(self) -> int:
        """
        Refresh the cached zone information and return the auto mode.

        inputs:
            None
        returns:
            (int): auto mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.AUTO_MODE))

    def is_eco_mode(self) -> int:
        """
        Refresh the cached zone information and return the eco mode.

        inputs:
            None
        returns:
            (int): eco mode, 1=enabled, 0=disabled.
        """
        return int(0)  # not supported

    def is_off_mode(self) -> int:
        """
        Refresh the cached zone information and return the off mode.

        inputs:
            None
        returns:
            (int): off mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.OFF_MODE))

    def is_heating(self):
        """Return 1 if heating relay is active, else 0."""
        return int(
            self.is_heat_mode()
            and self.is_power_on()
            and self.get_heat_setpoint_raw() > self.get_display_temp()
        )

    def is_cooling(self):
        """Return 1 if cooling relay is active, else 0."""
        return int(
            self.is_cool_mode()
            and self.is_power_on()
            and self.get_cool_setpoint_raw() < self.get_display_temp()
        )

    def is_drying(self):
        """Return 1 if drying relay is active, else 0."""
        return int(
            self.is_dry_mode()
            and self.is_power_on()
            and self.get_cool_setpoint_raw() < self.get_display_temp()
        )

    def is_auto(self):
        """Return 1 if auto relay is active, else 0."""
        return int(
            self.is_auto_mode()
            and self.is_power_on()
            and (
                self.get_cool_setpoint_raw() < self.get_display_temp()
                or self.get_heat_setpoint_raw() > self.get_display_temp()
            )
        )

    def is_eco(self):
        """Return 1 if eco relay is active, else 0."""
        return int(
            self.is_eco_mode()
            and self.is_power_on()
            and (
                self.get_cool_setpoint_raw() < self.get_display_temp()
                or self.get_heat_setpoint_raw() > self.get_display_temp()
            )
        )

    def is_fanning(self) -> int:
        """Return 1 if fan relay is active, else 0."""
        return int(self.is_fan_on() and self.is_power_on())

    def is_power_on(self):
        """Return 1 if power relay is active, else 0."""
        self.refresh_zone_info()
        mode = self.device_id.get_mode()
        if mode is None:
            return 0
        return int(mode != "off")

    def is_fan_on(self):
        """Return 1 if fan relay is active, else 0."""
        self.refresh_zone_info()
        return int(self.device_id.get_fan_speed() != "off")

    def is_defrosting(self) -> int:
        """Return 1 if defrosting is active, else 0."""
        self.refresh_zone_info()
        return int(self.device_id.get_status("defrost") == "True")

    def is_standby(self) -> int:
        """Return 1 if standby is active, else 0."""
        self.refresh_zone_info()
        return int(self.device_id.get_standby())

    def get_heat_setpoint_raw(self) -> float:  # used
        """
        Refresh the cached zone information and return the heat setpoint.

        inputs:
            None
        returns:
            (float): heating set point in °F.
        """
        self.refresh_zone_info()
        return util.c_to_f(self.device_id.get_heat_setpoint())

    def get_heat_setpoint(self) -> str:
        """Return heat setpoint with units as a string."""
        return util.temp_value_with_units(self.get_heat_setpoint_raw())

    def get_schedule_heat_sp(self) -> float:  # used
        """
        Return the schedule heat setpoint.

        inputs:
            None
        returns:
            (float): scheduled heating set point in °F.
        """
        return self.get_temperature_policy(
            "max_heat_setpoint", kumolocal_config.MAX_HEAT_SETPOINT
        )

    def get_schedule_cool_sp(self) -> float:
        """
        Return the schedule cool setpoint.

        inputs:
            None
        returns:
            (float): scheduled cooling set point in °F.
        """
        return self.get_temperature_policy(
            "min_cool_setpoint", kumolocal_config.MIN_COOL_SETPOINT
        )

    def get_cool_setpoint_raw(self) -> float:
        """
        Return the cool setpoint.

        inputs:
            None
        returns:
            (float): cooling set point in °F.
        """
        self.refresh_zone_info()
        return util.c_to_f(self.device_id.get_cool_setpoint())

    def get_cool_setpoint(self) -> str:
        """Return cool setpoint with units as a string."""
        return util.temp_value_with_units(self.get_cool_setpoint_raw())

    def get_is_invacation_hold_mode(self) -> bool:  # used
        """
        Return the
          'IsInVacationHoldMode' setting.

        inputs:
            None
        returns:
            (booL): True if is in vacation hold mode.
        """
        return False  # no schedule, hold not implemented

    def get_vacation_hold(self) -> bool:
        """
        Return the
        VacationHold setting.

        inputs:
            None
        returns:
            (bool): True if vacation hold is set.
        """
        return False  # no schedule, hold not implemented

    def get_system_switch_position(self) -> int | str:  # used
        """
        Return the system switch position, same as mode.

        inputs:
            None
        returns:
            (int or str) current mode for unit, should match value
                  in self.system_switch_position
        """
        self.refresh_zone_info()
        mode = self.device_id.get_mode()
        if mode is None:
            # device data not available, return off mode as safe default
            return self.system_switch_position[tc.ThermostatCommonZone.OFF_MODE]
        return mode

    def set_heat_setpoint(self, temp: int) -> None:
        """
        Set a new heat setpoint.

        This will also attempt to turn the thermostat to 'Heat'
        inputs:
            temp(int): desired temperature in F
        returns:
            None
        """
        self.device_id.set_heat_setpoint(util.f_to_c(temp))

    def set_cool_setpoint(self, temp: int) -> None:
        """
        Set a new cool setpoint.

        This will also attempt to turn the thermostat to 'Cool'
        inputs:
            temp(int): desired temperature in ° F.
        returns:
            None
        """
        self.device_id.set_cool_setpoint(util.f_to_c(temp))

    def refresh_zone_info(self, force_refresh=False):
        """
        Refresh zone info from KumoCloud.

        inputs:
            force_refresh(bool): if True, ignore expiration timer.
        returns:
            None, device_id object is refreshed.
        """
        now_time = time.time()
        # refresh if past expiration date or force_refresh option
        if force_refresh or (
            now_time >= (self.last_fetch_time + self.fetch_interval_sec)
        ):
            self.Thermostat._need_fetch = True  # pylint: disable=protected-access
            try:
                self.Thermostat._fetch_if_needed()  # pylint: disable=protected-access
            except UnboundLocalError:  # patch for issue #205
                util.log_msg(
                    "WARNING: Kumocloud refresh failed due to timeout",
                    mode=util.BOTH_LOG,
                    func_name=1,
                )
            self.last_fetch_time = now_time
            # Update status for this zone only, reusing the existing device
            # object to avoid recreating PyKumo objects (and the associated
            # "Use default timeouts" / "Applied local address" log noise) on
            # every 60-second poll cycle.
            if self.device_id is not None and hasattr(self.device_id, "update_status"):
                self.device_id.update_status()


if __name__ == "__main__":
    # verify environment
    env.get_python_version()
    env.show_package_version(pykumo)

    # get zone override
    api.uip = api.UserInputs(argv_list=None, thermostat_type=kumolocal_config.ALIAS)
    zone_number = api.uip.get_user_inputs(api.uip.zone_name, api.input_flds.zone)

    _, Zone = tc.thermostat_basic_checkout(
        kumolocal_config.ALIAS, zone_number, ThermostatClass, ThermostatZone
    )

    tc.print_select_data_from_all_zones(
        kumolocal_config.ALIAS,
        kumolocal_config.get_available_zones(),
        ThermostatClass,
        ThermostatZone,
        display_wifi=False,
        display_battery=False,
    )

    # measure thermostat response time
    if kumolocal_config.check_response_time:
        MEASUREMENTS = 30
        meas_data = Zone.measure_thermostat_repeatability(
            MEASUREMENTS,
            func=Zone.pyhtcc.get_zones_info,
            measure_response_time=True,
        )
        ppp = pprint.PrettyPrinter(indent=4)
        ppp.pprint(meas_data)
