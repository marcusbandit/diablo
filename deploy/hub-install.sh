#!/usr/bin/env bash
# Kept for the docs that point here: sets up the hub on the machine it runs on, through the
# setup wizard's hub step (`diablo setup hub`, docs/setup.md). Run it on the hub itself.
# Usage: deploy/hub-install.sh [--yes] [--dry-run] [--answers FILE]
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m deploy.setup hub "$@"
