"""Environment variable handling."""

# built-in libraries
# built-in imports
import importlib.util
import io
import os
import platform
import socket
import sys
import traceback

# third-party imports
# third party libraries
import psutil

# local imports
# thermostat config files
from src import (
    honeywell_config,
    kumolocal_config,
    mmm_config,
    nest_config,
    sht31_config,
    site_settings,
)
from src import utilities as util

MIN_PYTHON_MAJOR_VERSION = 3  # minimum python major version required
MIN_PYTHON_MINOR_VERSION = 7  # minimum python minor version required

SUPERVISOR_ENV_FILE_NAME = "supervisor-env.txt"

# all environment variables required by code should be registered here
env_variables = {
    "GMAIL_USERNAME": None,
    "GMAIL_PASSWORD": None,
    "FLASK_LIMITER_STORAGE_URI": None,
}
env_variables.update(honeywell_config.env_variables)
env_variables.update(kumolocal_config.env_variables)
env_variables.update(mmm_config.env_variables)
env_variables.update(nest_config.env_variables)
env_variables.update(sht31_config.env_variables)


def _read_supervisor_env_file():
    """
    Read environment variables from supervisor-env.txt file.

    Returns:
        dict: Dictionary of environment variables from file, empty if file
              doesn't exist or can't be read.
    """
    env_dict = {}
    try:
        # Prefer the current directory, then the project root when launched
        # from a subdirectory such as src.
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env_file_paths = [
            os.path.join(os.getcwd(), SUPERVISOR_ENV_FILE_NAME),
            os.path.join(project_root, SUPERVISOR_ENV_FILE_NAME),
        ]
        for env_file_path in dict.fromkeys(env_file_paths):
            if not os.path.exists(env_file_path):
                continue
            with open(env_file_path, "r", encoding="utf-8-sig") as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
                    # Skip empty lines and comments
                    if not line or line.startswith("#"):
                        continue
                    # Parse KEY=VALUE format
                    if "=" in line:
                        key, value = line.split("=", 1)
                        env_dict[key.strip()] = value.strip()
                    else:
                        util.log_msg(
                            f"Invalid format in {SUPERVISOR_ENV_FILE_NAME} line "
                            f"{line_num}: {line}",
                            mode=util.DEBUG_LOG,
                        )
            break
    except Exception as ex:
        util.log_msg(
            f"Error reading {SUPERVISOR_ENV_FILE_NAME}: {str(ex)}",
            mode=util.DEBUG_LOG,
        )
    return env_dict


def get_env_variable(env_key, default=None):
    """
    Get environment variable.

    Read site.ini credentials first, followed by the legacy file and environment.
    Sensitive values are masked in logs.

    inputs:
       env_key(str): env variable of interest
       default: default value to return if env variable is not found (optional)
    returns:
       (dict): {status, value, key, source}
    """
    # defaults
    return_buffer = {
        "status": util.NO_ERROR,
        "value": None,
        "key": env_key,
        "source": None,
    }

    try:
        env_value, env_source = _get_env_value_and_source(env_key)
    except KeyError:
        if default is None:
            util.log_msg(
                f"FATAL ERROR: required environment variable '{env_key}'"
                " is missing.",
                mode=util.STDOUT_LOG + util.DATA_LOG,
            )
            return_buffer["status"] = util.ENVIRONMENT_ERROR
            return return_buffer
        return_buffer["value"] = default
        return_buffer["source"] = "default"
        value_shown = _mask_sensitive_env_value(env_key, default)
        util.log_msg(
            f"{env_key}={value_shown} (using default value)",
            mode=util.DEBUG_LOG,
        )
        return return_buffer

    return_buffer["value"] = env_value
    return_buffer["source"] = env_source
    value_shown = _mask_sensitive_env_value(env_key, env_value)
    util.log_msg(f"{env_key}={value_shown}", mode=util.DEBUG_LOG)
    return return_buffer


def get_config_value(key: str, default: str = "") -> str:
    """Return a configured value without logging when it is absent."""
    try:
        return _get_env_value_and_source(key)[0]
    except KeyError:
        return default


