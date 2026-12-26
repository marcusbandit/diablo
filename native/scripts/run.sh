#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
variant=debug
build=1
for arg in "$@"; do
  case "$arg" in
    debug|release) variant="$arg" ;;
    --no-build) build=0 ;;
    *) echo "run.sh: unknown argument $arg" >&2; exit 1 ;;
  esac
done

if [ -z "${ANDROID_SERIAL:-}" ]; then
  ANDROID_SERIAL="$(adb devices | sed -n 's/^\(emulator-[0-9]*\)[[:space:]]*device$/\1/p' | head -1)"
  [ -n "$ANDROID_SERIAL" ] || { echo "run.sh: no emulator attached. Start one with scripts/emulator.sh, or name a phone in ANDROID_SERIAL" >&2; exit 1; }
fi
export ANDROID_SERIAL
booted() { [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ]; }
for _ in $(seq 1 60); do booted && break; sleep 2; done
booted || { echo "run.sh: the device did not finish booting within two minutes" >&2; exit 1; }

if [ "$build" = 1 ]; then
  if command -v buildq >/dev/null; then buildq --local -- scripts/build.sh "$variant"; else scripts/build.sh "$variant"; fi
fi
apk="app/build/outputs/apk/$variant/app-$variant.apk"
[ -f "$apk" ] || { echo "run.sh: no $apk yet. Build it with: scripts/build.sh $variant" >&2; exit 1; }
adb install -r "$apk"
adb shell am start -W -n com.marcusrosado.diablo.droid/com.marcusrosado.diablo.app.MainActivity
