#!/bin/bash
# SHT31 server maintenance script: update code and install dependencies.
# Run this script manually before restarting the SHT31 server whenever
# you want to pull the latest develop branch or refresh Python dependencies.
# This is intentionally separate from the autostart desktop entry so that
# network or PyPI outages during updates do not prevent the server from
# starting on login.

set -euo pipefail

cd -- "$(dirname -- "$(realpath -- "$0")")"

if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Error: working tree is dirty. Commit or stash changes before updating." >&2
    exit 1
fi
echo "Pulling updates for the current branch..."
git pull --ff-only

echo "Updating autostart desktop entry..."
python3 deployment_start.py --install-desktop

echo "Installing/updating Python dependencies..."
python -m pip install -r requirements.txt -r requirements_sht31.txt

echo "Update complete. Restart the SHT31 server to apply changes."
