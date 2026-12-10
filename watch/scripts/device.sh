#!/usr/bin/env bash
# Prints the adb serial to use: $DIABLO_WATCH_SERIAL, else the one emulator attached, else the
# one watch attached over wireless debugging.
set -euo pipefail
if [ -n "${DIABLO_WATCH_SERIAL:-}" ]; then
  echo "$DIABLO_WATCH_SERIAL"
  exit 0
fi
list="$(adb devices -l | sed -n '2,$p' | grep '[[:space:]]device[[:space:]]' || true)"
emu="$(echo "$list" | awk '/^emulator-/ {print $1; exit}')"
if [ -n "$emu" ]; then
  echo "$emu"
  exit 0
fi
watch="$(echo "$list" | grep -i 'watch' | grep -v '_adb-tls-connect' | awk '{print $1; exit}' || true)"
[ -z "$watch" ] && watch="$(echo "$list" | grep -i 'watch' | awk '{print $1; exit}' || true)"
if [ -z "$watch" ]; then
  echo "device.sh: no emulator or watch attached. Start one with: scripts/emulator.sh" >&2
  exit 1
fi
echo "$watch"
