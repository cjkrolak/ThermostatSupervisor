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
1. Honeywell thermostat through TCC web site (configure credentials in
   `[honeywell]` or the process environment).
2. 3M50 thermostat on local net (user must provide local IP address of each 3m50 thermostat zone).
3. SHT31 temperature sensor locally or remotely (configure device addresses
   in `site.ini` and set up firewall port routing if remote).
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
```bash
docker run --rm -it \
  --mount type=bind,src="$PWD/site.ini",dst=/usr/src/app/site.ini,readonly \
  'username'/src:'tag' src.supervise -t emulator -z 0 -n 4
```
* '--rm' removes the docker container when done<br/>
* '-it' runs in interactive mode so that output is displayed in the console<br/>
* '--mount' provides the configuration at runtime without baking secrets into the image<br/>
* Hardware access may require additional device permissions.<br/>
* 'username' is your DockerHub username<br/>
* 'tag' is the Docker image tag (e.g. 'develop', 'main', etc.)<br/>
* 'module' is the module to run, (e.g. 'supervise', 'honeywell', 'kumocloud', etc.).<br/>
* 'runtime parameters' are supervise runtime parameters as specified below.<br/>

**Note:** Configure the container's local time with `[deployment] timezone`
in `site.ini` as described below.

## GitHub repository environment variables required for docker image build (settings / secrets):
* 'DOCKER_USERNAME' is your DockerHub username<br/>
* 'DOCKER_PASSWORD' is your DockerHub password<br/>

# Execution Information:
## debug / diagnostics:
1. The `data/` folder, relative to the process working directory, contains
   application logs, including integrated pyhtcc logs in `honeywell_log.txt`.
2. Retry and error summaries show the absolute path to `data/stdout_capture.txt`,
   which contains the full sanitized messages and tracebacks captured in
   dual-stream mode. On the next write after more than 24 hours without updates,
   the capture file is rotated; application logs rotate when they exceed 1 MiB.

## Configuration keys:<br/>
Set credentials in the matching integration section of `site.ini`. For example,
Gmail credentials go in `[email]`, Honeywell credentials in `[honeywell]`,
Kumo credentials in `[kumocloud]` or `[kumolocal]`, Blink credentials in
`[blink]`, and Nest credentials in `[nest]`. Environment variables remain
supported as a fallback.<br/>
The legacy `supervisor-env.txt` file is no longer read. When upgrading, manually
move its credentials into the matching sections in `site.ini` (or configure
them as process environment variables).
* All configurations require the GMAIL keys in `[email]`:
  * 'GMAIL_USERNAME': email account to send notifications from (source) and to (destination)
  * 'GMAIL_PASSWORD': password for GMAIL_USERNAME
* Honeywell thermostat requires the 'TCC' keys in `[honeywell]`:
  * 'TCC_USERNAME':  username to Honeywell TCC website
  * 'TCC_PASSWORD':  password for TCC_USERNAME
* SHT31 temp sensor:
  * SHT31 device IP addresses and ports are configured per zone in `site.ini`.
* Mitsubishi ductless requires the 'KUMOCLOUD' keys in `[kumocloud]` or `[kumolocal]`:
  * 'KUMO_USERNAME': username for Kumocloud account
  * 'KUMO_PASSWORD': password for Kumocloud account
* Blink camera temp sensor requires the 'BLINK' keys in `[blink]`:
  * 'BLINK_USERNAME': username for Blink account
  * 'BLINK_PASSWORD': password for Blink account
  * 'BLINK_2FA': 2 factor auth string for Blink account
  * Setup details for credentials, 2FA, zone mapping, and precedence: [Blink User Setup](docs/blink-user.md)
* Nest thermostat requires the 'NEST' keys in `[nest]` or a JSON credentials file:
  * 'GCLOUD_CLIENT_ID': client ID from Google Clout OAuth credentials
  * 'GCLOUD_CLIENT_SECRET': client secret from Google Clout OAuth credentials
  * 'DAC_PROJECT_ID': project ID from the Nest Device access console
  * Optional env vars to automate initial authorization (eliminates manual URL prompt):
    * 'NEST_ACCESS_TOKEN': OAuth access token from previous authorization
    * 'NEST_REFRESH_TOKEN': OAuth refresh token from previous authorization
    * 'NEST_TOKEN_EXPIRES_IN': token expiration time in seconds (optional, defaults to 3600)
* Flask settings belong in `[flask]`; outdoor weather API keys belong in `[weather]`:
  * 'SECRET_KEY': secret key for Flask CSRF protection (optional - auto-generated if not provided)
  * 'OPENWEATHER_API_KEY': OpenWeatherMap API key for outdoor weather data (optional - mock data used if not provided)

## Updating configuration
Edit `site.ini` and restart the application. Values in the relevant section
take precedence over process environment variables. The example configuration
shows each supported key in its section.

# Source Code Information:
## supervise.py:
This is the main entry point script.<br/>
runtime parameters can be specified to override defaults either via single dash named parameters or values in order:<br/>
* '-h'= help screen
* argv[1] or '-t'= Thermostat type, currently support "honeywell", "mmm50", "sht31", "kumocloud", "kumolocal" and "blink".  Default is "honeywell".
* argv[2] or '-z'= zone, currently support:
  * honeywell = zone 0 only
  * 3m50 = zones [0,1] on local net
  * sht31: 0 = local net, 1 = remote URL
