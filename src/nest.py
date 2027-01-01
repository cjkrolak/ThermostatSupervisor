"""
Nest integration.
using python-google-nest package
pypi ref: https://pypi.org/project/python-google-nest/
github ref: https://github.com/axlan/python-nest/
API ref: https://developers.google.com/nest/device-access/traits
"""

# built-in libraries
# built-in imports
import json
import os
import pprint
import time
import traceback

# third-party imports
# thrid party libaries
import oauthlib.oauth2.rfc6749.errors
import requests

# local imports
from src import environment as env
from src import nest_config
from src import thermostat_api as api
from src import thermostat_common as tc
from src import utilities as util

# python-nest package import
# note this code uses python-google-nest package.
# Installing python-nest package will corrupt the python-google-nest install
NEST_DEBUG = False  # debug uses local nest repo instead of pkg
if NEST_DEBUG and not env.is_azure_environment():
    mod_path = "..\\python-nest\\nest"
    if env.is_interactive_environment():
        mod_path = "..\\" + mod_path
    nest = env.dynamic_module_import("nest", mod_path)
else:
    import nest  # python-google-nest


class ThermostatClass(tc.ThermostatCommon):
    """Nest Thermostat class."""

    _shared_devices_cache = None
    _shared_devices_cache_time = 0.0

    def __init__(self, zone, verbose=True):
        """
        Constructor, connect to thermostat.

        inputs:
            zone(str):  zone of thermostat.
            verbose(bool): debug flag.
        """
        # construct the superclass
        # call both parent class __init__
        tc.ThermostatCommon.__init__(self)

        # set tstat type and debug flag
        self.thermostat_type = nest_config.ALIAS
        self.verbose = verbose

        # gcloud token cache
        self.access_token_cache_file = nest_config.cache_file_location
        self.refresh_token = None
        self.cache_period = nest_config.cache_period_sec

        # Get credentials from site configuration or the environment.
        self.client_id = env.get_config_value("GCLOUD_CLIENT_ID")
        self.client_secret = env.get_config_value("GCLOUD_CLIENT_SECRET")
        self.project_id = env.get_config_value("DAC_PROJECT_ID")
        self.credentials_from_env = (
            self.client_id and self.client_secret and self.project_id
        )

        if nest_config.use_credentials_file or not self.credentials_from_env:
            # get credentials from file
            self.google_app_credential_file = nest_config.credentials_file_location
            print(
                "retreiving Google Nest credientials from "
                f"{self.google_app_credential_file}..."
            )
            with open(self.google_app_credential_file, encoding="utf8") as json_file:
                data = json.load(json_file)
                self.client_id = data["web"]["client_id"]
                self.client_secret = data["web"]["client_secret"]
                # project_id is the project id UUID
                self.project_id = data["web"]["dac_project_id"]

        # check if token cache should be auto-generated from environment variables
        self._create_token_cache_from_env_if_needed()

        # Validate required parameters
        if not self.project_id or not self.client_id or not self.client_secret:
            raise ValueError(
                "Missing required credentials: project_id, client_id, "
                "or client_secret"
            )

        # establish thermostat object
        self.thermostat_obj = nest.Nest(  # type: ignore[attr-defined]
            project_id=self.project_id,
            client_id=self.client_id,
            client_secret=self.client_secret,
            access_token=None,
            access_token_cache_file=self.access_token_cache_file,
            reautherize_callback=self.reautherize_callback,
            cache_period=self.cache_period,
        )
        print(f"DEBUG: nest tstat obj dir: {dir(self.thermostat_obj)}")

        # get device data
        self.devices = []  # initialize
        self.devices = self.get_device_data()

        # configure zone info
        self.zone_number = int(zone)
        self.zone_name = self.get_zone_name()
        self.device_id = None  # initialize
        self.device_id = self.get_target_zone_id(self.zone_number)
        self.serial_number = None  # will be populated when unit is queried.

    def _create_token_cache_from_env_if_needed(self):
        """
        Create the token cache from configured tokens if it does not exist.

        This allows automation of initial authorization by pre-seeding
        the token cache from configured tokens, eliminating the need
        for manual URL authorization prompts.
        """
        # Check if token cache file already exists
        if os.path.exists(self.access_token_cache_file):
            if self.verbose:
                print(
                    f"Token cache file already exists: "
                    f"{self.access_token_cache_file}"
                )
            return

        # Get token data from the site configuration or environment.
        access_token = env.get_config_value("NEST_ACCESS_TOKEN")
        refresh_token = env.get_config_value("NEST_REFRESH_TOKEN")
        expires_in = env.get_config_value("NEST_TOKEN_EXPIRES_IN")

        # Check if all required token environment variables are present
        if not (access_token and refresh_token):
            if self.verbose:
                print(
                    "Token cache file not found and token environment "
                    "variables not available"
                )
                print("Manual authorization will be required on first run")
            return

        # Create token data structure
        token_data = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": int(expires_in) if expires_in else 3600,
            "scope": ["https://www.googleapis.com/auth/sdm.service"],
            "token_type": "Bearer",
        }

        # Calculate and add expires_at timestamp
        # Set to current time + expires_in seconds (allowing immediate refresh
        # if needed)
        token_data["expires_at"] = time.time() + token_data["expires_in"]

        try:
            # Create token cache file
            with open(self.access_token_cache_file, "w", encoding="utf-8") as f:
                json.dump(token_data, f, indent=4)
            print(
                f"Created token cache file from environment variables: "
                f"{self.access_token_cache_file}"
            )
        except Exception as e:
            print(f"ERROR: Failed to create token cache file: {e}")
            # Don't raise exception - fall back to manual authorization

    @classmethod
    def _is_shared_device_cache_valid(cls, cache_period_sec: int) -> bool:
        """
        Check whether the shared device cache is still valid.

        Args:
            cache_period_sec (int): Maximum cache age in seconds.
        Returns:
            bool: True when cache exists and is not expired.
        """
        if cls._shared_devices_cache is None:
            return False
        return (time.time() - cls._shared_devices_cache_time) < cache_period_sec

    @staticmethod
    def _is_rate_limit_error(error: Exception) -> bool:
        """
        Determine whether an exception indicates a Nest rate-limit response.

        Args:
            error (Exception): Exception raised by Nest API access.
        Returns:
            bool: True when the error payload indicates rate limiting.
        """
        payload = error.args[0] if error.args else None
        if isinstance(payload, dict):
            message = str(payload.get("message", "")).lower()
            return (
                payload.get("code") == 429
                or payload.get("status") == "RESOURCE_EXHAUSTED"
                or "rate limit" in message
            )
        error_text = str(error).lower()
        return "resource_exhausted" in error_text or "rate limit" in error_text

    def _store_shared_device_cache(self) -> None:
        """
        Store the latest fetched device list in a class-level cache.

        Args:
            None
        Returns:
            None
        """
        ThermostatClass._shared_devices_cache = self.devices
        ThermostatClass._shared_devices_cache_time = time.time()

    def _get_devices_with_token_refresh(self) -> list:
        """
        Refresh an expired OAuth token and retry get_devices().

        Called when an InvalidGrantError indicates the access token has
        expired.  Refreshes the token, reloads it into memory, then retries
        the API call once.  If the refresh token itself is rejected
        (expired or revoked), falls back to interactive re-authorization.

        inputs:
            None
        returns:
            (list): list of device objects from the retried API call
        """
        print("access token has expired, attempting to refresh the " "access token...")
        try:
            self.refresh_oauth_token()
        except requests.exceptions.RequestException as error:
            # an expired or revoked refresh token cannot be refreshed,
            # only a new authorization can recover from it.
            if not self._is_refresh_token_rejected(error):
                raise
            return self._get_devices_with_reauthorization()
        # After successful refresh, reload token and retry
        self._reload_token_from_cache()
        print("Retrying get_devices() with refreshed token...")
        return self.thermostat_obj.get_devices()

    @staticmethod
    def _is_refresh_token_rejected(
        error: requests.exceptions.RequestException,
    ) -> bool:
        """
        Check if a failed token refresh means the refresh token is unusable.

        Google answers a refresh request with HTTP 400 and error
        'invalid_grant' when the refresh token has expired or been revoked.
        Other failures (network errors, server errors) are not treated as a
        rejected refresh token.

        inputs:
            error(RequestException): exception raised by refresh_oauth_token()
        returns:
            (bool): True if the OAuth server rejected the refresh token
        """
        response = getattr(error, "response", None)
        if response is None or response.status_code != 400:
            return False
        try:
            return response.json().get("error") == "invalid_grant"
        except (ValueError, AttributeError):
            return False

    def _get_devices_with_reauthorization(self) -> list:
        """
        Re-authorize the OAuth token interactively and retry get_devices().

        python-google-nest only starts its re-authorization flow (which calls
        reautherize_callback to prompt for the authorization URL) when it has
        no OAuth client.  A rejected refresh token raises InvalidGrantError
        instead, so the client is cleared here to run the same flow as a
        first-time authorization.  The library saves the new token to the
        token cache file.

        inputs:
            None
        returns:
            (list): list of device objects from the retried API call
        """
        print(
            "refresh token has expired or been revoked, "
            "re-authorization is required..."
        )
        self.thermostat_obj._client = None  # pylint: disable=protected-access
        return self.thermostat_obj.get_devices()

    def _get_devices_rate_limited_retry(self) -> list:
        """
        Retry get_devices() with exponential back-off when rate limited.

        Attempts up to 2 retries before falling back to the shared cache.
        Raises if retries are exhausted and no cache is available.

        inputs:
            None
        returns:
            (list): list of device objects
        raises:
            Exception: re-raised when retries exhausted and cache unavailable
        """
        max_retries = 2
        retry_delay_sec = 1
        for _ in range(max_retries):
            print(
                "Nest ListDevices is rate limited, retrying in "
                f"{retry_delay_sec} second(s)..."
            )
            time.sleep(retry_delay_sec)
            retry_delay_sec *= 2
            try:
                self.devices = self.thermostat_obj.get_devices()
                self._store_shared_device_cache()
                return self.devices
            except Exception as retry_error:
                if not self._is_rate_limit_error(retry_error):
                    print(traceback.format_exc())
                    raise
        if ThermostatClass._shared_devices_cache is not None:
            print("Nest ListDevices remains rate limited; using cached " "device data.")
            self.devices = ThermostatClass._shared_devices_cache
            ThermostatClass._shared_devices_cache_time = time.time()
            return self.devices
        print(traceback.format_exc())
        raise  # re-raise the last exception from the retry loop

    def get_device_data(self, force_refresh: bool = False):
        """
        get device data from network.

        inputs:
            force_refresh(bool): bypass shared cache and force API request.
        returns:
            (list) list of device objects
        """
        cache_period_sec = getattr(self, "cache_period", nest_config.cache_period_sec)
        if not force_refresh and ThermostatClass._is_shared_device_cache_valid(
            cache_period_sec
        ):
            self.devices = ThermostatClass._shared_devices_cache
            return self.devices

        try:
            self.devices = self.thermostat_obj.get_devices()
        except oauthlib.oauth2.rfc6749.errors.InvalidGrantError as e:
            print(f"ERROR: {e}")
            self.devices = self._get_devices_with_token_refresh()
        except Exception as e:
            if self._is_rate_limit_error(e):
                return self._get_devices_rate_limited_retry()
            print(traceback.format_exc())
            raise
        self._store_shared_device_cache()
        # TODO is there a chance that meta data changes?
        return self.devices

    def _reload_token_from_cache(self):
        """
        Reload OAuth token from cache file into the thermostat client.

        This is needed after refresh_oauth_token() updates the cache file
        to ensure the in-memory client uses the refreshed token.

        Args:
            None
        Returns:
            None
        """
        if not os.path.exists(self.access_token_cache_file):
            raise FileNotFoundError(
                f"Token cache file not found: {self.access_token_cache_file}"
            )
        with open(self.access_token_cache_file, "r", encoding="utf-8") as f:
            token_data = json.load(f)
        # Update the OAuth2Session token in-memory
        if self.thermostat_obj._client:  # pylint: disable=protected-access
            # type: ignore[attr-defined]
            self.thermostat_obj._client.token = token_data
            print("Reloaded token from cache into thermostat client")

    def refresh_oauth_token(self):
        """
        Refreshes the OAuth2 access token using the provided client credentials and
        refresh token.
        Args:
            None
        Returns:
            None, refresh token and token file are updated.
        """

        # Read refresh tokenfrom from file
        print("reading refresh token from file...")
        if not os.path.exists(self.access_token_cache_file):
            raise FileNotFoundError(
                f"Token cache file not found: {self.access_token_cache_file}"
            )
        with open(self.access_token_cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            current_refresh_token = data["refresh_token"]
            print(f"current refresh token: {current_refresh_token}")

        params = {
            "grant_type": "refresh_token",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": current_refresh_token,
        }

        authorization_url = "https://www.googleapis.com/oauth2/v4/token"

        r = requests.post(authorization_url, data=params, timeout=10)

        if r.ok:
            response_data = r.json()

            # Update access_token (this should be used for API calls)
            self.refresh_token = response_data["access_token"]

            # update the token file
            print("updating access token file...")
            # Store the new access_token
            data["access_token"] = response_data["access_token"]

            # Only update refresh_token if a new one is provided in the response
            # Google typically doesn't provide a new refresh_token on every refresh
            if "refresh_token" in response_data:
                data["refresh_token"] = response_data["refresh_token"]
                print("received new refresh token, updating cache...")

            # Update expiration time if provided
            if "expires_in" in response_data:
                data["expires_in"] = response_data["expires_in"]

            # Write JSON back to file
            with open(self.access_token_cache_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
        else:
            print(f"ERROR: {r.status_code}")
            print(f"ERROR: {r.text}")
            raise requests.exceptions.RequestException(
                f"Failed to refresh token: {r.status_code}", response=r
            )

    def get_zone_name(self):
        """
        get zone name for specified zone number.

        inputs:
            None
        returns:
            (str) zone name
        """
        self.zone_name = self.get_metadata(
            self.zone_number, trait="Info", parameter="customName"
        )
        return self.zone_name

    def reautherize_callback(self, authorization_url):
        """
        re-authorization callback.

        reautherize_callback should be set to a function with the signature
        Callable[[str], str]] it will be called if the user needs to reautherize
        the OAuth tokens. It will be passed the URL to go to, and need to have
        the resulting URL after authentication returned.

        inputs:
            authorization_url(str): authorization URL.
        returns:
            callable[(str), (str)]: callback function.
        """
        print(f"Please go to URL\n\n'{authorization_url}'\n\nand authorize access")
        return input("Enter the full callback URL: ")

    def get_target_zone_id(self, zone=0):
        """
        Return the target zone ID.

        inputs:
            zone(int): zone number.
        returns:
            (obj): nest Device object
        """
        return self.devices[zone]

    def get_all_metadata(self, zone=nest_config.default_zone, retry=False):
        """Get all thermostat meta data for select zone.

        inputs:
            zone(): specified zone
            retry(bool): if True will retry with extended retry mechanism
        returns:
            (dict): dictionary of meta data.
        """
        return self.get_metadata(zone, retry=retry)

    def get_metadata(self, zone=None, trait=None, parameter=None, retry=False):
        """Get thermostat meta data for zone.

        inputs:
            zone(str or int): specified zone
            trait(str): trait or parent key, if None will assume a non-nested
                        dict.
            parameter(str): target parameter, if None will return all.
            retry(bool): if True will retry with extended retry mechanism
        returns:
            (dict): dictionary of meta data.
        """

        def _get_metadata_internal():
            # if zone input is str assume it is zone name, convert to zone_num.
            if isinstance(zone, str):
                zone_num = util.get_key_from_value(nest_config.metadata, zone)
            elif isinstance(zone, int):
                zone_num = zone
            else:
                raise TypeError(
                    f"type {type(zone)} not supported for zone input"
                    "parmaeter in get_metadata function"
                )

            try:
                meta_data = self.devices[zone_num].traits
            except IndexError as exc:
                raise IndexError(
                    f"zone {zone_num} not found in nest device list, "
                    f"device list={self.devices}"
                ) from exc
            # return all meta data for zone
            if parameter is None:
                return meta_data

            # trait must be specified if parameter is specified.
            if trait is None:
                raise NotImplementedError(
                    "nest get_metadata() requires a trait "
                    f"parameter along when querying "
                    f"parameter='{parameter}'"
                )
            else:
                # return parameter
                return meta_data[trait][parameter]

        if retry:
            # Use standardized extended retry mechanism
            return util.execute_with_extended_retries(
                func=_get_metadata_internal,
                thermostat_type="Nest",
                zone_name=str(zone),
                number_of_retries=5,
                initial_retry_delay_sec=60,
                exception_types=(
                    TypeError,
                    IndexError,
                    KeyError,
                    NotImplementedError,
                    ConnectionError,
                    TimeoutError,
                    requests.exceptions.RequestException,
                    requests.exceptions.HTTPError,
                    requests.exceptions.ConnectionError,
                    requests.exceptions.Timeout,
                    oauthlib.oauth2.rfc6749.errors.OAuth2Error,
                ),
                email_notification=None,  # Nest doesn't import email_notification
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


class ThermostatZone(tc.ThermostatCommonZone):
    """Nest Thermostat Zone class."""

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
        # Use cache period from config to avoid spamming nest server
        self.fetch_interval_sec = nest_config.cache_period_sec
        self.last_fetch_time = time.time() - 2 * self.fetch_interval_sec
        self.last_printed_refresh_time = None  # track last printed cache message time

        # switch config for this thermostat
        self.system_switch_position[tc.ThermostatCommonZone.COOL_MODE] = "COOL"
        self.system_switch_position[tc.ThermostatCommonZone.HEAT_MODE] = "HEAT"
        self.system_switch_position[tc.ThermostatCommonZone.OFF_MODE] = "OFF"
        self.system_switch_position[tc.ThermostatCommonZone.DRY_MODE] = "not supported"
        self.system_switch_position[tc.ThermostatCommonZone.AUTO_MODE] = "HEATCOOL"
        self.system_switch_position[tc.ThermostatCommonZone.ECO_MODE] = "MANUAL_ECO"

        # zone info
        self.verbose = verbose
        self.thermostat_type = nest_config.ALIAS
        self.devices = Thermostat_obj.devices
        self.Thermostat = Thermostat_obj
        self.zone_number = Thermostat_obj.zone_number
        self.zone_name = Thermostat_obj.zone_name
        self.zone_name = self.get_zone_name()

    def get_trait(self, trait_name):
        """
        get thermostat trait.

        inputs:
            trait_name(str): trait name
            ref: https://developers.google.com/nest/device-access/traits
        returns:
            (str) trait value
        """
        # will reuse the cached result unless cache_period has elapsed
        devices = nest.Device.filter_for_trait(  # type: ignore[attr-defined]
            self.devices, trait_name
        )

        # will reuse the cached result unless cache_period has elapsed
        trait_value = devices[self.zone_number].traits[trait_name]
        return trait_value

    def send_cmd(self, cmd_name, par_name, par_value):
        """
        set thermostat trait.

        inputs:
            cmd_name(str): command name (a.k.a. trait)
            par_name(str): parameter name
            par_value(str): parameter value
            ref: https://developers.google.com/nest/device-access/traits
        returns:
            (dict) body of response
        """
        # will reuse the cached result unless cache_period has elapsed
        devices = nest.Device.filter_for_cmd(  # type: ignore[attr-defined]
            self.devices, cmd_name
        )

        # will trigger a request to POST the cmd
        result = devices[self.zone_number].send_cmd(cmd_name, {par_name: par_value})
        return result

    def get_zone_name(self):
        """
        Return the name associated with the zone number from device memory.

        inputs:
            None
        returns:
            (str) zone name
        """
        self.refresh_zone_info()
        zone_name = self.get_trait("Info")["customName"]
        # update metadata dict
        nest_config.metadata[self.zone_number]["zone_name"] = zone_name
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
        display_temp_c = self.get_trait("Temperature")["ambientTemperatureCelsius"]
        display_temp_f = util.c_to_f(display_temp_c)
        return display_temp_f

    def get_display_humidity(self) -> float | None:
        """
        Refresh the cached zone information and return IndoorHumidity.

        inputs:
            None
        returns:
            (float, None): indoor humidity in %RH, None if not supported.
        """
        self.refresh_zone_info()
        return float(self.get_trait("Humidity")["ambientHumidityPercent"])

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

        For nest there is no fan mode, just a fan timer, so this function
        should always return 0.

        inputs:
            None
        returns:
            (int): dry mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.DRY_MODE))

    def is_fan_mode(self) -> int:
        """
        Refresh the cached zone information and return the fan mode.

        For nest there is no fan mode, just a fan timer, so this function
        should always return 0.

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
            (int): auto mode, 1=enabled, 0=disabled.
        """
        self.refresh_zone_info()
        return int(
            self.get_trait("ThermostatEco")["mode"]
            == self.system_switch_position[tc.ThermostatCommonZone.ECO_MODE]
        )

    def is_off_mode(self) -> int:
        """
        Refresh the cached zone information and return the off mode.

        inputs:
            None
        returns:
            (int): off mode, 1=enabled, 0=disabled.
        """
        return int(self._is_mode(tc.ThermostatCommonZone.OFF_MODE))

    def is_heating(self) -> int:
        """Return 1 if heating relay is active, else 0."""
        self.refresh_zone_info()
        return int(self.get_trait("ThermostatHvac")["status"] == "HEATING")

    def is_cooling(self) -> int:
        """Return 1 if cooling relay is active, else 0."""
        self.refresh_zone_info()
        return int(self.get_trait("ThermostatHvac")["status"] == "COOLING")

    def is_drying(self) -> int:
        """Return 1 if drying relay is active, else 0."""
        return 0  # not applicable for nest

    def is_auto(self) -> int:
        """Return 1 if auto relay is active, else 0."""
        self.refresh_zone_info()
        return int(
            self.get_trait("ThermostatHvac")["status"] in ("HEATING", "COOLING")
            and self.is_auto_mode()
        )

    def is_eco(self) -> int:
        """Return 1 if eco relay is active, else 0."""
        self.refresh_zone_info()
        return int(
            self.get_trait("ThermostatMode")["mode"] in ("HEAT", "COOL", "HEATCOOL")
            and self.is_eco_mode()
        )

    def is_fanning(self) -> int:
        """Return 1 if fan relay is active, else 0."""
        self.refresh_zone_info()
        return int(self._get_fan_timer_mode() == "ON")

    def is_power_on(self) -> int:
        """Return 1 if power relay is active, else 0."""
        self.refresh_zone_info()
        return int(self.get_trait("Connectivity")["status"] == "ONLINE")

    def is_fan_on(self) -> int:
        """Return 1 if fan relay is active, else 0."""
        return self.is_fanning()

    def _get_fan_timer_mode(self) -> str | None:
        """
        Return the Fan trait timer mode.

        Nest responses may omit the Fan.timerMode key (or the Fan trait),
        which should be treated as fan-off.

        inputs:
            None
        returns:
            (str, None): timerMode string (e.g. "ON") if present, else None.
        """
        try:
            fan_trait = self.get_trait("Fan")
        except KeyError:
            return None
        if not isinstance(fan_trait, dict):
            return None
        timer_mode = fan_trait.get("timerMode")
        return str(timer_mode) if timer_mode is not None else None

    def get_wifi_strength(self) -> float:  # noqa R0201
        """Return the wifi signal strength in dBm."""
        return float(util.BOGUS_INT)

    def get_wifi_status(self) -> bool:  # noqa R0201
        """Return the wifi connection status."""
        self.refresh_zone_info()
        return bool(self.get_trait("Connectivity")["status"] == "ONLINE")

    def get_battery_voltage(self) -> float:  # noqa R0201
        """Return the battery voltage in volts.

        This tstat is on HVAC line power so any valid response
        from tstat returns line power value.
        """
        return 24.0 if self.get_wifi_status() else 0.0

    def get_battery_status(self) -> bool:  # noqa R0201
        """Return the battery status.

        For this tstat any positive number returns True.
        """
        return self.get_battery_voltage() > 0.0

    def get_heat_setpoint_raw(self) -> float:  # used
        """
        Refresh the cached zone information and return the heat setpoint.

        Nest heat setpoint is only populated in heat or auto modes.

        inputs:
            None
        returns:
            (float): heating set point in °F.
        """
        self.refresh_zone_info()
        if self.is_heat_mode() or self.is_auto_mode():
            return util.c_to_f(
                self.get_trait("ThermostatTemperatureSetpoint")["heatCelsius"]
            )
        else:
            # set point value is only valid for current mode
            return float(util.BOGUS_INT)  # TODO, what should this value be?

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
            "max_heat_setpoint", nest_config.MAX_HEAT_SETPOINT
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
            "min_cool_setpoint", nest_config.MIN_COOL_SETPOINT
        )

    def get_cool_setpoint_raw(self) -> float:
        """
        Return the cool setpoint.

        Nest cool setpoint is only populated in cool or auto modes.

        inputs:
            None
        returns:
            (float): cooling set point in °F.
        """
        self.refresh_zone_info()
        if self.is_cool_mode() or self.is_auto_mode():
            return util.c_to_f(
                self.get_trait("ThermostatTemperatureSetpoint")["coolCelsius"]
            )
        else:
            # set point value is only valid for current mode
            return float(util.BOGUS_INT)  # TODO, what should this value be?

    def get_cool_setpoint(self) -> str:
        """Return cool setpoint with units as a string."""
        return util.temp_value_with_units(self.get_cool_setpoint_raw())

    def get_safety_temperature(self) -> int:
        """
        Get the safety temperature setting.

        Since Google Nest API does not expose safety temperature settings,
        this method returns configured safety temperature values from
        nest_config.py. Users should adjust these values in the config
        based on their comfort and safety requirements.

        inputs:
            None
        returns:
            (int): safety temperature in °F. Returns heat safety temperature
                   when in heat/auto mode, cool safety temperature otherwise.
        """
        # Return appropriate safety temperature based on current mode
        if self.is_heat_mode() or self.is_auto_mode():
            return int(
                self.get_temperature_policy(
                    "safety_heat_temperature", nest_config.SAFETY_HEAT_TEMPERATURE
                )
            )
        else:
            # Default to cool safety temperature for cool/off/dry modes
            return int(
                self.get_temperature_policy(
                    "safety_cool_temperature", nest_config.SAFETY_COOL_TEMPERATURE
                )
            )

    def get_is_invacation_hold_mode(self) -> bool:  # used
        """
        Return the
          'IsInVacationHoldMode' setting.

        inputs:
            None
        returns:
            (booL): True if is in vacation hold mode.
        """
        return False  # no hold mode

    def get_vacation_hold(self) -> bool:
        """
        Return the
        VacationHold setting.

        inputs:
            None
        returns:
            (bool): True if vacation hold is set.
        """
        return False  # no hold mode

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
        return self.get_trait("ThermostatMode")["mode"]

    def set_heat_setpoint(self, temp: int) -> None:
        """
        Set a new heat setpoint.

        This will also attempt to turn the thermostat to 'Heat'
        inputs:
            temp(int): desired temperature in F
        returns:
            None
        """
        self.send_cmd(
            "ThermostatTemperatureSetpoint.SetHeat", "heatCelsius", util.f_to_c(temp)
        )

    def set_cool_setpoint(self, temp: int) -> None:
        """
        Set a new cool setpoint.

        This will also attempt to turn the thermostat to 'Cool'
        inputs:
            temp(int): desired temperature in °F.
        returns:
            None
        """
        self.send_cmd(
            "ThermostatTemperatureSetpoint.SetCool", "coolCelsius", util.f_to_c(temp)
        )

    def refresh_zone_info(self, force_refresh=False):
        """
        Refresh zone info from Nest server with spam mitigation.

        This method implements robust caching to prevent triggering Nest's
        rate limiting (5 queries/min or 100 queries/hour). It respects the
        fetch_interval_sec timer unless force_refresh is True.

        inputs:
            force_refresh(bool): if True, ignore expiration timer and refresh
        returns:
            None, device object is refreshed.
        """
        now_time = time.time()
        if self._should_refresh_zone_info(now_time, force_refresh):
            self._refresh_zone_data(now_time)
            return
        self._log_cached_zone_data(now_time)

    def _should_refresh_zone_info(self, now_time: float, force_refresh: bool) -> bool:
        """Return whether zone data should be refreshed."""
        return force_refresh or (
            now_time >= (self.last_fetch_time + self.fetch_interval_sec)
        )

    def _refresh_zone_data(self, now_time: float) -> None:
        """Refresh zone data from the Nest API and update cache timing."""
        if self.verbose:
            util.log_msg(
                f"Refreshing zone data for {self.zone_name} "
                f"(last refresh: {now_time - self.last_fetch_time:.1f}s ago)",
                mode=util.STDOUT_LOG,
                func_name=1,
            )

        # Get fresh data from Nest server
        try:
            self.Thermostat.get_device_data()
            self.last_fetch_time = now_time
            if self.verbose:
                util.log_msg(
                    f"Zone data refreshed successfully for {self.zone_name}",
                    mode=util.STDOUT_LOG,
                    func_name=1,
                )
        except Exception as e:
            if self.verbose:
                util.log_msg(
                    f"Failed to refresh zone data for {self.zone_name}: {e}",
                    mode=util.STDOUT_LOG,
                    func_name=1,
                )
            # Don't update last_fetch_time on failure to retry sooner
            raise

    def _log_cached_zone_data(self, now_time: float) -> None:
        """Log cache usage while suppressing repetitive messages."""
        if not self.verbose:
            return
        time_until_refresh = self.last_fetch_time + self.fetch_interval_sec - now_time
        # Only log if refresh time has changed significantly from last print
        rounded_refresh_time = round(time_until_refresh)
        if self.last_printed_refresh_time is not None and (
            abs(rounded_refresh_time - self.last_printed_refresh_time) < 1
        ):
            return
        util.log_msg(
            f"Using cached data for {self.zone_name} "
            f"(refresh in {time_until_refresh:.1f}s)",
            mode=util.STDOUT_LOG,
            func_name=1,
        )
        self.last_printed_refresh_time = rounded_refresh_time


if __name__ == "__main__":
    # verify environment
    env.get_python_version()
    env.show_package_version(nest)

    # get zone override
    api.uip = api.UserInputs(argv_list=None, thermostat_type=nest_config.ALIAS)
    zone_number = api.uip.get_user_inputs(api.uip.zone_name, api.input_flds.zone)

    _, Zone = tc.thermostat_basic_checkout(
        nest_config.ALIAS, zone_number, ThermostatClass, ThermostatZone
    )

    tc.print_select_data_from_all_zones(
        nest_config.ALIAS,
        nest_config.get_available_zones(),
        ThermostatClass,
        ThermostatZone,
        display_wifi=True,
        display_battery=True,
    )

    # measure thermostat response time
    if nest_config.check_response_time:
        MEASUREMENTS = 30
        meas_data = Zone.measure_thermostat_repeatability(
            MEASUREMENTS,
            poll_interval_sec=nest_config.cache_period_sec + 0.5,
            func=Zone.get_zone_name,
            measure_response_time=True,
        )
        ppp = pprint.PrettyPrinter(indent=4)
        ppp.pprint(meas_data)
