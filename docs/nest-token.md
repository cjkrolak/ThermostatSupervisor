# Nest OAuth Token Generation

ThermostatSupervisor uses the `python-google-nest` package to access Nest
thermostats via the Google Device Access (SDM) API. This requires OAuth tokens
that are stored locally in a token cache file.

This guide explains how to generate the initial token cache (first-time
authorization) and where/how to store it so the supervisor can run unattended.

## What Gets Stored Where

ThermostatSupervisor's Nest integration uses these local files by default:

- `token_cache.json`: OAuth token cache (access + refresh token metadata)
- `credentials.json` (optional): OAuth client credentials. This file must use
  the following schema (note the non-standard `dac_project_id` field required
  by ThermostatSupervisor in addition to the standard Google fields):

  ```json
  {
    "web": {
      "client_id": "<your-oauth-client-id>",
      "client_secret": "<your-oauth-client-secret>",
      "dac_project_id": "<your-device-access-project-id>"
    }
  }
  ```

  This is **not** the unmodified file downloaded from the Google Cloud Console —
  you must add the `dac_project_id` key manually.

By default these paths are relative to the working directory where you start
the process:

- `token_cache.json` location is `./token_cache.json` (from `src/nest_config.py`)
- `credentials.json` location is `./credentials.json` (from `src/nest_config.py`)

Both files contain secrets and must not be committed to git. This repository's
`.gitignore` ignores `*.json` and `site.ini`.

## Prerequisites

- A Google Device Access project (Device Access Console) with SDM API access
- A Google Cloud OAuth client (Web application) with a valid redirect URI
- The following values available:
  - `GCLOUD_CLIENT_ID`
  - `GCLOUD_CLIENT_SECRET`
  - `DAC_PROJECT_ID`

Provide these values in `[credentials]` in `site.ini`, as environment
variables, or via the legacy optional `credentials.json` file.

## Option A: Interactive First-Run Authorization (Recommended)

This is the simplest way to generate a fresh `token_cache.json`.

1. Set the required Nest credentials in `site.ini`:

   ```ini
   [credentials]
   GCLOUD_CLIENT_ID = ...
   GCLOUD_CLIENT_SECRET = ...
   DAC_PROJECT_ID = ...
   ```

2. Run the Nest module from the repository root:

   ```bash
   cd /path/to/ThermostatSupervisor
   python -m src.nest nest 0
   ```

3. When prompted, open the printed authorization URL in a browser, complete
   the Google consent flow, then paste the full callback URL back into the
   terminal.

4. Verify that `token_cache.json` was created in the current directory:

   ```bash
   ls -l token_cache.json
   ```

After this, normal supervisor runs should not prompt again unless your refresh
token is revoked or the cache file is deleted.

## Option B: Seed the Token Cache from Configuration

If you already have valid OAuth tokens (for example from a previous install),
ThermostatSupervisor can create `token_cache.json` automatically on startup.

1. Provide the tokens in the `[credentials]` section of `site.ini`:

   ```ini
   NEST_ACCESS_TOKEN = <access_token>
   NEST_REFRESH_TOKEN = <refresh_token>
   NEST_TOKEN_EXPIRES_IN = 3600
   ```

2. Start the Nest module or the supervisor. If `token_cache.json` does not
   exist yet, it is created from these values on the first run.

## Storing Tokens for Long-Running Use

### Local development

Store credentials and optional initial tokens in `[credentials]` in `site.ini`.
The INI takes precedence over the deprecated `supervisor-env.txt` and process
environment. `credentials.json` remains available for existing installations.

### Production deployments

- Store `token_cache.json` somewhere persistent and readable by the service.
- Restrict permissions (example for Linux):

  ```bash
  chmod 600 token_cache.json
  ```

- If you run from a different working directory (systemd, Docker, etc.),
  ensure the process working directory matches where `token_cache.json` lives,
  or adjust the path in `src/nest_config.py` to a location under your config
  directory.

## Troubleshooting

- If you are repeatedly prompted to authorize:
  - Confirm `token_cache.json` exists where you start the process.
  - Confirm the OAuth client redirect URI matches the callback URL you paste.
- If the refresh token has expired or was revoked (the token refresh fails
  with `invalid_grant`), the Nest module prints the authorization URL and
  prompts for the callback URL, the same as Option A step 3. Run it from an
  interactive terminal (for example `python -m src.nest nest 0`) to complete
  the prompt; the new token is saved to `token_cache.json`. Deleting
  `token_cache.json` and rerunning Option A also works.
