"""
Common Thermostat Class
"""

# built-ins
# built-in imports
import datetime
import operator
import pprint
import statistics
import time
import traceback
from typing import Any, List, Optional, Sequence, Tuple, Type, Union

# third-party imports

# local imports
from src import email_notification as eml
from src import thermostat_api as api
from src import utilities as util
from src import weather

DEGREE_SIGN = "\N{DEGREE SIGN}"

# camera "signals" data keys and scales, see ThermostatCommonZone.get_signals().
SIGNAL_LFR = "lfr"  # sync module (low frequency radio) signal strength
SIGNAL_WIFI = "wifi"  # wifi signal strength
SIGNAL_TEMP = "temp"  # raw ambient temperature in °F
SIGNAL_BATTERY = "battery"  # battery health level
SIGNAL_KEYS = (SIGNAL_LFR, SIGNAL_WIFI, SIGNAL_TEMP, SIGNAL_BATTERY)
SIGNAL_STRENGTH_MAX = 5  # lfr and wifi range from 1 to 5, 5 is strongest
SIGNAL_BATTERY_MAX = 3  # battery health ranges from 0 to 3, 3 is full
SIGNAL_BATTERY_DISPLAY = {
    3: "ok",
    2: "replace",
    1: "low",
    0: "dead",
}

connection_ok = True  # global flag for connection OK.
server_spamming_detected = False  # global flag for pyhtcc server spamming


def reset_server_spamming_flag():
    """Reset the server spamming detection flag."""
    global server_spamming_detected
    server_spamming_detected = False


class ThermostatCommon:
    """Class methods common to all thermostat objects."""

    def __init__(self, *_, **__):
        self.verbose = False
        self.thermostat_type = "unknown"  # placeholder
        self.zone_number = util.BOGUS_INT  # placeholder
        self.device_id = util.BOGUS_INT  # placeholder
        self.ip_address = None  # placeholder
        global connection_ok  # noqa W603
        connection_ok = True

    def get_all_metadata(self, zone, retry=True):
        """
        Get all the current thermostat metadata.

        inputs:
            zone(int): target zone
            retry(bool): if True will retry once.
        returns:
            (dict) results dict.
        """
        raise NotImplementedError(
            "get_all_metadata is not implemented for this thermostat type"
        )

    def get_metadata(self, zone=None, trait=None, parameter=None):
        """Get thermostat meta data for zone.

        inputs:
            zone(str or int): specified zone
            trait(str): trait or parent key, if None will assume a non-nested
                        dict.
            parameter(str): target parameter, if None will return all.
        returns:
            (dict): dictionary of meta data.
        """
        raise NotImplementedError(
            "get_metadata is not implemented for this thermostat type"
        )

    def print_all_thermostat_metadata(self, zone):  # noqa R0201
        """
        Print initial meta data queried from thermostat for specified zone.

        inputs:
            zone(int): zone number
        returns:
            None
        """
        util.log_msg(
            f"WARNING: print_all_thermostat_metatdata({zone}) not yet "
            f"implemented for this thermostat type\n",
            mode=util.BOTH_LOG,
            func_name=1,
        )

    def exec_print_all_thermostat_metadata(self, func, args):
        """
        Print all metadata to screen.

        inputs:
            func(obj): function get metadata.
            args(list): argument list
        returns:
            (dict): return data
        """
        # dump metadata in a readable format
        return_data = func(*args)
        pprint_obj = pprint.PrettyPrinter(indent=4)
        print("\n")
        util.log_msg("raw thermostat meta data:", mode=util.BOTH_LOG, func_name=1)
        pprint_obj.pprint(return_data)
        return return_data


