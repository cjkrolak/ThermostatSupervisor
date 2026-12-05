[![Codacy Security Scan](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/codacy-analysis.yml/badge.svg)](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/codacy-analysis.yml)
[![CodeQL](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/codeql-analysis.yml/badge.svg)](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/codeql-analysis.yml)
[![Build Status](https://dev.azure.com/cjkrolak/ThermostatSupervisor/_apis/build/status%2Fcjkrolak.ThermostatSupervisor?branchName=develop)](https://dev.azure.com/cjkrolak/ThermostatSupervisor/_build/latest?definitionId=3&branchName=develop)
[![Docker Image CI](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/docker-image.yml/badge.svg)](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/docker-image.yml)
[![OSSAR](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/ossar-analysis.yml/badge.svg)](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/ossar-analysis.yml)
[![Pylint](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/pylint.yml/badge.svg)](https://github.com/cjkrolak/ThermostatSupervisor/actions/workflows/pylint.yml)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![Quality Gate Status](https://sonarcloud.io/api/project_badges/measure?project=cjkrolak_ThermostatSupervisor&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=cjkrolak_ThermostatSupervisor)

# ThermostatSupervisor:
supervisor to detect and correct thermostat deviations<br/>

# Thermostat & Temperature Monitor Support:
1. Honeywell thermostat through TCC web site (user must configure TCC web site credentials as environment variables).
2. 3M50 thermostat on local net (user must provide local IP address of each 3m50 thermostat zone).
3. SHT31 temperature sensor either locally or remote (user must provide local/remote IP address in environment variables and setup firewall port routing if remote).
4. Mitsubishi ductless thermostat through KumoCloud on remote network (monitoring) or local network (monitoring and control).
   - KumoCloud (v3 API) - dynamic zone assignments with improved functionality
5. Blink camera temperature sensors.
6. Nest thermostats.

# errata:
1. Honeywell thermostat support through TCC web site requires 3 minute poll time (or longer).  Default for this thermostat is set to 10 minutes.
2. a few other low frequency intermittent issues exist, refer to issues in github repo for details.
3. KumoCloud remote connection currently only supports monitoring, cannot set or revert settings.
4. supervisor_flask_server not currently working on Linux server.

# Build Information:
See [Build and Release Process](docs/build-and-release.md) for detailed release instructions.

## dependencies:
pyhtcc for Honeywell thermostats (pip3 install pyhtcc)<br/>
radiotherm for 3m50 thermostats (mhrivnak/radiotherm or pip3 install radiotherm)<br/>
flask, flask-resful, and fask-wtf for sht31 flask server<br/>
flask and flask-wtf for supervisor flask server<br/>
pykumo for kumocloud (KumoCloud v3 API) and kumolocal<br/>
blinkpy for blink camera temp sensor support<br/>
python-google-nest for nest temp sensor support<br/>
coverage for code coverage analysis<br/>
psutil for all thermostat types<br/>
refer to requirements.txt for full list of package dependencies.<br/>

## Run the Docker Image:
docker run --rm -it --privileged --env-file 'envfile' 'username'/src:'tag' src.'module' 'runtime parameters'<br/>
* '--rm' removes the docker container when done<br/>
* '-it' runs in interactive mode so that output is displayed in the console<br/>
* '--env-file' specifies your env variables from file 'envfile', see below for required env variables<br/>
* '--privileged' runs in privileged mode, this may be required to avoid PermissionErrors with device objects<br/>
* 'username' is your DockerHub username<br/>
* 'tag' is the Docker image tag (e.g. 'develop', 'main', etc.)<br/>
* 'module' is the module to run, (e.g. 'supervise', 'honeywell', 'kumocloud', etc.).<br/>
* 'runtime parameters' are supervise runtime parameters as specified below.<br/>

**Note:** Set `[deployment] timezone` in `site.ini` to an IANA timezone for
local timestamps. Without it, the `TZ` environment variable or the host's
local timezone is used. Mount `site.ini` into the container as described below.
Explicit timezone overrides require IANA timezone data and `time.tzset()`.
On Windows without `time.tzset()`, leave both the INI setting and `TZ` unset
to use the system-local timezone.

## GitHub repository environment variables required for docker image build (settings / secrets):
* 'DOCKER_USERNAME' is your DockerHub username<br/>
* 'DOCKER_PASSWORD' is your DockerHub password<br/>

# Execution Information:
## debug / diagnostics:
1. ./data/ folder contains supervisor logs, including integrated pyhtcc logs
2. Honeywell pyhtcc logs are integrated into supervisor logging (./data/honeywell_log.txt)

## required environment variables:<br/>
Environment variables required depend on the thermostat being used.<br/>
* All configurations require the GMAIL env vars:
  * 'GMAIL_USERNAME': email account to send notifications from (source) and to (destination)
  * 'GMAIL_PASSWORD': password for GMAIL_USERNAME
* Honeywell thermostat requires the 'TCC' env vars:
  * 'TCC_USERNAME':  username to Honeywell TCC website
  * 'TCC_PASSWORD':  password for TCC_USERNAME
* SHT31 temp sensors can use an address in `site.ini`, or the fallback
  environment variable `SHT31_REMOTE_IP_ADDRESS_<zone>`.
* Mitsubishi ductless requires the 'KUMOCLOUD' env vars:
  * 'KUMO_USERNAME': username for Kumocloud account
  * 'KUMO_PASSWORD': password for Kumocloud account
* Blink camera temp sensor requires the 'BLINK' env vars:
  * 'BLINK_USERNAME': username for Blink account
  * 'BLINK_PASSWORD': password for Blink account
  * 'BLINK_2FA': 2 factor auth string for Blink account
  * Setup details for credentials, 2FA, zone mapping, and precedence: [Blink User Setup](docs/blink-user.md)
* Nest thermostat requires the 'NEST' env vars or env vars supplied via a json file:
  * 'GCLOUD_CLIENT_ID': client ID from Google Clout OAuth credentials
  * 'GCLOUD_CLIENT_SECRET': client secret from Google Clout OAuth credentials
  * 'DAC_PROJECT_ID': project ID from the Nest Device access console
  * Optional env vars to automate initial authorization (eliminates manual URL prompt):
    * 'NEST_ACCESS_TOKEN': OAuth access token from previous authorization
    * 'NEST_REFRESH_TOKEN': OAuth refresh token from previous authorization
    * 'NEST_TOKEN_EXPIRES_IN': token expiration time in seconds (optional, defaults to 3600)
* Flask applications support optional security and functionality env vars:
  * 'SECRET_KEY': secret key for Flask CSRF protection (optional - auto-generated if not provided)
  * 'OPENWEATHER_API_KEY': OpenWeatherMap API key for outdoor weather data (optional - mock data used if not provided)

## updating environment variables:<br/>
* Linux: update file ~/.profile and then "source ~/.profile" to load the file<br/>
* Windows: define env variables in control panel and then re-start IDE<br/>
* docker image: export the env files to a text file and specify during the docker run command<br/>
* **Local development**: Create a `supervisor-env.txt` file in the project root directory with KEY=VALUE pairs (one per line). This file will take precedence over system environment variables and is useful for testing and debugging. The file is automatically ignored by git. See `supervisor-env.txt.example` for a template.<br/>

## Site configuration

Copy `site.ini.example` to `site.ini` in the project root and replace the
fictional values with your installation's settings. `site.ini` is ignored by
git; do not put credentials in it. Configure only the integrations you use.
Each integration has a section such as `[blink]` and one or more sections such
as `[blink.zone.0]`. Each zone requires a `zone_name` and may have its own
`zip_code` for weather data. A `zip_code` in the integration section is an
optional fallback for zones without one. ZIP codes are five digits.
`host_name`, `ip_address`, and `serial_number`
are optional zone fields except that 3M50 needs a host or IP and Kumo Local
needs an IP. For SHT31, `ip_address` takes precedence over the existing
`SHT31_REMOTE_IP_ADDRESS_<zone>` environment variable; zone 99 is reserved
for the test sensor.
Missing or invalid settings are reported when the integration is selected.
The emulator works without a `site.ini`; add an `[emulator]` section and
zone sections if you also want to configure its zones or weather ZIP codes.
Restart the application after changing `site.ini`.

The optional `[temperature_policy]` section controls the global heat and cool
warning thresholds. Nest, KumoCloud and Kumo Local accept
`max_heat_setpoint` and `min_cool_setpoint` in their integration sections or
individual zone sections; a zone value takes precedence. Nest also accepts
`safety_heat_temperature` and `safety_cool_temperature` at either level.
Temperatures are in °F, and the Nest safety values are reported fallbacks,
not settings read from or written to the Nest API. Control values must be
whole degrees: heat 50–85, cool 60–89, Nest safety heat 40–60 and Nest safety
cool 70–89. Effective heat values must not exceed the corresponding cool
values. Warning thresholds may be fractional.

The `[sht31]` section can configure the sensor server's I²C bus and address,
GPIO pins, port and protocol. Each `[sht31.zone.NUMBER]` can independently
specify the remote server's `port` and `protocol`. See `site.ini.example`.
For HTTPS, use matching client and server protocols and provide a trusted
certificate matching the address used by the client. Configure `server_cert`
and `server_key` in `[sht31]`; a zone may specify `ca_bundle` for a private
CA. Paths are relative to `site.ini`. The automatically generated localhost
certificate is not suitable for remote clients.
The `[sht31]` section can also enable a No-IP executable for the desktop
autostart launcher; it is disabled by default. If upgrading an existing
`site.ini`, move `noip_enabled` and `noip_command` from `[raspberry_pi]` into
`[sht31]` and remove the old section.

KumoCloud discovers zone numbers from the API at runtime, so their order can
change. Zone metadata follows the matching name during discovery. Existing
instances remain bound to their discovered zone name; if it disappears or
is renamed, discovery fails rather than selecting another zone. All-zone
reports retain the names from their first successful discovery even if
the API changes order during the report. Listing available KumoCloud zones
discovers them if necessary, then uses the most recent discovery snapshot.
Existing
`kumolocal.ini` users should migrate zone names and IP addresses into
`site.ini`. For Docker, mount the file read-only at `/usr/src/app/site.ini`,
for example `-v "$PWD/site.ini:/usr/src/app/site.ini:ro"`.

# Source Code Information:
## supervise.py:
This is the main entry point script.<br/>
runtime parameters can be specified to override defaults either via single dash named parameters or values in order:<br/>
* '-h'= help screen
* argv[1] or '-t'= thermostat type (default: "emulator").
* argv[2] or '-z'= configured zone number. KumoCloud zone numbers are
  dynamically assigned from the API response.
* argv[3] or '-p'= poll time in seconds (default is thermostat-specific)
* argv[4] or '-c'= re-connect time in seconds (default is thermostat-specific)
* argv[5] or '-d'= tolerance from setpoint allowed in °F (default is 2°F)
* argv[6] or '-m'= target thermostat mode (e.g. OFF_MODE, COOL_MODE, HEAT_MODE, DRY_MODE, etc.), not yet fully functional.
* argv[7] or '-n'= number of measurements (default is infinity).<br/><br/>
command line usage (unnamed):  "*python -m src.supervise \<thermostat type\> \<zone\> \<poll time\> \<connection time\> \<tolerance\> \<target mode\> \<measurements\>*".<br/>
command line usage (named):  "*python -m src.supervise -t \<thermostat type\> -z \<zone\> -p \<poll time\> -c \<connection time\> -d \<tolerance\> -m \<target mode\> -n \<measurements\>*"

## site_supervise.py:
This module provides site-level orchestration for monitoring multiple thermostats simultaneously.<br/>
Supports concurrent supervision with multi-threading, per-thermostat configuration, and selective thermostat inclusion/exclusion.<br/>
See [Site Supervise Documentation](docs/SITE_SUPERVISE.md) for detailed configuration and usage information.<br/>
Command-line options:
* '-h' or '--help': Display help screen with all options
* '-c' or '--config': Path to site configuration JSON file (default: uses built-in config)
* '-n' or '--measurements': Number of measurements per thermostat (overrides config)
* '--threading': Enable multi-threading for parallel supervision (default)
* '--no-threading': Disable multi-threading (run sequentially for debugging)
* '-v' or '--verbose': Enable verbose logging (default)
* '-q' or '--quiet': Disable verbose logging
* '--display-zones': Display all zones and exit (no supervision)
* '--display-temps': Display current temperatures and exit (no supervision)<br/><br/>
command line usage: "*python -m src.site_supervise [options]*"<br/>
Examples:
* Use default configuration: "*python -m src.site_supervise*"
* Use custom config file: "*python -m src.site_supervise -c mysite.json*"
* Override measurement count: "*python -m src.site_supervise -n 10*"
* Display zones only: "*python -m src.site_supervise --display-zones*"
* Disable threading: "*python -m src.site_supervise --no-threading*"
  
## supervisor_flask_server.py:
This module will render supervise.py output on an HTML page using Flask.<br/>
Same runtime parameters as supervise.py can be specified to override defaults:<br/>
Port is currently hard-coded to 5001, access at server's local IP address<br/><br/>
command line usage:  "*python -m src.supervisor_flask_server \<runtime parameters\>*"

## emulator.py:
Script will run an emulator with fabribated thermostat meta data.<br/><br/>
command line usage:  "*python -m src.emulator \<thermostat type\> \<zone\>*"

## honeywell.py:
Script will logon to TCC web site and query thermostat meta data.<br/>
Default poll time is currently set to 3 minutes, longer poll times experience connection errors, shorter poll times are impractical based on emperical data.<br/><br/>
command line usage:  "*python -m src.honeywell \<thermostat type\> \<zone\>*"

## mmm50.py:
Script will connect to a 3m50 thermostat using the host or IP in `site.ini`.<br/>
Default poll time is currently set to 10 minutes.<br/><br/>
command line usage:  "*python -m src.mmm \<thermostat type\> \<zone\>*"

## sht31.py:
Script will connect to sht31 thermometer at URL specified (can be local IP or remote URL).<br/>
Default poll time is currently set to 1 minute.<br/><br/>
command line usage:  "*python -m src.sht31 \<thermostat type\> \<zone\>*"

## sht31_flask_server.py:
This module will render sht31 sensor output on an HTML page using Flask.<br/>
Port is currently hard-coded to 5000.<br/>
Production data is at /data, subfolders provide additional commands:<br/>
* /data: production data
* /unit: unit test (fabricated) data
* /diag: fault register data
* /clear_diag: clear the fault register
* /enable_heater: enable the internal heater
* /disable_heater: disable the internal heater
* /soft_reset: perform soft reset
* /reset: perform hard reset
* /i2c_recovery: perform clock reset to unlock a stuck i2c bus
* /i2c_detect: detect i2c device on either bus
* /i2c_detect_0: detect i2c device on bus 0
* /i2c_detect_1: detect i2c device on bus 1
* /i2c_logic_levels: read current logic levels of i2c SDA and SCL pins
* /i2c_bus_health: comprehensive i2c bus health check with diagnostics
* /print_block_list: print out the ip ban block list
* /clear_block_list: clear the ip ban block list<br/>

### server command line usage:<br/>
"*python -m src.sht31_flask_server \<debug\>*"<br/>
argv[1] = debug (bool): True to enable Flask debug mode, False is default.<br/>

### client URL usage:<br/>
production: "*\<ip\>:\<port\>/data?measurements=\<measurements\>*"<br/>
unit test: "*\<ip\>:\<port\>/unit?measurements=\<measurements\>&seed=\<seed\>*"<br/>
diag: "*\<ip\>:\<port\>/diag*"<br/>
measurements=number of measurements to average (default=10)<br/>
seed=seed value for fabricated data in unit test mode (default=0x7F)<br/>

## kumocloud.py:
Script will connect to Mitsubishi ductless thermostat through the new KumoCloud v3 API.<br/>
Default poll time is currently set to 18 seconds.<br/>
Zone assignments are dynamically discovered from the v3 API and can vary between installations.<br/>
Uses the same login credentials as legacy kumocloud but provides improved functionality and dynamic zone management.<br/><br/>
command line usage:  "*python -m src.kumocloud \<thermostat type\> \<zone\>*"

## kumolocal.py:
Script will connect to Mitsubishi ductless thermostat through kumocloud account and local network.<br/>
Default poll time is currently set to 10 minutes.<br/>
Zone number refers to the thermostat order in kumocloud, 0=first thermostat data returned, 1=second thermostat, etc.<br/>
Local (LAN) control additionally requires a per-device 'password' and 'cryptoSerial' from the cloud, which kumocloud does not need.
Since ~2026-08 the KumoCloud v3 API has stopped returning these for many accounts (see https://github.com/dlarrick/pykumo/issues/78), so kumolocal falls back to the legacy v2 API and then to a credential cache at './data/kumolocal_credential_cache.json' (written with owner-only permissions, gitignored).
Once cached, these credentials keep local control working even if the cloud stops publishing them; if none are available, use kumocloud instead.<br/><br/>
command line usage:  "*python -m src.kumolocal \<thermostat type\> \<zone\>*"

## blink.py:
Script will connect to Blink camera through Blink account.<br/>
Default poll time is currently set to 10 minutes.<br/>
Zone number refers to the thermostat order in Blink server, 0=first thermostat data returned, 1=second thermostat, etc.<br/><br/>
command line usage:  "*python -m src.blink \<thermostat type\> \<zone\>*"
Blink setup reference: [docs/blink-user.md](docs/blink-user.md)

## nest.py:
Script will connect to nest thermostats through Google Device Access console account.<br/>
Follow instructions in this repo to setup Google Device Access registration and Google Cloud OAuth account: https://github.com/axlan/python-nest/.<br/>
Default poll time is currently set to 10 minutes.<br/>
Zone number refers to the thermostat order in nest server, 0=first thermostat data returned, 1=second thermostat, etc.<br/><br/>
command line usage:  "*python -m src.nest \<thermostat type\> \<zone\>*"

## Supervisor API required methods:<br/>
**For complete API documentation, see: [Thermostat Classes API](api/thermostat_classes.rst) and [Zone Classes API](api/zone_classes.rst)**<br/><br/>

**Thermostat class:**<br/>
* print_all_thermostat_metadata(): Print all thermostat meta data.
* get_target_zone_id(): Return the target zone ID.

**Zone class:**<br/>
* get_current_mode(): Determine whether thermostat is following schedule or if it has been deviated from schedule.
* report_heating_parameters(): Display critical thermostat settings and reading to the screen.
* get_schedule_heat_sp(): Retrieve the scheduled heat setpoint.
* set_heat_setpoint():  Sets a new heat setpoint.
* get_schedule_cool_sp(): Retrieve the scheduled cool setpoint.
* set_cool_setpoint():  Set a new cool setpoint.
* refresh_zone_info():  Refresh the zone_info attribute.

# API Documentation

Comprehensive API documentation is automatically generated and available through GitHub Pages:

**Main Documentation:** [ThermostatSupervisor API Documentation](https://cjkrolak.github.io/ThermostatSupervisor/)

**Specific API References:**
- **[API Overview](api/overview.rst)** - Core API structure and supported thermostats
- **[Thermostat API Module](api/thermostat_api.rst)** - Main API module and configuration
- **[Thermostat Classes](api/thermostat_classes.rst)** - Required thermostat class methods
- **[Zone Classes](api/zone_classes.rst)** - Required zone class methods and functionality

The documentation includes:
- Complete API reference for all modules
- Required and optional method specifications
- Examples and usage patterns
- Supported thermostat types and configurations
- Environment variable requirements
