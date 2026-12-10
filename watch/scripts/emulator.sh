#!/usr/bin/env bash
# Start the watch emulator, headless, inside a hard memory and CPU cap. One emulator at a time:
# if any emulator is attached already, reuse it instead.
# Usage: scripts/emulator.sh [--window]   (AVD from $DIABLO_WATCH_AVD, default diablo_watch)
set -euo pipefail
SDK="${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}"
export ANDROID_AVD_HOME="${ANDROID_AVD_HOME:-$HOME/.config/.android/avd}"
export ANDROID_SDK_HOME="${ANDROID_SDK_HOME:-$HOME/.config/.android}"
AVD="${DIABLO_WATCH_AVD:-diablo_watch}"

if [ ! -d "$ANDROID_AVD_HOME/$AVD.avd" ]; then
  echo "emulator.sh: no AVD named $AVD. Create it with: scripts/create-avd.sh" >&2
  exit 1
fi

MIN_FREE_MB=4000
avail=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
if (( avail < MIN_FREE_MB )); then
  echo "emulator.sh: only ${avail} MB available (< ${MIN_FREE_MB} MB). Not starting; close something first." >&2
  exit 1
fi
if adb devices 2>/dev/null | grep -q '^emulator-[0-9]*[[:space:]]device$'; then
  echo "emulator.sh: an emulator is already attached; reuse it ($(adb emu avd name 2>/dev/null | head -1 | tr -d '\r'))." >&2
  exit 0
fi

extra=(-no-window)
gpu="swiftshader_indirect"
if [[ "${1:-}" == "--window" ]]; then
  extra=()
  gpu="host"
  shift
fi

exec systemd-run --user --scope -q \
  -p "MemoryMax=${WATCH_EMU_MEM:-4000}M" -p MemorySwapMax=0 -p CPUQuota=400% \
  "$SDK/emulator/emulator" -avd "$AVD" -memory 2048 -no-audio -no-boot-anim -no-snapshot \
    -gpu "$gpu" "${extra[@]}" "$@"