def _get_env_value_and_source(env_key):
    """Return environment value and source for the provided key."""
    # unit test key is not required to be in env var list
    if env_key == sht31_config.UNIT_TEST_ENV_KEY:
        return get_local_ip(), "unit_test"

    config_path = site_settings.DEFAULT_SITE_SETTINGS_PATH
    if config_path.exists():
        parser = site_settings._read_ini(config_path)
        if parser.has_option("credentials", env_key):
            return parser.get("credentials", env_key, raw=True), "site.ini"

    # Retain the legacy file as a migration fallback.
    file_env_vars = _read_supervisor_env_file()
    # Handle None return from mocked function
    if file_env_vars is None:
        file_env_vars = {}
    if env_key in file_env_vars:
        util.log_msg(
            f"Environment variable '{env_key}' loaded from "
            f"{SUPERVISOR_ENV_FILE_NAME}",
            mode=util.DEBUG_LOG,
        )
        return file_env_vars[env_key], SUPERVISOR_ENV_FILE_NAME

    # Fall back to system environment variables
    return os.environ[env_key], "environment_variable"


def _mask_sensitive_env_value(env_key, env_value):
    """Return masked display text for sensitive environment values."""
    env_key_upper = str(env_key).upper()
    sensitive_markers = (
        "PASSWORD",
        "2FA",
        "API_KEY",
        "APPID",
        "APP_ID",
        "TOKEN",
        "SECRET",
    )
    if any(marker in env_key_upper for marker in sensitive_markers):
        return "(hidden)"
    return env_value


def set_env_variable(key, val):
    """
    Set environment variable.

    inputs:
        key(str): env var name
        val(str, int, bool): env value
    returns:
        None
    """
    if val is None:
        raise AttributeError("environment value cannot be none")
    if key is None:
        raise AttributeError("environment key cannot be none")
    elif not isinstance(key, str):
        raise AttributeError(
            f"environment key '{key}' must be a string, is type {type(key)}"
        )
    os.environ[key] = str(val)


def load_all_env_variables():
    """
    Load all environment variables into a dictionary.

    inputs:
        None
    returns:
        None, populates env_variables dict.
    """
    for key in env_variables:
        util.log_msg(f"checking key: {key}", mode=util.BOTH_LOG, func_name=1)
        env_variables[key] = get_env_variable(key)["value"]


def is_interactive_environment():
    """Return True if script is run through IDE."""
    try:
        parent_process = psutil.Process(os.getpid()).parent()
        parent = parent_process.name().lower()
    except (psutil.Error, OSError, AttributeError):
        return False

    non_interactive_parents = {
        "bash",
        "cmd.exe",
        "codex",
        "dash",
        "pwsh.exe",
        "powershell.exe",
        "py.exe",
        "sh",
        "sphinx-build.exe",
        "zsh",
    }
    interactive_parents = {
        "eclipse.exe",
        "pycharm.exe",
        "python.exe",
    }

    if parent in non_interactive_parents:
        return False
    if parent in interactive_parents:
        return True

    util.log_msg(
        f"unrecognized environment parent process '{parent}', "
        "treating as non-interactive",
        mode=util.DEBUG_LOG,
    )
    return False


def get_local_ip():
    """Get local IP address for this PC."""
    socket_obj = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # doesn't even have to be reachable
        socket_obj.connect(("10.255.255.255", 1))
        ip_address = socket_obj.getsockname()[0]
    except Exception:
        util.log_msg(traceback.format_exc(), mode=util.BOTH_LOG, func_name=1)
        ip_address = "127.0.0.1"
    finally:
        socket_obj.close()
    return ip_address


def is_azure_environment():
    """
    Return True if machine is Azure pipeline.

    Function assumes '192.' IP addresses are not Azure,
    everything else is Azure.
    """
    return "192." not in get_local_ip()


def is_windows_environment(verbose=False):
    """
    Return True if running on Windows PC.

    inputs:
        verbose(bool): debug flag.
    returns:
        (bool)
    """
    if verbose:
        print(f"platform={platform.system().upper()}")
    return "WINDOWS" in platform.system().upper()


def is_raspberrypi_environment(verbose=False):
    """
    Return True if running on Raspberry pi.

    inputs:
        verbose(bool): debug flag.
    returns:
        (bool)
    """
    try:
        with io.open("/sys/firmware/devicetree/base/model", "r", encoding="utf8") as m:
            if "raspberry pi" in m.read().lower():
                if verbose:
                    print("raspberry pi environment is detected")
                return True
    except Exception:  # noqa W703
        pass
    if verbose:
        print("raspberry pi environment is not detected")
    return False


