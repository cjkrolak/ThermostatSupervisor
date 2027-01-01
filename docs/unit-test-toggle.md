# Unit Test Action Toggle

This repository supports two unit testing methods:
1. **Azure Pipelines**
2. **GitHub Actions** (native GitHub resources)

The owner can choose the method for trusted runs. Fork and Dependabot pull
requests always use secret-free GitHub tests when relevant files change.

## Toggle Configuration

### Enable GitHub Actions Unit Tests

1. Go to your repository settings
2. Navigate to **Secrets and variables** → **Actions** → **Variables**
3. Add a new repository variable:
   - **Name**: `USE_GITHUB_UNIT_TESTS`
   - **Value**: `true`

When this variable is set to `true`, the GitHub Actions workflow will run unit tests.

### Enable Azure DevOps (ADO) Unit Tests

1. Go to your repository settings
2. Navigate to **Secrets and variables** → **Actions** → **Variables**
3. Add a new repository variable:
   - **Name**: `USE_ADO_UNIT_TESTS`
   - **Value**: `true`
4. Navigate to **Secrets and variables** → **Actions** → **Secrets**
5. Add a new secret:
   - **Name**: `AZURE_DEVOPS_PAT`
   - **Value**: Azure DevOps Personal Access Token with 'Build (Read &
     Execute)' scope

When this variable is set to `true`, the ADO trigger workflow will start the
Azure DevOps pipeline.

### Disable a Unit Test Workflow

Set its variable to `false`. For trusted runs, an unset or empty
`USE_GITHUB_UNIT_TESTS` defaults to `true`; set it to `false` when using
Azure instead. `USE_ADO_UNIT_TESTS` must be explicitly set to `true` or
`false`. Invalid values fail the toggle check.

When both variables are `false`, no unit tests run automatically for trusted
pull requests.

Fork pull requests can run GitHub unit tests without repository secrets.
Coverage artifacts are uploaded, but the secret-backed gist and SonarQube
dispatch are skipped. The gist API requires a personal access token; the
repository's GitHub Actions token cannot create gists.

Azure DevOps requires its own `AZURE_DEVOPS_PAT`, which GitHub does not expose
to fork or Dependabot pull requests. If Azure tests are enabled and this
secret is unavailable, the trigger fails rather than reporting a successful
test run. A maintainer must arrange a trusted validation run.

## Unit Test Workflows

### GitHub Actions Workflow
- **File**: `.github/workflows/github-unit-tests.yml`
- **Trigger**: Pull requests to `develop` that change relevant files. Fork and
  Dependabot PRs always run; trusted PRs respect `USE_GITHUB_UNIT_TESTS`.
- **Features**:
  - Python 3.13 testing
  - Flake8 linting
  - Unit test execution with coverage
  - Coverage artifact upload
  - SonarQube integration
  - Environment variable support for integration tests

### Azure DevOps Pipeline Trigger Workflow
- **File**: `.github/workflows/trigger-ado-tests.yml`
- **Trigger**: Pull requests to `develop` branch (checks
  `USE_ADO_UNIT_TESTS` variable)
- **Purpose**: Checks if ADO tests should run BEFORE starting the ADO
  pipeline, preventing account limit failures
- **Features**:
  - Checks `USE_ADO_UNIT_TESTS` repository variable
  - Triggers ADO pipeline via Azure DevOps API if enabled
  - Prevents ADO pipeline from auto-starting and failing due to account
    limits

### Azure DevOps Pipeline
- **File**: `.github/azure-pipelines.yml`
- **Trigger**: Triggered by `.github/workflows/trigger-ado-tests.yml` when
  `USE_ADO_UNIT_TESTS=true`
- **Features**:
  - Python 3.13 testing
  - Flake8 linting
  - Unit test execution with coverage
  - Coverage reporting
  - SonarQube integration
  - Environment variable support for integration tests

## Environment Variables

Both workflows support the same environment variables for integration tests:
- `GMAIL_USERNAME`
- `GMAIL_PASSWORD`
- `TCC_USERNAME`
- `TCC_PASSWORD`
- `KUMO_USERNAME`
- `KUMO_PASSWORD`
- `BLINK_USERNAME`
- `BLINK_PASSWORD`
- `BLINK_2FA`
- `GCLOUD_CLIENT_ID`
- `GCLOUD_CLIENT_SECRET`
- `DAC_PROJECT_ID`
- `NEST_ACCESS_TOKEN`
- `NEST_REFRESH_TOKEN`
- `NEST_TOKEN_EXPIRES_IN`