class ThermostatCommonZone:
    """Class methods common to all thermostat zones."""

    # supported thermostat modes and label text
    OFF_MODE = "OFF_MODE"
    HEAT_MODE = "HEAT_MODE"
    COOL_MODE = "COOL_MODE"
    AUTO_MODE = "AUTO_MODE"
    DRY_MODE = "DRY_MODE"
    FAN_MODE = "FAN_MODE"
    ECO_MODE = "MANUAL_ECO"
    UNKNOWN_MODE = "UNKNOWN_MODE"  # bypass set mode or unable to detect

    # modes where heat is applied
    heat_modes = [HEAT_MODE, AUTO_MODE, ECO_MODE]

    # modes where cooling is applied
    cool_modes = [COOL_MODE, DRY_MODE, AUTO_MODE, ECO_MODE]

    # modes in which setpoints apply
    controlled_modes = [HEAT_MODE, AUTO_MODE, COOL_MODE]

    system_switch_position = {
        # placeholder, will be tstat-specific
        UNKNOWN_MODE: util.BOGUS_INT,
        HEAT_MODE: util.BOGUS_INT - 1,
        COOL_MODE: util.BOGUS_INT - 2,
        AUTO_MODE: util.BOGUS_INT - 3,
        DRY_MODE: util.BOGUS_INT - 4,
        FAN_MODE: util.BOGUS_INT - 5,
        OFF_MODE: util.BOGUS_INT - 6,
        ECO_MODE: util.BOGUS_INT - 7,
    }
    max_scheduled_heat_allowed = 74  # warn if scheduled heat value exceeds.
    min_scheduled_cool_allowed = 68  # warn if scheduled cool value exceeds.
    tolerance_degrees_default = 2  # allowed override vs. the scheduled value.

    def __init__(self, *_, **__):
        self.verbose = False
        self.thermostat_type = "unknown"  # placeholder
        self.zone_number = util.BOGUS_INT  # placeholder
        self.zone_name = None  # placeholder
        self.device_id = util.BOGUS_INT  # placeholder
        self.poll_time_sec = util.BOGUS_INT  # placeholder
        self.session_start_time_sec = util.BOGUS_INT  # placeholder
        self.connection_time_sec = util.BOGUS_INT  # placeholder
        self.target_mode = "OFF_MODE"  # placeholder
        self.flag_all_deviations = False  #
        self.revert_deviations = True  # Revert deviation
        self.revert_all_deviations = False  # Revert only energy-wasting events
        self.temperature_is_deviated = False  # temp deviated from schedule
        self.display_temp = None  # current temperature in °F
        self.display_humidity = None  # current humidity in %RH
        self.humidity_is_available = False  # humidity supported flag
        self.hold_mode = False  # True = not following schedule
        self.hold_temporary = False
        self.zone_info = {}  # dict containing zone data

        # server data cache expiration parameters
        self.fetch_interval_sec = 10  # age of server data before refresh
        self.last_fetch_time = time.time() - 2 * self.fetch_interval_sec

        # abstraction vars and funcs, defined in query_thermostat_zone
        self.current_mode = None  # str representing mode
        self.current_setpoint = float(util.BOGUS_INT)  # current setpoint
        self.schedule_setpoint = float(util.BOGUS_INT)  # current scheduled setpoint
        self.tolerance_sign = 1  # +1 for heat, -1 for cool
        self.operator = operator.ne  # operator for deviation check
        self.tolerance_degrees = self.tolerance_degrees_default
        self.global_limit = util.BOGUS_INT  # global temp limit
        self.global_operator = operator.ne  # oper for global temp deviation
        self.revert_setpoint_func = self.function_not_supported
        self.get_setpoint_func = self.function_not_supported

    def query_thermostat_zone(self):
        """Return the current mode and set mode-specific parameters."""
        self._set_current_temperature_and_humidity()
        self._configure_mode_specific_parameters()
        self.temperature_is_deviated = self.is_temp_deviated_from_schedule()

    def get_temperature_policy(self, key: str, default: float) -> float:
        """Resolve a zone override, integration setting, or default."""
        config = next(
            (item for item in api.config_modules if item.ALIAS == self.thermostat_type),
            None,
        )
        if config is None:
            return float(default)
        thermostat = getattr(self, "Thermostat", None)
        number = getattr(thermostat, "zone_number", self.zone_number)
        if self.thermostat_type == "emulator":
            number = getattr(thermostat, "zone_name", number)
        metadata = getattr(config, "metadata", {})
        zone = metadata.get(number, {})
        if self.thermostat_type == "kumocloud" and thermostat is not None:
            name = getattr(thermostat, "zone_name", None)
            zone = next(
                (
                    entry
                    for entry in metadata.values()
                    if entry.get("zone_name") == name
                ),
                {},
            )
        policy = getattr(config, "temperature_policy", {})
        return float(zone.get(key, policy.get(key, default)))

    def _set_current_temperature_and_humidity(self):
        """Set current temperature and humidity values."""
        try:
            self.display_temp = self.validate_numeric(
                self.get_display_temp(), "get_display_temp"
            )
        except TypeError:
            util.log_msg(traceback.format_exc(), mode=util.BOTH_LOG, func_name=1)
            self.display_temp = None

        self.display_humidity = self.get_display_humidity()
        self.humidity_is_available = self.get_is_humidity_supported()

    def _configure_mode_specific_parameters(self):
        """Configure mode-specific parameters using strategy pattern."""
        mode_handlers = {
            self.is_heat_mode: self._configure_heat_mode,
            self.is_cool_mode: self._configure_cool_mode,
            self.is_dry_mode: self._configure_dry_mode,
            self.is_auto_mode: self._configure_auto_mode,
            self.is_eco_mode: self._configure_eco_mode,
            self.is_fan_mode: self._configure_fan_mode,
            self.is_off_mode: self._configure_off_mode,
        }

        # Store mode check results to avoid calling twice
        mode_check_results = {}
        for mode_checker, mode_configurator in mode_handlers.items():
            result = mode_checker()
            mode_check_results[mode_checker.__name__] = result
            if result:
                # Found matching mode, configure it
                mode_configurator()
                return

        # If no mode matches, provide detailed diagnostics
        try:
            current_position = self.get_system_switch_position()
        except (AttributeError, RuntimeError, TypeError) as exc:
            current_position = f"Error getting position: {exc}"

        error_msg = (
            f"Unknown thermostat mode detected.\n"
            f"Current system switch position: {current_position}\n"
            f"System switch position mapping: "
            f"{self.system_switch_position}\n"
            f"Mode check results: {mode_check_results}\n"
            f"Zone info keys: "
            f"{list(self.zone_info.keys()) if self.zone_info else 'None'}"
        )
        util.log_msg(error_msg, mode=util.BOTH_LOG, func_name=1)
        raise ValueError("unknown thermostat mode")

    def _configure_heat_mode(self):
        """Configure parameters for heat mode."""
        self.current_mode = self.HEAT_MODE
        self.current_setpoint = float(self.get_heat_setpoint_raw())
        self.schedule_setpoint = int(self.get_schedule_heat_sp())
        self.tolerance_sign = 1
        self._set_deviation_behavior(operator.gt, operator.ne)
        self.global_limit = self.get_temperature_policy(
            "max_scheduled_heat_allowed", self.max_scheduled_heat_allowed
        )
        self.global_operator = operator.gt
        self.revert_setpoint_func = self.set_heat_setpoint
        self.get_setpoint_func = self.get_heat_setpoint_raw

    def _configure_cool_mode(self):
        """Configure parameters for cool mode."""
        self.current_mode = self.COOL_MODE
        self.current_setpoint = float(self.get_cool_setpoint_raw())
        self.schedule_setpoint = float(self.get_schedule_cool_sp())
        self.tolerance_sign = -1
        self._set_deviation_behavior(operator.lt, operator.ne)
        self.global_limit = self.get_temperature_policy(
            "min_scheduled_cool_allowed", self.min_scheduled_cool_allowed
        )
        self.global_operator = operator.lt
        self.revert_setpoint_func = self.set_cool_setpoint
        self.get_setpoint_func = self.get_cool_setpoint_raw

    def _configure_dry_mode(self):
        """Configure parameters for dry mode."""
        self.current_mode = self.DRY_MODE
        self.current_setpoint = float(self.get_cool_setpoint_raw())
        self.schedule_setpoint = float(self.get_schedule_cool_sp())
        self.tolerance_sign = -1
        self._set_deviation_behavior(operator.lt, operator.ne)
        self.global_limit = self.get_temperature_policy(
            "min_scheduled_cool_allowed", self.min_scheduled_cool_allowed
        )
        self.global_operator = operator.lt
        self.revert_setpoint_func = self.function_not_supported
        self.get_setpoint_func = self.function_not_supported

    def _configure_auto_mode(self):
        """Configure parameters for auto mode."""
        self._configure_unsupported_mode(self.AUTO_MODE)

    def _configure_eco_mode(self):
        """Configure parameters for eco mode."""
        self._configure_unsupported_mode(self.ECO_MODE)

    def _configure_fan_mode(self):
        """Configure parameters for fan mode."""
        self._configure_unsupported_mode(self.FAN_MODE)

    def _configure_off_mode(self):
        """Configure parameters for off mode."""
        self._configure_unsupported_mode(self.OFF_MODE)

    def _configure_unsupported_mode(self, mode):
        """Configure parameters for modes that don't support setpoint control."""
        self.current_mode = mode
        self.current_setpoint = util.BOGUS_INT
        self.schedule_setpoint = util.BOGUS_INT
        self.tolerance_sign = 1
        self.operator = operator.ne
        self.global_limit = util.BOGUS_INT
        self.global_operator = operator.ne
        self.revert_setpoint_func = self.function_not_supported
        self.get_setpoint_func = self.function_not_supported

    def _set_deviation_behavior(self, normal_operator, deviation_operator):
        """Set operator and tolerance based on deviation flag."""
        if self.flag_all_deviations:
            self.operator = deviation_operator
            self.tolerance_degrees = 0  # disable tolerance
        else:
            self.operator = normal_operator

    def is_temp_deviated_from_schedule(self):
        """
        Return True if temperature is deviated from current schedule.

        inputs:
            None:
        returns:
            (bool): True if temp is deviated from schedule.
        """
        return self.operator(
            self.current_setpoint,
            self.schedule_setpoint + self.tolerance_sign * self.tolerance_degrees,
        )

    def get_current_mode(
        self, session_count, poll_count, print_status=True, flag_all_deviations=False
    ):
        """
        Determine whether thermostat is following schedule or if it has been
        deviated from schedule.

        inputs:
            session_count(int): session number (connection #) for reporting
            poll_count(int): poll number for reporting
            print_status(bool):  True to print status line
            flag_all_deviations(bool):  True: flag all deviations
                                        False(default): only flag energy
                                                        consuming deviations,
                                                        e.g. heat setpoint
                                                        above schedule,
                                                        cool setpoint
                                                        below schedule
        returns:
            dictionary of heat/cool mode status, deviation status,
            and hold status
        """

        return_buffer = {
            "heat_mode": util.BOGUS_BOOL,  # in heating mode
            "cool_mode": util.BOGUS_BOOL,  # in cooling mode
            "heat_deviation": util.BOGUS_BOOL,  # True: heat is deviated above
            "cool_deviation": util.BOGUS_BOOL,  # True: cool is deviated below
            "hold_mode": util.BOGUS_BOOL,  # True if hold is enabled
            "status_msg": "",  # status message
        }

        self.flag_all_deviations = flag_all_deviations
        self.query_thermostat_zone()

        # warning email if set point is outside global limit
        self.warn_if_outside_global_limit(
            self.current_setpoint,
            self.global_limit,
            self.global_operator,
            self.current_mode,
        )

        if self.is_temp_deviated_from_schedule() and self.is_controlled_mode():
            mode_str = self.current_mode.upper() if self.current_mode else "UNKNOWN"
            status_msg = (
                f"[{mode_str} deviation] act temp="
                f"{util.temp_value_with_units(self.display_temp)}"
            )
        else:
            status_msg = (
                f"[following schedule] act temp="
                f"{util.temp_value_with_units(self.display_temp)}"
            )

        # add humidity if available
        if self.humidity_is_available:
            status_msg += (
                f", act humidity="
                f"{util.humidity_value_with_units(self.display_humidity)}"
            )

        # add hold information
        if self.is_temp_deviated_from_schedule() and self.is_controlled_mode():
            self.hold_mode = True  # True = not following schedule
            self.hold_temporary = self.get_temporary_hold_until_time() > 0
            status_msg += f" ({['persistent', 'temporary'][self.hold_temporary]})"
        else:
            self.hold_mode = False
            self.hold_temporary = False

        # add setpoints if in heat or cool mode
        if self.is_heat_mode() or self.is_cool_mode():
            status_msg += (
                f", set point="
                f"{util.temp_value_with_units(self.schedule_setpoint)}, "
                f"tolerance="
                f"{util.temp_value_with_units(self.tolerance_degrees, precision=0)}, "
                f"override="
                f"{util.temp_value_with_units(self.current_setpoint)}"
            )

        date_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        mode_str = self.current_mode.upper() if self.current_mode else "UNKNOWN"
        full_status_msg = (
            f"{date_str}: "
            f"(tstat:{self.thermostat_type}, zone:{self.zone_name}, "
            f"session:{session_count}, poll:{poll_count}) "
            f"{mode_str} {status_msg}"
        )
        if print_status:
            util.log_msg(full_status_msg, mode=util.BOTH_LOG)

        self.store_current_mode()

        # return status
        return_buffer["heat_mode"] = self.is_heat_mode()
        return_buffer["cool_mode"] = self.is_cool_mode()
        return_buffer["heat_deviation"] = self.is_heat_deviation()
        return_buffer["cool_deviation"] = self.is_cool_deviation()
        return_buffer["hold_mode"] = self.hold_mode
        return_buffer["status_msg"] = full_status_msg
        return return_buffer

    def set_mode(self, target_mode):
        """
        Set the thermostat mode and apply the scheduled setpoint.

        This method sets the thermostat to the specified mode and applies
        the appropriate scheduled setpoint for that mode.

        inputs:
            target_mode(str): target mode, one of the supported mode constants
                             (HEAT_MODE, COOL_MODE, AUTO_MODE, etc.)
        returns:
            True if successful, False otherwise
        """
        if self.verbose:
            util.log_msg(
                f"Setting thermostat mode to {target_mode}",
                mode=util.BOTH_LOG,
                func_name=1,
            )

        if not self._is_valid_mode(target_mode):
            return False

        try:
            self._apply_mode_setpoint(target_mode)
            if self.verbose:
                util.log_msg(
                    f"Mode set operation completed for {target_mode}",
                    mode=util.BOTH_LOG,
                    func_name=1,
                )
            return True

        except Exception as e:
            util.log_msg(
                f"ERROR setting mode to {target_mode}: {e}",
                mode=util.BOTH_LOG,
                func_name=1,
            )
            return False

    def _is_valid_mode(self, target_mode):
        """Validate if the target mode is supported."""
        valid_modes = [
            self.HEAT_MODE,
            self.COOL_MODE,
            self.AUTO_MODE,
            self.DRY_MODE,
            self.FAN_MODE,
            self.OFF_MODE,
            self.ECO_MODE,
            self.UNKNOWN_MODE,
        ]

        if target_mode not in valid_modes:
            util.log_msg(
                f"ERROR: Invalid target mode '{target_mode}'. "
                f"Valid modes: {valid_modes}",
                mode=util.BOTH_LOG,
                func_name=1,
            )
            return False
        return True

    def _apply_mode_setpoint(self, target_mode):
        """Apply scheduled setpoint based on target mode."""
        mode_handlers = {
            self.HEAT_MODE: self._apply_heat_setpoint,
            self.COOL_MODE: self._apply_cool_setpoint,
            self.UNKNOWN_MODE: self._apply_unknown_mode,
        }

        if target_mode in mode_handlers:
            mode_handlers[target_mode]()
        elif target_mode in [
            self.AUTO_MODE,
            self.DRY_MODE,
            self.FAN_MODE,
            self.OFF_MODE,
            self.ECO_MODE,
        ]:
            self._apply_no_setpoint_mode(target_mode)

    def _apply_heat_setpoint(self):
        """Apply scheduled heat setpoint."""
        scheduled_setpoint = self.get_schedule_heat_sp()
        if scheduled_setpoint != util.BOGUS_INT:
            self.set_heat_setpoint(int(scheduled_setpoint))
            if self.verbose:
                util.log_msg(
                    f"Applied scheduled heat setpoint: "
                    f"{util.temp_value_with_units(scheduled_setpoint)}",
                    mode=util.BOTH_LOG,
                    func_name=1,
                )

    def _apply_cool_setpoint(self):
        """Apply scheduled cool setpoint."""
        scheduled_setpoint = self.get_schedule_cool_sp()
        if scheduled_setpoint != util.BOGUS_INT:
            self.set_cool_setpoint(int(scheduled_setpoint))
            if self.verbose:
                util.log_msg(
                    f"Applied scheduled cool setpoint: "
                    f"{util.temp_value_with_units(scheduled_setpoint)}",
                    mode=util.BOTH_LOG,
                    func_name=1,
                )

    def _apply_no_setpoint_mode(self, target_mode):
        """Handle modes that don't require setpoint changes."""
        if self.verbose:
            util.log_msg(
                f"Mode {target_mode} set without setpoint changes",
                mode=util.BOTH_LOG,
                func_name=1,
            )

    def _apply_unknown_mode(self):
        """Handle unknown mode (bypass mode)."""
        if self.verbose:
            util.log_msg(
                f"Mode {self.UNKNOWN_MODE} - no action taken (bypass mode)",
                mode=util.BOTH_LOG,
                func_name=1,
            )

    def store_current_mode(self):
        """Save the current mode to cache."""
        if self.is_heat_mode():
            self.current_mode = self.HEAT_MODE
        elif self.is_cool_mode():
            self.current_mode = self.COOL_MODE
        elif self.is_dry_mode():
            self.current_mode = self.DRY_MODE
        elif self.is_auto_mode():
            self.current_mode = self.AUTO_MODE
        elif self.is_eco_mode():
            self.current_mode = self.ECO_MODE
        elif self.is_fan_mode():
            self.current_mode = self.FAN_MODE
        elif self.is_off_mode():
            self.current_mode = self.OFF_MODE
        else:
            raise ValueError("unknown thermostat mode")

    def validate_numeric(self, input_val, parameter_name):
        """
        Validate value returned is numeric, otherwise raise exception.

        inputs:
            input_val: input value of unknown type.
            parameter_name(str): parameter name.
        returns:
            (int, float): pass thru value if numeric, else raise exception.
        """
        if not isinstance(input_val, (int, float)):
            raise TypeError(
                f"value returned for parameter '{parameter_name}' is "
                f"type {type(input_val)}, expected int or float"
            )
        return input_val

    def warn_if_outside_global_limit(self, setpoint, limit_value, oper, label) -> bool:
        """
        Send warning email if setpoint is outside of global limits.

        inputs:
            setpoint(int): setpoint value.
            limit_value(int): the limit value
            oper(operator):  the operator, either operator.gt or operator.lt
            label(str): label for warning message denoting the mode
        returns:
            (bool): result of check
        """
        if oper == operator.gt:  # pylint: disable=W0143
            level = "above max"
        else:
            level = "below min"
        if oper(setpoint, limit_value):
            msg = (
                f"{self.thermostat_type} zone {self.zone_name}: "
                f"scheduled {label.upper()} set point "
                f"({util.temp_value_with_units(setpoint)}) is {level} "
                f"limit ({util.temp_value_with_units(limit_value)})"
            )
            util.log_msg(f"WARNING: {msg}", mode=util.BOTH_LOG)
            eml.send_email_alert(subject=msg, body=f"{util.get_function_name()}: {msg}")
            return True
        else:
            return False

    def _is_mode(self, expected_mode: str) -> bool:
        """
        Check if current system switch position matches the expected mode.

        This helper method supports single values, lists of values,
        and mixed int/string datatypes in system_switch_position.

        inputs:
            expected_mode(str): Mode constant (e.g., self.HEAT_MODE)
        returns:
            (bool): True if current position matches expected mode
        """
        try:
            current_position = self.get_system_switch_position()
            detected_mode = util.get_key_from_value(
                self.system_switch_position, current_position
            )
            return detected_mode == expected_mode
        except KeyError:
            # Position not found in system_switch_position dict
            return False

    def is_heat_mode(self) -> int:
        """Return 1 if in heat mode."""
        return int(self._is_mode(self.HEAT_MODE))

    def is_cool_mode(self) -> int:
        """Return 1 if in cool mode."""
        return int(self._is_mode(self.COOL_MODE))

    def is_dry_mode(self) -> int:
        """Return 1 if in dry mode."""
        return int(self._is_mode(self.DRY_MODE))

    def is_auto_mode(self) -> int:
        """Return 1 if in auto mode."""
        return int(self._is_mode(self.AUTO_MODE))

    def is_eco_mode(self) -> int:
        """Return 1 if in eco mode."""
        return int(self._is_mode(self.ECO_MODE))

    def is_fan_mode(self) -> int:
        """Return 1 if fan mode enabled, else 0."""
        return int(self._is_mode(self.FAN_MODE))

    def is_off_mode(self) -> int:
        """Return 1 if fan mode enabled, else 0."""
        return int(self._is_mode(self.OFF_MODE))

    def is_controlled_mode(self) -> int:
        """Return True if mode is being controlled."""
        return self.current_mode in self.controlled_modes

    def is_heating(self) -> int:  # noqa R0201
        """Return 1 if heating relay is active, else 0."""
        return util.BOGUS_INT

    def is_cooling(self) -> int:  # noqa R0201
        """Return 1 if cooling relay is active, else 0."""
        return util.BOGUS_INT

    def is_drying(self) -> int:  # noqa R0201
        """Return 1 if drying relay is active, else 0."""
        return util.BOGUS_INT

    def is_auto(self) -> int:  # noqa R0201
        """Return 1 if auto relay is active, else 0."""
        return util.BOGUS_INT

    def is_eco(self) -> int:  # noqa R0201
        """Return 1 if eco relay is active, else 0."""
        return util.BOGUS_INT

    def is_fanning(self) -> int:  # noqa R0201
        """Return 1 if fan relay is active, else 0."""
        return util.BOGUS_INT

    def is_defrosting(self) -> int:  # noqa R0201
        """Return 1 if defrosting relay is active, else 0."""
        return util.BOGUS_INT

    def is_standby(self) -> int:  # noqa R0201
        """Return 1 if standby relay is active, else 0."""
        return util.BOGUS_INT

    def set_heat_setpoint(self, temp: int) -> None:  # noqa R0201
        """
        Set a new heat setpoint.

        This will also attempt to turn the thermostat to 'Cool'
        inputs:
            temp(int): desired temperature in °F.
        returns:
            None
        """
        del temp
        util.log_msg(
            f"WARNING: {util.get_function_name()}: function is not yet "
            f"implemented on this thermostat, doing nothing",
            mode=util.BOTH_LOG,
            func_name=1,
        )

    def set_cool_setpoint(self, temp: int) -> None:  # noqa R0201
        """
        Set a new cool setpoint.

        This will also attempt to turn the thermostat to 'Cool'
        inputs:
            temp(int): desired temperature in °F.
        returns:
            None
        """
        del temp
        util.log_msg(
            f"WARNING: {util.get_function_name()}: function is not yet "
            f"implemented on this thermostat, doing nothing",
            mode=util.BOTH_LOG,
            func_name=1,
        )

    def is_heat_deviation(self) -> bool:
        """
        Return True if heat is deviated.

        inputs:
            None
        returns:
            (bool): True if deviation exists.
        """
        return bool(self.is_heat_mode() and self.is_temp_deviated_from_schedule())

    def is_cool_deviation(self) -> bool:
        """
        Return True if cool is deviated.

        inputs:
            None
        returns:
            (bool): True if deviation exists.
        """
        return bool(self.is_cool_mode() and self.is_temp_deviated_from_schedule())

    # Thermostat-specific methods will be overloaded
    def get_display_temp(self) -> float:  # noqa R0201
        """Return the displayed temperature."""
        return float(util.BOGUS_INT)  # placeholder

    def get_display_humidity(self) -> float | None:  # noqa R0201
        """Return the displayed humidity."""
        return float(util.BOGUS_INT)  # placeholder

    def get_is_humidity_supported(self) -> bool:  # noqa R0201
        """Return humidity sensor status."""
        return util.BOGUS_BOOL  # placeholder

    def get_system_switch_position(self) -> int | str:  # noqa R0201
        """Return the 'SystemSwitchPosition'.

        The system switch position can be an integer or string depending
        on the thermostat API implementation.
        'SystemSwitchPosition' = 1 for heat, 2 for off (for integer-based)
        'SystemSwitchPosition' = "heat", "cool", etc. (for string-based)
        """
        return util.BOGUS_INT  # placeholder

    def get_heat_setpoint_raw(self) -> float:  # noqa R0201
        """Return raw heat set point(number only, no units)."""
        return float(util.BOGUS_INT)  # placeholder

    def get_heat_setpoint(self) -> str:  # noqa R0201
        """Return raw heat set point(number and units)."""
        return util.BOGUS_STR  # placeholder

    def get_schedule_program_heat(self) -> dict:  # noqa R0201
        """
        Return the heat setpoint schedule.

        inputs:
            None
        returns:
            (dict): scheduled heat set points and times in °F.
        """
        return util.bogus_dict  # placeholder

    def get_schedule_heat_sp(self) -> float:
        """Return the heat setpoint."""
        return float(util.BOGUS_INT)  # placeholder

    def get_cool_setpoint_raw(self) -> float:  # noqa R0201
        """Return raw cool set point (number only, no units)."""
        return float(util.BOGUS_INT)  # placeholder

    def get_cool_setpoint(self) -> str:  # noqa R0201
        """Return raw cool set point (number and units)."""
        return util.BOGUS_STR  # placeholder

    def get_schedule_program_cool(self) -> dict:  # noqa R0201
        """
        Return the cool setpoint schedule.

        inputs:
            None
        returns:
            (dict): scheduled cool set points and times in °F.
        """
        return util.bogus_dict  # placeholder

    def get_schedule_cool_sp(self) -> float:
        """Return the cool setpoint."""
        return float(util.BOGUS_INT)  # placeholder

    def get_vacation_hold(self) -> bool:  # noqa R0201
        """Return True if thermostat is in vacation hold mode."""
        return util.BOGUS_BOOL  # placeholder

    def get_is_invacation_hold_mode(self) -> bool:  # noqa R0201
        """Return the 'IsInVacationHoldMode' setting."""
        return util.BOGUS_BOOL  # placeholder

    def get_temporary_hold_until_time(self) -> int:  # noqa R0201
        """Return the 'TemporaryHoldUntilTime'"""
        return util.BOGUS_INT  # placeholder

    def get_wifi_strength(self) -> float:  # noqa R0201
        """Return the wifi signal strength in dBm."""
        return float(util.BOGUS_INT)  # placeholder

    def get_wifi_status(self) -> bool:  # noqa R0201
        """Return the wifi connection status."""
        return util.BOGUS_BOOL  # placeholder

    def get_battery_voltage(self) -> float:  # noqa R0201
        """Return the battery voltage in volts."""
        return float(util.BOGUS_INT)  # placeholder

    def get_battery_status(self) -> bool:  # noqa R0201
        """Return the battery status."""
        return util.BOGUS_BOOL  # placeholder

    def get_signals(self) -> dict[str, Optional[float]]:  # noqa R0201
        """
        Return the device signal data.

        Signal data is keyed by SIGNAL_KEYS, values are None when not reported.
        Thermostat types without signal data return an empty dict.

        inputs:
            None
        returns:
            (dict): signal data, empty if not supported.
        """
        return {}  # not supported by default

    def refresh_zone_info(self, force_refresh=False) -> None:
        """
        Refresh zone info.

        inputs:
            force_refresh(bool): if True, ignore expiration timer.
        returns:
            None, cached data is refreshed.
        """
        now_time = time.time()
        # refresh if past expiration date or force_refresh option
        if force_refresh or (
            now_time >= (self.last_fetch_time + self.fetch_interval_sec)
        ):
            self.zone_info = {}
            self.last_fetch_time = now_time

    def report_heating_parameters(self, switch_position=None):
        """
        Display critical thermostat settings and reading to the screen.

        inputs:
            switch_position(int): switch position override, used for testing.
        returns:
            None
        """
        # current temp as measured by thermostat
        util.log_msg(
            f"display temp={util.temp_value_with_units(self.get_display_temp())}",
            mode=util.BOTH_LOG,
            func_name=1,
        )

        # get switch position
        if switch_position is None:
            switch_position = self.get_system_switch_position()

        # heating status
        if switch_position == self.system_switch_position[self.HEAT_MODE]:
            util.log_msg(f"heat mode={self.is_heat_mode()}", mode=util.BOTH_LOG)
            util.log_msg(
                f"heat setpoint={self.get_heat_setpoint_raw()}", mode=util.BOTH_LOG
            )
            util.log_msg(
                f"schedule heat sp={self.get_schedule_heat_sp()}", mode=util.BOTH_LOG
            )

        # cooling status
        if switch_position == self.system_switch_position[self.COOL_MODE]:
            util.log_msg(f"cool mode={self.is_cool_mode()}", mode=util.BOTH_LOG)
            util.log_msg(
                f"cool setpoint={self.get_cool_setpoint_raw()}", mode=util.BOTH_LOG
            )
            util.log_msg(
                f"schedule cool sp={self.get_schedule_cool_sp()}", mode=util.BOTH_LOG
            )

        # hold settings
        util.log_msg(
            f"is in vacation hold mode={self.get_is_invacation_hold_mode()}",
            mode=util.BOTH_LOG,
        )
        util.log_msg(f"vacation hold={self.get_vacation_hold()}", mode=util.BOTH_LOG)
        util.log_msg(
            f"vacation hold until time={self.get_vacation_hold_until_time()}",
            mode=util.BOTH_LOG,
        )
        util.log_msg(
            f"temporary hold until time={self.get_temporary_hold_until_time()}",
            mode=util.BOTH_LOG,
        )

    def get_vacation_hold_until_time(self) -> int:  # noqa R0201
        """
        Return the 'VacationHoldUntilTime'.

        inputs:
            None
        returns:
            (int): vacation hold time in minutes.
        """
        return util.BOGUS_INT  # not implemented

    def update_runtime_parameters(self):
        """use runtime parameter overrides.

        inputs:
            None
        returns:
            None, updates class variables.
        """
        # map user input keys to class members.
        # "thermostat_type is not overwritten
        user_input_to_class_mapping = {
            api.input_flds.thermostat_type: "thermostat_type",
            api.input_flds.zone: "zone_number",
            api.input_flds.poll_time: "poll_time_sec",
            api.input_flds.connection_time: "connection_time_sec",
            api.input_flds.tolerance: "tolerance_degrees",
            api.input_flds.target_mode: "target_mode",
            api.input_flds.measurements: "measurements",
        }

        if self.verbose:
            print("\n")
            util.log_msg(
                "supervisor runtime parameters:", mode=util.BOTH_LOG, func_name=1
            )
        for inp, cls_method in user_input_to_class_mapping.items():
            user_input = api.uip.get_user_inputs(api.uip.zone_name, inp)
            if user_input is not None:
                setattr(self, cls_method, user_input)
                if self.verbose:
                    # Add units to specific parameters for clarity
                    if inp == api.input_flds.poll_time:
                        display_value = f"{user_input} seconds"
                    elif inp == api.input_flds.connection_time:
                        display_value = f"{user_input} seconds"
                    elif inp == api.input_flds.tolerance:
                        display_value = util.temp_value_with_units(
                            user_input, precision=0
                        )
                    else:
                        display_value = str(user_input)
                    util.log_msg(
                        f"{inp}={display_value}", mode=util.BOTH_LOG, func_name=1
                    )

    def verify_current_mode(self, target_mode):
        """
        Verify current mode matches target mode.

        inputs:
            target_mode(str): target mode override
        returns:
            (bool): True if current mode matches target mode,
                    or target mode is not specified.
        """
        if target_mode is None:
            return True
        else:
            return bool(self.current_mode == target_mode)

    def revert_thermostat_mode(self, target_mode):
        """
        Revert thermostat mode to target mode.

        inputs:
            target_mode(str): target mode override
        returns:
            target_mode(str) target_mode, which may get updated by
            this function.
        """
        # do not switch directly between hot and cold modes
        if (
            self.current_mode in self.heat_modes and target_mode in self.cool_modes
        ) or (self.current_mode in self.cool_modes and target_mode in self.heat_modes):
            util.log_msg(
                f"WARNING: target mode={target_mode}, switching from "
                f"{self.current_mode} to OFF_MODE to prevent damage to HVAC",
                mode=util.BOTH_LOG,
                func_name=1,
            )
            target_mode = self.OFF_MODE

        # revert the mode to target
        # UNKNOWN mode is bypassed
        if target_mode == self.UNKNOWN_MODE and self.verbose:
            print(
                f"{util.get_function_name()}: target_mode='{target_mode}', "
                "doing nothing."
            )
        else:
            self.set_mode(target_mode)

        return target_mode

    def measure_thermostat_repeatability(
        self,
        measurements=30,
        poll_interval_sec=0,
        func=None,
        measure_response_time=False,
    ):
        """
        Measure Thermostat repeatability and report statistics.

        inputs:
            measurements(int): number of measurements
            poll_interval_sec(int): delay between measurements
            func(obj): target function to run during repeatabilty measurement.
            measure_response_time(bool): measure stats on response time instead
                                         of function.
        returns:
            (dict): measurement statistics.
        """
        data_lst = []
        stats = {}
        valid_datatypes = (int, float)
        # set default measurement method if not provided.
        if func is None:
            func = self.get_display_temp

        # title message
        if poll_interval_sec > 0.0:
            delay_msg = f" with {poll_interval_sec} sec. delay between measurements"
        else:
            delay_msg = ""
        print(
            f"\nThermostat response times for {measurements} measurements{delay_msg}..."
        )

        # measurement loop
        for measurement in range(measurements):
            t_start = time.time()
            data = func()  # target command
            t_end = time.time()

            # accumulate stats
            tdelta = t_end - t_start
            if measure_response_time:
                data_lst.append(tdelta)
                measurement_display = tdelta
            else:
                # check for valid return type
                if not isinstance(data, valid_datatypes):
                    raise TypeError(
                        f"metric value={data}, data type={type(data)}, the "
                        "metric repeatability assessment requires a "
                        "function that returns the metric of types "
                        f"{valid_datatypes}"
                    )
                data_lst.append(data)
                measurement_display = data
            util.log_msg(
                f"measurement {measurement}={measurement_display} "
                f"(deltaTime={tdelta:.3f} sec, delay={poll_interval_sec} sec)",
                mode=util.BOTH_LOG,
                func_name=1,
            )
            time.sleep(poll_interval_sec)

        # calc stats
        stats["measurements"] = measurements
        stats["mean"] = round(statistics.mean(data_lst), 2)
        stats["stdev"] = round(statistics.stdev(data_lst), 2)
        stats["min"] = round(min(data_lst), 2)
        stats["max"] = round(max(data_lst), 2)
        stats["3sigma_upper"] = round((3.0 * stats["stdev"] + stats["mean"]), 2)
        stats["6sigma_upper"] = round((6.0 * stats["stdev"] + stats["mean"]), 2)
        return stats

    def display_basic_thermostat_summary(self, mode=util.STDOUT_LOG):
        """
        Display basic thermostat summary.

        inputs:
            mode(int): target log for data.
        returns:
            None, prints data to log and/or console.
        """
        print("\n")
        util.log_msg("current thermostat settings...", mode=mode, func_name=1)
        util.log_msg(f"zone name='{self.zone_name}'", mode=mode, func_name=1)
        sw_pos = util.get_key_from_value(
            self.system_switch_position, self.get_system_switch_position()
        )
        util.log_msg(
            f"system switch position: {self.get_system_switch_position()} "
            f"({sw_pos})",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"thermostat display temp="
            f"{util.temp_value_with_units(self.get_display_temp())}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"thermostat display humidity="
            f"{util.humidity_value_with_units(self.get_display_humidity())}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"heat set point={self.get_heat_setpoint()}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"cool set point={self.get_cool_setpoint()}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"heat schedule set point="
            f"{util.temp_value_with_units(self.get_schedule_heat_sp())}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"cool schedule set point="
            f"{util.temp_value_with_units(self.get_schedule_cool_sp())}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"(schedule) heat program={self.get_schedule_program_heat()}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"(schedule) cool program={self.get_schedule_program_cool()}",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"heat mode={self.is_heat_mode()} "
            f"(actively heating={self.is_heating()})",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"cool mode={self.is_cool_mode()} "
            f"(actively cooling={self.is_cooling()})",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"dry mode={self.is_dry_mode()} (actively drying={self.is_drying()})",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"auto mode={self.is_auto_mode()} (actively auto={self.is_auto()})",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"eco mode={self.is_eco_mode()} (actively eco={self.is_eco()})",
            mode=mode,
            func_name=1,
        )
        util.log_msg(
            f"fan mode={self.is_fan_mode()} (actively fanning={self.is_fanning()})",
            mode=mode,
            func_name=1,
        )
        util.log_msg(f"off mode={self.is_off_mode()}", mode=mode, func_name=1)
        util.log_msg(f"hold={self.get_vacation_hold()}", mode=mode, func_name=1)
        util.log_msg(
            f"temporary hold minutes={self.get_temporary_hold_until_time()}",
            mode=mode,
            func_name=1,
        )

    def revert_temperature_deviation(self, setpoint=None, msg=""):
        """
        Revert the temperature deviation.

        inputs:
            setpoint(int or float): setpoint in °F
            msg(str): status message to display.
        returns:
            None
        """
        if setpoint is None:
            setpoint = self.current_setpoint

        mode_str = self.current_mode.upper() if self.current_mode else "UNKNOWN"
        eml.send_email_alert(
            subject=f"{self.thermostat_type} {mode_str} "
            f"deviation alert on zone {self.zone_name}",
            body=msg,
        )
        util.log_msg(
            f"\n*** {self.thermostat_type} {mode_str} "
            f"deviation detected on zone {self.zone_name}, "
            f"reverting thermostat to heat schedule ***\n",
            mode=util.BOTH_LOG,
        )
        self.revert_setpoint_func(int(setpoint))  # type: ignore[arg-type]

    def function_not_supported(self, *_, **__):
        """Function for unsupported activities."""
        util.log_msg(
            f"WARNING (in {util.get_function_name(2)}): function call is "
            f"not supported on this thermostat type",
            mode=util.BOTH_LOG,
        )

    def display_runtime_settings(self):
        """
        Display runtime settings to console.

        inputs:
            None
        returns:
            None
        """
        # poll time setting:
        util.log_msg(
            f"polling time set to {self.poll_time_sec / 60.0:.1f} minutes "
            f"({self.poll_time_sec} seconds)",
            mode=util.BOTH_LOG,
        )

        # reconnection time to thermostat server:
        util.log_msg(
            f"server re-connect time set to "
            f"{int(self.connection_time_sec / 60.0)} minutes "
            f"({self.connection_time_sec} seconds)",
            mode=util.BOTH_LOG,
        )

        # tolerance to set point:
        util.log_msg(
            f"tolerance to set point is set to "
            f"{util.temp_value_with_units(self.tolerance_degrees, precision=0)}",
            mode=util.BOTH_LOG,
        )

    def display_session_settings(self):
        """
        Display session settings to console.

        inputs:
            None
        returns:
            None
        """
        # set log file name
        util.log_msg.file_name = (  # type: ignore[attr-defined]
            self.thermostat_type + "_" + str(self.zone_name) + ".txt"
        )

        util.log_msg(
            f"{self.thermostat_type} thermostat zone {self.zone_name} "
            f"monitoring service\n",
            mode=util.BOTH_LOG,
        )

        util.log_msg("session settings:", mode=util.BOTH_LOG)

        util.log_msg(
            "thermostat %s for %s\n"
            % (
                ["is being monitored", "will be reverted"][self.revert_deviations],
                [
                    "energy consuming deviations\n("
                    "e.g. heat setpoint above schedule "
                    "setpoint, cool setpoint below schedule"
                    " setpoint)",
                    "all schedule deviations",
                ][self.revert_all_deviations],
            ),
            mode=util.BOTH_LOG,
        )

    def _init_loop_timing(self, max_measurements):
        """
        Compute the maximum loop time and log it.

        inputs:
            max_measurements(int | None): total number of measurements planned
        returns:
            (tuple): (max_loop_time_sec, loop_start_time) where both are None
                     when max_measurements is falsy.
        """
        if max_measurements:
            # Calculate max time: (measurements * poll_time) + generous buffer
            # for network operations and retries
            max_loop_time_sec = (max_measurements * self.poll_time_sec) + (
                max_measurements * 300
            )  # 5 min buffer per measurement
            loop_start_time = time.time()
            util.log_msg(
                f"supervisor_loop: max_loop_time="
                f"{max_loop_time_sec / 86400.0:.1f} days "
                f"for {max_measurements} measurements",
                mode=util.DUAL_STREAM_LOG,
                func_name=1,
            )
            return max_loop_time_sec, loop_start_time
        return None, None

    def _check_loop_timed_out(
        self,
        max_loop_time_sec,
        loop_start_time,
        measurement,
        max_measurements,
        context: str = "",
    ):
        """
        Check whether the overall loop wall-clock time has been exceeded.

        Logs a warning and sets measurement beyond max_measurements when
        the timeout is reached so the outer loop terminates gracefully.

        inputs:
            max_loop_time_sec(float | None): maximum allowed elapsed seconds
            loop_start_time(float | None): epoch time when loop started
            measurement(int): current measurement index
            max_measurements(int): total measurements planned
            context(str): optional description added to the log message
        returns:
            (tuple): (timed_out: bool, measurement: int)
        """
        if max_loop_time_sec and loop_start_time:
            elapsed_time = time.time() - loop_start_time
            if elapsed_time > max_loop_time_sec:
                suffix = f" {context}" if context else ""
                util.log_msg(
                    f"supervisor_loop: exceeded max loop time{suffix} "
                    f"({elapsed_time:.1f}s > {max_loop_time_sec}s), "
                    f"exiting loop at measurement {measurement}",
                    mode=util.BOTH_LOG,
                    func_name=1,
                )
                return True, max_measurements + 1
        return False, measurement

    def _warn_slow_iteration(
        self,
        iteration_elapsed: float,
        max_loop_time_sec,
        max_measurements,
    ) -> None:
        """
        Log a warning when a single get_current_mode() call takes too long.

        inputs:
            iteration_elapsed(float): seconds the iteration took
            max_loop_time_sec(float | None): maximum loop time budget
            max_measurements(int | None): total measurements planned
        returns:
            None
        """
        if max_loop_time_sec and iteration_elapsed > (
            max_loop_time_sec / max_measurements
        ):
            util.log_msg(
                f"supervisor_loop: single iteration took "
                f"{iteration_elapsed:.1f}s "
                f"(exceeds "
                f"{max_loop_time_sec / max_measurements:.1f}s threshold), "
                "may indicate network issues",
                mode=util.BOTH_LOG,
                func_name=1,
            )

    def _update_mode_state(
        self,
        current_mode_dict: dict,
        previous_mode_dict: dict,
        debug: bool,
    ) -> dict:
        """
        Report heating parameters when mode changes and latch new state.

        inputs:
            current_mode_dict(dict): mode dict from this poll cycle
            previous_mode_dict(dict): mode dict from the previous cycle
            debug(bool): debug flag
        returns:
            (dict): updated previous_mode_dict (equals current_mode_dict
                    if a change was detected, unchanged otherwise)
        """
        if current_mode_dict != previous_mode_dict:
            if debug:
                self.report_heating_parameters()
            return current_mode_dict  # latch
        return previous_mode_dict

    def _revert_mode_if_needed(self) -> None:
        """
        Revert the thermostat mode to target if it doesn't match.

        inputs:
            None
        returns:
            None
        """
        if not self.verify_current_mode(
            api.uip.get_user_inputs(api.uip.zone_name, api.input_flds.target_mode)
        ):
            api.uip.set_user_inputs(
                api.uip.zone_name,
                api.input_flds.target_mode,
                self.revert_thermostat_mode(
                    api.uip.get_user_inputs(
                        api.uip.zone_name, api.input_flds.target_mode
                    )
                ),
            )

    def _revert_temp_if_needed(self, current_mode_dict: dict) -> None:
        """
        Revert the temperature setpoint if a schedule deviation is detected.

        inputs:
            current_mode_dict(dict): current mode information including
                status_msg
        returns:
            None
        """
        if (
            self.revert_deviations
            and self.is_controlled_mode()
            and self.is_temp_deviated_from_schedule()
        ):
            self.revert_temperature_deviation(
                self.schedule_setpoint, current_mode_dict["status_msg"]
            )

    def supervisor_loop(self, Thermostat, session_count, measurement, debug):
        """
        Loop through supervisor algorithm.

        inputs:
            Thermostat(obj):  Thermostat instance object
            session_count(int):  current session
            measurement(int):  current measurement index
            debug(bool): debug flag
        returns:
            measurement(int): current measurement count
        """
        global connection_ok  # noqa W603

        # initialize poll counter
        poll_count = 1
        previous_mode_dict = {}

        # Calculate maximum loop time based on expected measurements
        max_measurements = api.uip.get_user_inputs(
            api.uip.zone_name, api.input_flds.measurements
        )
        max_loop_time_sec, loop_start_time = self._init_loop_timing(max_measurements)

        # poll thermostat settings
        while not api.uip.max_measurement_count_exceeded(measurement):
            # Check for overall loop timeout before any blocking operations
            timed_out, measurement = self._check_loop_timed_out(
                max_loop_time_sec, loop_start_time, measurement, max_measurements
            )
            if timed_out:
                break

            # query thermostat for current settings and set points
            iteration_start_time = time.time()
            try:
                current_mode_dict = self.get_current_mode(
                    session_count,
                    poll_count,
                    flag_all_deviations=self.revert_all_deviations,
                )
            except Exception as e:
                util.log_msg(
                    f"supervisor_loop: exception in get_current_mode: {e}",
                    mode=util.BOTH_LOG,
                    func_name=1,
                )
                # Check if we've exceeded max time due to retries
                timed_out, measurement = self._check_loop_timed_out(
                    max_loop_time_sec,
                    loop_start_time,
                    measurement,
                    max_measurements,
                    context="after exception",
                )
                if timed_out:
                    break
                # Re-raise to maintain existing error handling behavior
                raise

            # Warn if single iteration was unusually slow
            self._warn_slow_iteration(
                time.time() - iteration_start_time,
                max_loop_time_sec,
                max_measurements,
            )

            # debug data on change from previous poll
            previous_mode_dict = self._update_mode_state(
                current_mode_dict, previous_mode_dict, debug
            )

            # revert thermostat mode if not matching target
            self._revert_mode_if_needed()

            # revert thermostat to schedule if heat override is detected
            self._revert_temp_if_needed(current_mode_dict)

            # increment poll count
            poll_count += 1
            measurement += 1

            # polling delay
            time.sleep(self.poll_time_sec)

            # refresh zone info
            connection_ok = True
            self.refresh_zone_info()

            # reconnect
            if (
                (time.time() - self.session_start_time_sec) > self.connection_time_sec
            ) or not connection_ok:
                util.log_msg(
                    "forcing re-connection to thermostat...", mode=util.BOTH_LOG
                )
                del Thermostat
                break  # force reconnection

        # return measurement count
        return measurement


