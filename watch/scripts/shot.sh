#!/usr/bin/env bash
# Screenshot the watch or emulator straight from its framebuffer into captures/.
# Usage: scripts/shot.sh [name]
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p captures
serial="$(scripts/device.sh)"
out="captures/${1:-shot}.png"
adb -s "$serial" exec-out screencap -p > "$out"
if ! file "$out" | grep -q "PNG image"; then
  echo "shot.sh: $out is not a PNG; the screen is probably off." >&2
  exit 1
fi
echo "$out"
