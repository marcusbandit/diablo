#!/usr/bin/env bash
# Start ios-build/Diablo.app in the iOS simulator, pair it with a fake hub and take a picture of
# each main screen into app/captures/ios/. Needs a Mac with Xcode, uv and Maestro.
# Usage: scripts/ios-shots.sh ["iPhone 17"]
set -euo pipefail
cd "$(dirname "$0")/.."
want="${1:-iPhone}"
port=8799
opener_port=8798
token=fake-hub-master-token-0123456789abcdef
shots="$PWD/captures/ios"
rm -rf "$shots"; mkdir -p "$shots"

id=$(xcrun simctl list devices available -j | python3 -c '
import json, sys
want = sys.argv[1]
found = [d for runtime, devices in sorted(json.load(sys.stdin)["devices"].items()) if "iOS" in runtime for d in devices if d["name"].startswith(want)]
print(found[-1]["udid"] if found else "")' "$want")
[ -n "$id" ] || { echo "ios-shots.sh: no simulator called $want" >&2; exit 1; }
# Diablo's links are approved before the simulator starts. Asked about one, it takes a minute or more
# to pass it on after "Open".
xcrun simctl shutdown "$id" 2>/dev/null || true
prefs="$HOME/Library/Developer/CoreSimulator/Devices/$id/data/Library/Preferences"
mkdir -p "$prefs"
for scheme in diablo diablo-next; do
  /usr/libexec/PlistBuddy -c "Add :com.apple.CoreSimulator.CoreSimulatorBridge-->$scheme string com.marcusrosado.diablo.next" "$prefs/com.apple.launchservices.schemeapproval.plist" 2>/dev/null || true
done
xcrun simctl boot "$id" 2>/dev/null || true
xcrun simctl bootstatus "$id" -b >/dev/null
echo "$(date +%T) the simulator is up"
xcrun simctl status_bar "$id" override --time 9:41 --batteryState charged --batteryLevel 100 || true
xcrun simctl install "$id" ios-build/Diablo.app

for taken in "$port" "$opener_port"; do
  if nc -z 127.0.0.1 "$taken" 2>/dev/null; then echo "ios-shots.sh: something already answers on port $taken" >&2; exit 1; fi
done
(cd .. && exec uv run -q --python 3.12 --no-project --with-requirements requirements.txt web/dev/fakehub.py --port "$port" --pace 0.3) > "$shots/hub.log" 2>&1 &
hub=$!
trap 'kill $hub 2>/dev/null || true' EXIT
up=
for _ in $(seq 180); do
  if curl -sf -m 5 "http://127.0.0.1:$port/v1/health" >/dev/null; then up=1; break; fi
  kill -0 "$hub" 2>/dev/null || break
  sleep 1
done
[ -n "$up" ] || { echo "ios-shots.sh: the fake hub did not start" >&2; tail -n 30 "$shots/hub.log" >&2; exit 1; }
echo "$(date +%T) the hub is up"

# A simulator that has just started works for minutes on things of its own. On a small Mac a link then
# takes a minute to open and the hub ten seconds to answer, longer than the app waits (#1120). The
# test starts once both are quick three times in a row, or after seven minutes.
idle=0
quiet() {
  local from=$SECONDS
  xcrun simctl openurl "$id" diablo-next:///needs 2>/dev/null || return 1
  [ $((SECONDS - from)) -le 5 ] || return 1
  curl -sf -m 1 "http://127.0.0.1:$port/v1/health" >/dev/null || return 1
  idle=$(top -l 2 -n 0 -s 2 | awk '/^CPU usage/ { free = $7 } END { print int(free) }')
  [ "$idle" -ge 35 ]
}
calm=0
until=$((SECONDS + 420))
while [ "$calm" -lt 3 ] && [ "$SECONDS" -lt "$until" ]; do
  if quiet; then calm=$((calm + 1)); else calm=0; sleep 5; fi
done
xcrun simctl terminate "$id" com.marcusrosado.diablo.next 2>/dev/null || true
echo "$(date +%T) quiet $calm times in a row, $idle% of the processor free"
code=$(curl -sf -X POST -H "X-Diablo-Token: $token" "http://127.0.0.1:$port/v1/pair/code" | python3 -c 'import json, sys; print(json.load(sys.stdin)["code"])')

python3 ios-test/opener.py "$opener_port" "$id" > "$shots/links.log" 2>&1 &
opener=$!
trap 'kill $hub $opener 2>/dev/null || true' EXIT
sleep 1
kill -0 "$opener" 2>/dev/null || { echo "ios-shots.sh: the link opener did not start" >&2; cat "$shots/links.log" >&2; exit 1; }

cd "$shots"
maestro --device "$id" test -e OPENER="http://127.0.0.1:$opener_port" -e LINK="diablo://pair?host=http://127.0.0.1:$port&code=$code" -e SEEN="diablo://pair.host=http://127.0.0.1:$port&code=$code" --debug-output "$shots/debug" --flatten-debug-output ../../ios-test/main.yaml