def create_thermostat_instance(
    thermostat_type, zone, ThermostatClass, ThermostatZone, verbose=True
):
    """
    Create Thermostat and Zone instances.

    inputs:
        tstat(int):  thermostat_type
        zone(int): zone number
        zone_name(str): name of zone
        ThermostatClass(cls): Thermostat class
        ThermostatZone(cls): ThermostatZone class
        verbose(bool): debug flag
    returns:
        Thermostat(obj): Thermostat object
        Zone(obj):  Zone object
    """
    util.log_msg.debug = verbose  # type: ignore[attr-defined]

    # verify required env vars
    api.verify_required_env_variables(thermostat_type, str(zone), verbose=verbose)

    # import hardware module
    api.load_hardware_library(thermostat_type)

    # create Thermostat object
    Thermostat = ThermostatClass(zone, verbose=verbose)
    if verbose:
        Thermostat.print_all_thermostat_metadata(zone)

    # create Zone object
    Zone = ThermostatZone(Thermostat, verbose=verbose)

    # update runtime overrides
    # thermostat_type
    api.uip.set_user_inputs(
        api.uip.zone_name, api.input_flds.thermostat_type, thermostat_type
    )
    # zone
    api.uip.set_user_inputs(api.uip.zone_name, api.input_flds.zone, zone)
    Zone.update_runtime_parameters()

    return Thermostat, Zone


