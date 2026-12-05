#!/bin/bash
# Startup script for SHT31 Flask server using Gunicorn
# This script runs the SHT31 Flask server in production mode

# Set script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Set Python path to include the project directory
export PYTHONPATH="${SCRIPT_DIR}:${PYTHONPATH}"

# Change to project directory
cd "${SCRIPT_DIR}"

echo "Starting SHT31 Flask server with Gunicorn..."

# Load the deployment timezone before Gunicorn imports the application.
exec python3 deployment_start.py gunicorn \
    --config gunicorn.sht31.conf.py \
    src.sht31_wsgi:application