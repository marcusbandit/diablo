#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-21-openjdk}"
export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"

case "${1:-debug}" in
  debug) shift || true; tasks=(:app:assembleDebug) ;;
  release) shift; tasks=(:app:assembleRelease) ;;
  test) shift; tasks=(:wire:test :core:test :assist:testDebugUnitTest :app:testDebugUnitTest) ;;
  *) tasks=() ;;
esac

avail=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
if (( avail < 3000 )); then
  echo "build.sh: only ${avail} MB available, 3000 needed" >&2
  exit 1
fi

cap=(systemd-run --user --scope -q -p MemoryMax="${DIABLO_BUILD_MEM:-4500}M" -p MemorySwapMax=0 -p CPUQuota=400%)
[ -n "${GITHUB_ACTIONS:-}" ] && cap=()
daemon=(--no-daemon)
[ -n "${DIABLO_BUILD_DAEMON:-}" ] && daemon=()
exec "${cap[@]}" ./gradlew "${daemon[@]}" --console=plain ${tasks[@]+"${tasks[@]}"} "$@"