def thermostat_basic_checkout(thermostat_type, zone, ThermostatClass, ThermostatZone):
    """
    Perform basic Thermostat checkout.

    inputs:
        tstat(int):  thermostat_type
        zone(int): zone number
        ThermostatClass(cls): Thermostat class
        ThermostatZone(cls): ThermostatZone class
    returns:
        Thermostat(obj): Thermostat object
        Zone(obj):  Zone object
    """
    util.log_msg.debug = True  # type: ignore[attr-defined]

    # create class instances
    Thermostat, Zone = create_thermostat_instance(
        thermostat_type, zone, ThermostatClass, ThermostatZone
    )

    Zone.display_basic_thermostat_summary()

    return Thermostat, Zone


def get_wifi_status_display(wifi_status):
    """
    Return string to display based on wifi status.

    inputs:
        wifi_status(bool, float, None): wifi status.
    returns:
        (str): wifi status
    """
    wifi_status_display_dict = {
        False: "weak",
        True: "ok",
    }
    try:
        return wifi_status_display_dict[wifi_status]
    except KeyError:
        return "unknown"


def get_battery_status_display(battery_status):
    """
    Return string to display based on battery status.

    inputs:
        wifi_status(bool, float, None): wifi status.
    returns:
        (str): wifi status
    """
    battery_status_display_dict = {
        False: "bad",
        True: "ok",
    }
    try:
        return battery_status_display_dict[battery_status]
    except KeyError:
        return "unknown"


