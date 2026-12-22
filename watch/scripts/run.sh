#!/usr/bin/env bash
# Build, install and launch the watch app on the emulator or the watch (scripts/device.sh picks).
# Usage: scripts/run.sh [debug|release] [--no-build]
set -euo pipefail
cd "$(dirname "$0")/.."
app_id() {
  local file="${DIABLO_LOCAL_ENV:-${XDG_CONFIG_HOME:-$HOME/.config}/diablo/local.env}"
  [ -f "$file" ] || return 0
  sed -n 's/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}DIABLO_APP_ID=//p' "$file" | tail -n 1 | tr -d "\"'"
}
PKG="${DIABLO_APP_ID:-$(app_id)}"
PKG="${PKG:-com.marcusrosado.diablo.next}"
ACT=com.marcusrosado.diablo.watch.MainActivity

variant=debug
build=1
for arg in "$@"; do
  case "$arg" in
    debug|release) variant="$arg" ;;
    --no-build) build=0 ;;
  esac
done

serial="$(scripts/device.sh)"
until [ "$(adb -s "$serial" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ]; do
  sleep 2
done
[ "$build" = 1 ] && scripts/build.sh "$variant"
apk="wear/build/outputs/apk/$variant/wear-$variant.apk"
adb -s "$serial" install -r "$apk"
adb -s "$serial" shell am start -W -n "$PKG/$ACT"