def get_python_version(
    min_major_version=MIN_PYTHON_MAJOR_VERSION,
    min_minor_version=MIN_PYTHON_MINOR_VERSION,
    display_version=True,
):
    """
    Print current Python version to the screen.

    inputs:
        min_major_version(int): min allowed major version
        min_minor_version(int): min allowed minor version
        display_version(bool): True to print to screen.
    return:
        (tuple): (major version, minor version)
    """
    major_version = sys.version_info.major
    minor_version = sys.version_info.minor

    # display version
    if display_version:
        print(f"running on Python version {major_version}.{minor_version}")

    # check major version
    major_version_fail = False
    if min_major_version is not None:
        if not isinstance(min_major_version, (int, float)):
            raise TypeError(
                f"input parameter 'min_major_version is type "
                f"({type(min_major_version)}), not int or float"
            )
        if major_version < min_major_version:
            major_version_fail = True

    # check major version
    minor_version_fail = False
    if min_minor_version is not None:
        if not isinstance(min_minor_version, (int, float)):
            raise TypeError(
                f"input parameter 'min_minor_version is type "
                f"({type(min_minor_version)}), not int or float"
            )
        if minor_version < min_minor_version:
            minor_version_fail = True

    if major_version_fail or minor_version_fail:
        raise OSError(
            f"current python major version ({major_version}.{minor_version}) "
            f"is less than min python version required "
            f"({min_major_version}.{min_minor_version})"
        )

    return (major_version, minor_version)


def _add_package_to_path(pkg, verbose=False):
    """Add package to sys.path if provided."""
    if pkg is None:
        return

    pkg_path = get_parent_path(os.getcwd()) + "//" + pkg
    print(f"adding package '{pkg_path}' to path...")
    # add to front(0) of path to ensure that package folder is prioritized over
    # local folder
    sys.path.insert(0, pkg_path)
    if verbose:
        print(f"sys.path={sys.path}")


def _import_from_path(name, path, verbose=False):
    """Import module from specific path."""
    # check if module is already imported to avoid re-importing
    if name in sys.modules:
        if verbose:
            print(f"module '{name}' already imported, reusing existing module")
        return sys.modules[name]

    # convert to abs path
    path = convert_to_absolute_path(path)

    # local file import from relative or abs path
    print(f"WARNING: attempting local import of {name} from path {path}...")
    if verbose:
        print(f"target dir contents={os.listdir(path)}")
        print(f"adding '{path}' to system path")
    sys.path.insert(1, path)
    mod = importlib.import_module(name)
    if mod is None:
        raise ModuleNotFoundError(f"module '{name}' could not be found at {path}")
    return mod


def _import_from_installed_packages(name, path):
    """Import module from installed packages."""
    spec = importlib.util.find_spec(name, path)
    if spec is None:
        raise ModuleNotFoundError(f"module '{name}' could not be found")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    if spec.loader is not None:
        spec.loader.exec_module(mod)
    return mod


def dynamic_module_import(name, path=None, pkg=None, verbose=False):
    """
    Find and load python module.

    TODO: this module results in a resource warning within unittest:
    sys:1: ResourceWarning: unclosed <socket.socket fd=628,
    family=AddressFamily.AF_INET, type=SocketKind.SOCK_DGRAM, proto=0,
    laddr=('0.0.0.0', 64963)>

    inputs:
        name(str): module name
        path(str): file path (either relative or abs path),
                   if path is None then will import from installed packages
        pkg(str): package to add to path
        verbose(bool): debug flag
    returns:
        mod(module): module object
    """
    _add_package_to_path(pkg, verbose)

    try:
        mod = _import_module_by_path(name, path, verbose)
        show_package_version(mod)
        return mod
    except Exception as ex:
        _handle_import_error(ex, name)


def _import_module_by_path(name, path, verbose):
    """Import module based on whether path is provided."""
    if path:
        return _import_from_path(name, path, verbose)
    else:
        return _import_from_installed_packages(name, path)


def _handle_import_error(exception, module_name):
    """Handle module import errors."""
    util.log_msg(traceback.format_exc(), mode=util.BOTH_LOG, func_name=1)
    util.log_msg("module load failed: " + module_name, mode=util.BOTH_LOG, func_name=1)
    raise exception


def convert_to_absolute_path(relative_path):
    """
    Convert a relative path to an absolute path.

    inputs:
        relative_path(str): relative path
    returns:
        (str): absolute path
    """
    if not isinstance(relative_path, str):
        raise TypeError("relative_path must be a string")
    return os.path.abspath(relative_path).replace("\\", "/")


def get_parent_path(source_path, verbose=False):
    """
    Return the absolute path to the parent folder.

    inputs:
        source_path(str): source path
        verbose(bool): prints debug data.
    returns:
        (str): abs path to parent folder.
    """
    parent_path = os.path.abspath(os.path.join(source_path, os.pardir)).replace(
        "\\", "/"
    )
    if verbose:
        print(f"parent path={parent_path}")
    return parent_path