Site-specific device names and network settings are provided through the
untracked `site.ini` file, not environment variables.

### Configure integration test suites

The `[tests]` section of `site.ini` controls the general integration suites:

| Setting | Default |
| --- | --- |
| `ENABLE_FUNCTIONAL_INTEGRATION_TESTS` | `true` |
| `ENABLE_PERFORMANCE_INTEGRATION_TESTS` | `false` |
| `ENABLE_SUPERVISE_INTEGRATION_TESTS` | `true` |
| `ENABLE_FLASK_INTEGRATION_TESTS` | `true` |

These settings are read when the tests are imported. Values in `site.ini`
take precedence over environment variables; absent values use the defaults
above. Physical endpoint tests still require their separate opt-ins below.

### Opt in to physical endpoint tests

The regular unit tests and emulator integration tests run without physical
devices. Tests that connect to a thermostat, sensor, or camera are disabled
unless the matching `ENABLE_*_TESTS` setting is explicitly set to `true`.
These settings are independent; enabling one does not enable the others.

| Endpoint | Enable setting |
| --- | --- |
| Honeywell | `ENABLE_HONEYWELL_TESTS` |
| KumoCloud | `ENABLE_KUMOCLOUD_TESTS` |
| Kumo Local | `ENABLE_KUMOLOCAL_TESTS` |
| 3M50 | `ENABLE_MMM_TESTS` |
| SHT31 | `ENABLE_SHT31_TESTS` |
| Blink | `ENABLE_BLINK_TESTS` |
| Nest | `ENABLE_NEST_TESTS` |

Configure each endpoint before enabling its tests:

- Honeywell requires `TCC_USERNAME` and `TCC_PASSWORD`.
- KumoCloud and Kumo Local require `KUMO_USERNAME` and `KUMO_PASSWORD`.
  Device names and network addresses are configured in `site.ini`.
- 3M50 devices must be reachable and configured in `site.ini`.
- SHT31 device addresses and ports are configured in `site.ini`.
- Blink requires `BLINK_USERNAME`, `BLINK_PASSWORD`, and `BLINK_2FA` when
  two-factor authentication is enabled.
- Nest requires the credential and token variables listed above.

For local runs, add each `ENABLE_*_TESTS` setting and credentials to its
matching integration section in `site.ini` (for example, `[honeywell]`), or
export them as environment variables.

For example, run `export ENABLE_HONEYWELL_TESTS=true`,
`export TCC_USERNAME=your_tcc_username`, and
`export TCC_PASSWORD=your_tcc_password` before running the Honeywell tests.

Then run the matching integration module, for example:

```bash
python -m unittest tests.test_honeywell_integration -v
```

`site.ini.example` lists configuration keys. The INI file takes precedence
over shell environment variables, so remove or update local settings if they
override values supplied by CI.

For GitHub Actions, create a repository **variable** for each endpoint you
want to test and set its value to `true`. These are separate from the
credential **secrets**. For Azure DevOps, create pipeline variables with the
same `ENABLE_*_TESTS` names and set their values to `true`; store credentials
as secret variables. Leave a setting unset or set it to `false` to keep that
endpoint's tests disabled.

Only enable physical tests when the required credentials and endpoint
configuration are available and the devices are under your control. These
tests make live requests and may change device state. Emulator tests remain
enabled independently of these settings.

## Testing Locally

To run unit tests locally:

```bash
# Install dependencies
pip install -r requirements.txt

# Run linting
flake8 --config=setup.cfg .

# Run unit tests with coverage
python -m tests.unit_test_coverage
```

## Verification

To verify which testing method is active:

1. Create a pull request to the `develop` branch
2. Check the workflow runs:
   - Fork and Dependabot PRs run GitHub tests regardless of the toggles.
   - Trusted PRs run GitHub tests if `USE_GITHUB_UNIT_TESTS` is `true` or
     unset, and trigger Azure if `USE_ADO_UNIT_TESTS=true`.
   - For trusted PRs, setting both to `false` disables both workflows.
   - Invalid toggle values, or a missing Azure toggle, fail their checks.

Configure only one method for trusted PRs to avoid duplicate runs.

## Benefits of ADO Trigger Workflow

The new `.github/workflows/trigger-ado-tests.yml` workflow solves a critical
issue where the Azure Pipelines action could start and fail before the
`USE_ADO_UNIT_TESTS` environment variable could be checked. This happened
when ADO account limits were reached. By checking the variable in a GitHub
Action FIRST, we prevent unnecessary ADO pipeline starts and potential
failures.