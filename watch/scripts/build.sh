#!/usr/bin/env bash
# Build the watch app. Gradle runs inside a hard memory cap with swap forbidden, so a build never
# takes the box down.
# Usage: scripts/build.sh [debug|release] [gradle args...]
set -euo pipefail
cd "$(dirname "$0")/.."
export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-21-openjdk}"
export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"

variant=debug
case "${1:-}" in debug|release) variant="$1"; shift ;; esac
task=:wear:assembleDebug
[ "$variant" = release ] && task=:wear:assembleRelease

MIN_FREE_MB=3000
avail=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
if (( avail < MIN_FREE_MB )); then
  echo "build.sh: only ${avail} MB available (< ${MIN_FREE_MB} MB). Close something first." >&2
  exit 1
fi

cap=(systemd-run --user --scope -q -p MemoryMax="${DIABLO_BUILD_MEM:-3500}M" -p MemorySwapMax=0 -p CPUQuota=400%)
[ -n "${GITHUB_ACTIONS:-}" ] && cap=()
exec "${cap[@]}" ./gradlew --no-daemon --console=plain "$task" "$@"