def get_package_version(module, element=None, verbose=False):
    """
    Get the package version for an installed package.

    inputs:
        module(obj): imported module
        element(str): element, if None will return the entire package
        verbose(bool): debug flag
    returns:
        (tuple) of ints if element is None, else returns int.
    """
    # cast lowercase if string
    if isinstance(element, str):
        element = element.lower()

    module_version = _resolve_module_version_string(module)

    # parse the version string into a tuple of ints
    ver_tuple = tuple(map(int, module_version.split(".")))
    if verbose:
        print(f"{module} element {element} package version={ver_tuple}")
    if element is None:
        return_val = ver_tuple
    elif element in ["major", 0]:
        return_val = ver_tuple[0]
    elif element in ["minor", 1]:
        return_val = ver_tuple[1]
    elif element in ["patch", 2]:
        try:
            return_val = ver_tuple[2]
        except IndexError:
            return_val = 0
    else:
        raise AttributeError(f"{element} is not a valid choice for element input")
    return return_val


def _resolve_module_version_string(module):
    """
    Resolve a package version string from module metadata.

    This prefers module.__version__ when available, then attempts metadata-based
    distribution lookup, and finally falls back to a parent package __version__
    for dotted module names.

    inputs:
        module(obj): imported module object.
    returns:
        (str): version string in the form "x.y.z".
    """
    module_attr_version = getattr(module, "__version__", None)
    if isinstance(module_attr_version, str) and module_attr_version:
        return ".".join(module_attr_version.split(".")[:3])

    try:
        import importlib.metadata  # type: ignore[no-redef]
    except ImportError:
        return "0.0.0"

    for package_name in _metadata_name_candidates(module):
        try:
            metadata_version = importlib.metadata.version(package_name)
            return ".".join(metadata_version.split(".")[:3])
        except importlib.metadata.PackageNotFoundError:
            continue

    parent_version = _get_top_level_package_version(module)
    if parent_version is not None:
        return ".".join(parent_version.split(".")[:3])

    return "0.0.0"


def _metadata_name_candidates(module):
    """
    Build likely metadata package names for a module.

    inputs:
        module(obj): imported module object.
    returns:
        (list[str]): ordered unique package/distribution names.
    """
    module_name = getattr(module, "__name__", "")
    module_package = getattr(module, "__package__", "")
    top_level_name = module_name.split(".")[0] if module_name else ""

    import_names = [module_name, module_package, top_level_name]
    candidates = []
    seen = set()
    for import_name in import_names:
        if import_name and import_name not in seen:
            candidates.append(import_name)
            seen.add(import_name)

    try:
        import importlib.metadata  # type: ignore[no-redef]

        distribution_map = importlib.metadata.packages_distributions()
        for import_name in list(candidates):
            for dist_name in distribution_map.get(import_name, []):
                if dist_name and dist_name not in seen:
                    candidates.append(dist_name)
                    seen.add(dist_name)
    except Exception:
        # best effort only; retain import-name candidates
        pass

    return candidates


def _get_top_level_package_version(module):
    """
    Return top-level package __version__ for dotted module names.

    inputs:
        module(obj): imported module object.
    returns:
        (str|None): top-level package version or None if unavailable.
    """
    module_name = getattr(module, "__name__", "")
    if "." not in module_name:
        return None

    top_level_name = module_name.split(".")[0]
    parent_module = sys.modules.get(top_level_name)
    if parent_module is None:
        try:
            parent_module = importlib.import_module(top_level_name)
        except Exception:
            return None

    parent_version = getattr(parent_module, "__version__", None)
    if isinstance(parent_version, str) and parent_version:
        return parent_version
    return None


def show_package_version(module):
    """
    Display the current package version.

    inputs:
        module(obj): imported module.
    returns:
        (None): displays package version to stdio.
    """
    pkg_path = get_package_path(module).replace("\\", "/")
    pkg_version = get_package_version(module)
    # Ensure pkg_version is a tuple for string conversion
    if isinstance(pkg_version, int):
        pkg_version_str = str(pkg_version)
    else:
        pkg_version_str = ".".join(tuple(map(str, pkg_version)))
    print(f"'{module.__name__}' version {pkg_version_str} installed from {pkg_path}")


def get_package_path(module):
    """
    Get the path to the installed package.

    inputs:
        module(obj): imported module.
    returns:
        (str): path to installed package.
    """
    return module.__dict__["__file__"]


def get_flask_limiter_storage_uri():
    """
    Get Flask-Limiter storage URI from environment or default.

    Returns:
        str: Storage URI for Flask-Limiter. Defaults to 'memory://' if not set.
    """
    storage_uri = get_env_variable("FLASK_LIMITER_STORAGE_URI", default="memory://")[
        "value"
    ]
    return storage_uri