def _is_signal_value(value: Any) -> bool:
    """Return True if value is a reported (numeric, non-bool) signal value."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _format_signal_level(value: Any, max_level: int) -> str:
    """Return a signal level as 'value/max', or 'N/A' if not reported."""
    if not _is_signal_value(value):
        return "N/A"
    return f"{value:g}/{max_level}"


def _format_signal_battery(value: Any) -> str:
    """Return the battery health level with its meaning, e.g. '3/3 (ok)'."""
    if not _is_signal_value(value):
        return "N/A"
    label = SIGNAL_BATTERY_DISPLAY.get(value, "unknown")
    return f"{_format_signal_level(value, SIGNAL_BATTERY_MAX)} ({label})"


def get_signals_display(signals: Optional[dict]) -> str:
    """
    Return string to display for device signal data.

    Values that are not reported are shown as 'N/A' so that one missing
    value does not hide the rest of the signal data.

    inputs:
        signals(dict, None): signal data keyed by SIGNAL_KEYS, see
                             ThermostatCommonZone.get_signals().
    returns:
        (str): e.g. 'LFR 5/5, Wi-Fi 4/5, temp 41 °F, battery 3/3 (ok)',
               'N/A' if no signal data is available.
    """
    if not signals or not any(
        _is_signal_value(signals.get(key)) for key in SIGNAL_KEYS
    ):
        return "N/A"

    temp = signals.get(SIGNAL_TEMP)
    temp_display = f"{temp:g} {DEGREE_SIGN}F" if _is_signal_value(temp) else "N/A"
    lfr = _format_signal_level(signals.get(SIGNAL_LFR), SIGNAL_STRENGTH_MAX)
    wifi = _format_signal_level(signals.get(SIGNAL_WIFI), SIGNAL_STRENGTH_MAX)
    battery = _format_signal_battery(signals.get(SIGNAL_BATTERY))
    return f"LFR {lfr}, Wi-Fi {wifi}, temp {temp_display}, battery {battery}"


def print_select_data_from_all_zones(
    thermostat_type: str,
    zone_lst: Sequence[Union[int, str]],
    ThermostatClass: Type[ThermostatCommon],
    ThermostatZone: Type[ThermostatCommonZone],
    display_wifi: bool = True,
    display_battery: bool = True,
    display_outdoor_weather: bool = True,
    display_signals: bool = False,
) -> Tuple[Optional[ThermostatCommon], Optional[ThermostatCommonZone]]:
    """
    Print an aligned table with each zone followed by its selected data.

    inputs:
        thermostat_type(str): thermostat type
        zone_lst(list): list of zones
        ThermostatClass(cls): Thermostat class
        ThermostatZone(cls): ThermostatZone class
        display_wifi(bool): display wifi status
        display_battery(bool): display battery status
        display_outdoor_weather(bool): display outdoor weather data
        display_signals(bool): display device signal data (e.g. blink
                               camera signals), shown after battery status
    returns:
        Thermostat(obj | None): Thermostat object or None if zone_lst is empty
        Zone(obj | None):  Zone object or None if zone_lst is empty
    """
    util.log_msg.debug = False  # type: ignore[attr-defined]
    print("\nquerying select data for all zones:")

    # Handle empty zone list
    if not zone_lst:
        print("No zones to query")
        return None, None

    outdoor_weather_data = _get_outdoor_weather_data(
        thermostat_type, zone_lst, display_outdoor_weather
    )
    headers = ["Zone", "Name", "Temperature"]
    if display_wifi:
        headers.append("Wi-Fi")
    if display_battery:
        headers.append("Battery")
    if display_signals:
        headers.append("Signals")
    has_weather_data = any(outdoor_weather_data.values())
    if has_weather_data:
        headers.append("Outdoor weather")

    Thermostat = None
    Zone = None
    rows = []
    for zone in zone_lst:
        # create class instances
        Thermostat, Zone = create_thermostat_instance(
            thermostat_type, zone, ThermostatClass, ThermostatZone, verbose=False
        )
        zone_weather = outdoor_weather_data.get(
            _get_zone_zip_code(thermostat_type, zone)
        )
        weather_display = None
        if has_weather_data:
            weather_display = (
                weather.format_weather_display(zone_weather) if zone_weather else "N/A"
            )
        rows.append(
            _build_zone_select_data_row(
                zone,
                Zone,
                display_wifi,
                display_battery,
                display_signals,
                weather_display,
            )
        )
    _print_select_data_table(headers, rows)

    return Thermostat, Zone


def _get_outdoor_weather_data(
    thermostat_type: str,
    zone_lst: Sequence[Union[int, str]],
    display_outdoor_weather: bool,
) -> dict[str, dict[str, Any]]:
    """Return weather data once per distinct zone zip code."""
    if not display_outdoor_weather:
        return {}

    weather_data_by_zip = {}
    try:
        zip_codes = dict.fromkeys(
            zip_code
            for zone in zone_lst
            if (zip_code := _get_zone_zip_code(thermostat_type, zone))
        )
        if not zip_codes:
            return weather_data_by_zip

        api_key = weather.get_weather_api_key()
    except Exception as e:
        util.log_msg(
            f"Failed to get outdoor weather data: {e}",
            mode=util.BOTH_LOG,
            func_name=1,
        )
        return weather_data_by_zip

    for zip_code in zip_codes:
        try:
            weather_data_by_zip[zip_code] = weather.get_outdoor_weather(
                zip_code, api_key
            )
        except Exception as e:
            util.log_msg(
                f"Failed to get outdoor weather data for ZIP {zip_code}: {e}",
                mode=util.BOTH_LOG,
                func_name=1,
            )
    return weather_data_by_zip


def _get_zone_zip_code(thermostat_type: str, zone: int | str) -> str | None:
    """Return a zone's zip code, falling back to its thermostat default."""
    thermostat_config = api.SUPPORTED_THERMOSTATS.get(thermostat_type, {})
    config_module = next(
        (module for module in api.config_modules if module.ALIAS == thermostat_type),
        None,
    )
    zone_metadata = getattr(config_module, "metadata", {}).get(zone, {})
    if not zone_metadata:
        zone_metadata = next(
            (
                metadata
                for metadata_zone, metadata in getattr(
                    config_module, "metadata", {}
                ).items()
                if str(metadata_zone) == str(zone)
            ),
            {},
        )
    return zone_metadata.get("zip_code") or thermostat_config.get("zip_code")


