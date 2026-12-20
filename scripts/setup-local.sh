#!/usr/bin/env bash
# Kept for the docs that point here: runs `diablo setup`, the setup wizard (docs/setup.md).
# Usage: scripts/setup-local.sh [step ...] [--yes] [--dry-run] [--answers FILE]
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m deploy.setup "$@"