* kumocloud, kumolocal: [0,1,2]
  * kumocloud: [0,1,2] (dynamically assigned based on the v3 API response)
  * blink = [0,1,2,3,4,5,6,7,8]
  * emulator = zone 0 only
* argv[3] or '-p'= poll time in seconds (default is thermostat-specific)
* argv[4] or '-c'= re-connect time in seconds (default is thermostat-specific)
* argv[5] or '-d'= tolerance from setpoint allowed in °F (default is 2°F)
* argv[6] or '-m'= target thermostat mode (e.g. OFF_MODE, COOL_MODE, HEAT_MODE, DRY_MODE, etc.), not yet fully functional.
* argv[7] or '-n'= number of measurements (default is infinity).<br/><br/>
command line usage (unnamed):  "*python -m src.supervise \<thermostat type\> \<zone\> \<poll time\> \<connection time\> \<tolerance\> \<target mode\> \<measurements\>*".<br/>
command line usage (named):  "*python -m src.supervise -t \<thermostat type\> -z \<zone\> -p \<poll time\> -c \<connection time\> -d \<tolerance\> -m \<target mode\> -n \<measurements\>*"

The `-f` input file must resolve within the current working directory.

## Site-specific device configuration

Copy `site.ini.example` to `site.ini` and replace its example credentials, zone names,
numbers, ZIP codes, IP addresses, and host names with your own. Keep only the
sections for thermostat integrations you use. The application reports a
specific error when the selected integration's section or required settings
are missing. `site.ini` is ignored by Git; do not commit it. Restrict its
permissions (for example, `chmod 600 site.ini` on Linux).

Set `[deployment] timezone` to an IANA timezone; if omitted, the existing
`TZ` environment or system timezone is used. On Windows, Python cannot apply
this setting process-wide: a warning is emitted and the system timezone is
used instead. Set the Windows system timezone to the desired zone. Set global
scheduled-temperature warning limits in `[temperature_policy]`; integration
sections can override them. Per-zone temperature policies override their
integration defaults.
For SHT31 desktop autostart, `[sht31] noip_enabled = true` starts
`/usr/local/bin/noip2` without sudo; install and configure it separately with
the permissions it requires. The default is `false`.
For Docker, mount the file read-only at `/usr/src/app/site.ini` as shown above.
Ensure it is readable by the container user. For Nest, persist the separately
maintained OAuth token cache as described in [Nest setup](docs/nest-token.md).

## site_supervise.py:
This module provides site-level orchestration for monitoring multiple thermostats simultaneously.<br/>
Supports concurrent supervision with multi-threading, per-thermostat configuration, and selective thermostat inclusion/exclusion.<br/>
See [Site Supervise Documentation](docs/SITE_SUPERVISE.md) for detailed configuration and usage information.<br/>
Command-line options:
* '-h' or '--help': Display help screen with all options
* '-c' or '--config': Path to site configuration JSON file within the current working directory (default: uses built-in config)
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
Script will connect to 3m50 thermostats using host names or IP addresses in `site.ini`.<br/>
Default poll time is currently set to 10 minutes.<br/><br/>
command line usage:  "*python -m src.mmm \<thermostat type\> \<zone\>*"

## sht31.py:
Script will connect to SHT31 devices using IP addresses and ports in `site.ini`.<br/>
Default poll time is currently set to 1 minute.<br/><br/>
command line usage:  "*python -m src.sht31 \<thermostat type\> \<zone\>*"

## sht31_flask_server.py:
On a Raspberry Pi, install the server and its GPIO and I2C drivers with
`python -m pip install '.[sht31]'` from the project directory. For releases
that include this extra, use `python -m pip install 'Thermostatsupervisor[sht31]'`.
The default package installation does not require the Pi drivers.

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

## Fork pull request CI

Fork and Dependabot pull requests run Black in read-only check mode and run the
GitHub unit tests with coverage, even when the repository test toggle is off.
Run `black .` locally and commit formatting changes if the Black check fails.
CodeQL and Dependency Review also run; Dependency Review checks dependency
changes rather than replacing a full Safety scan.

Safety and Azure DevOps require secrets and are skipped for these pull requests.
Tests requiring physical devices or external service credentials are disabled;
maintainers should run those integrations and the Safety scan in a trusted
environment before merging when needed. Never expose repository secrets to
untrusted pull request code.

### Running full CI on a reviewed fork contribution

A repository owner can run the trusted-PR workflows by reviewing the fork
changes, copying them to a branch in this repository, and opening a PR from
that branch to `develop`. For example:

```sh
git fetch origin develop
git switch -c ci-validation/1590 origin/develop
git fetch https://github.com/<contributor>/ThermostatSupervisor.git <branch>
git merge --no-ff FETCH_HEAD
git push origin ci-validation/1590
```

Open a PR from `ci-validation/1590` to `develop` in this repository. Since its
head branch is in the same repository, the trusted-PR workflows can access
configured repository secrets and variables. The GitHub and Azure test toggles
must be enabled, and credentials and integration-test flags must be configured
for the corresponding checks to run; disabled or unconfigured integrations
will still be skipped.

Only do this after reviewing the fork's code and workflow changes. Same-repo
PR workflows can expose configured secrets to the submitted code. Use
least-privilege, temporary credentials where possible, and revoke them after
the run. Do not copy unreviewed code into a trusted branch merely to bypass
fork restrictions.