def _build_zone_select_data_row(
    zone: Union[int, str],
    zone_obj: ThermostatCommonZone,
    display_wifi: bool,
    display_battery: bool,
    display_signals: bool,
    weather_display: Optional[str],
) -> List[str]:
    """Build a table row without querying disabled optional fields."""
    display_temp = zone_obj.get_display_temp()
    temp_display = f"{display_temp:.1f} °F" if display_temp is not None else "N/A"
    row = [str(zone), str(zone_obj.zone_name), temp_display]

    if display_wifi:
        wifi_strength = zone_obj.get_wifi_strength()
        wifi_status = get_wifi_status_display(zone_obj.get_wifi_status())
        row.append(f"{wifi_strength} dBm ({wifi_status})")

    if display_battery:
        battery_voltage = zone_obj.get_battery_voltage()
        battery_status = get_battery_status_display(zone_obj.get_battery_status())
        row.append(f"{battery_voltage:.2f} volts ({battery_status})")

    if display_signals:
        row.append(get_signals_display(zone_obj.get_signals()))

    if weather_display is not None:
        row.append(weather_display)
    return row


def _print_select_data_table(headers: List[str], rows: List[List[str]]) -> None:
    """Size columns to fit the headers and all zone values before printing."""
    widths = [max(len(value) for value in column) for column in zip(headers, *rows)]
    for index, row in enumerate([headers] + rows):
        print(" | ".join(value.ljust(width) for value, width in zip(row, widths)))
        if index == 0:
            print("-+-".join("-" * width for width in widths))


class AuthenticationError(ValueError):
    """denoted if we are completely unable to authenticate."""

    pass
