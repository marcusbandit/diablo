#!/usr/bin/env bash
# Start ios-build/Diablo.app in the iOS simulator, pair it with a fake hub and take a picture of
# each main screen into app/captures/ios/. Needs a Mac with Xcode, uv and Maestro.
# Usage: scripts/ios-shots.sh ["iPhone 17"]
set -euo pipefail
cd "$(dirname "$0")/.."
want="${1:-iPhone}"
port=8799
token=fake-hub-master-token-0123456789abcdef
shots="$PWD/captures/ios"
rm -rf "$shots"; mkdir -p "$shots"

id=$(xcrun simctl list devices available -j | python3 -c '
import json, sys
want = sys.argv[1]
found = [d for runtime, devices in sorted(json.load(sys.stdin)["devices"].items()) if "iOS" in runtime for d in devices if d["name"].startswith(want)]
print(found[-1]["udid"] if found else "")' "$want")
[ -n "$id" ] || { echo "ios-shots.sh: no simulator called $want" >&2; exit 1; }
xcrun simctl boot "$id" 2>/dev/null || true
xcrun simctl bootstatus "$id" -b >/dev/null
# A new simulator spends its first minutes setting itself up, and a tap takes half a minute meanwhile.
for _ in $(seq 48); do
  load=$(sysctl -n vm.loadavg | awk '{print int($2)}')
  [ "$load" -lt "$(( $(sysctl -n hw.ncpu) * 2 ))" ] && break
  sleep 5
done
echo "$(date +%T) the simulator is up, load $load"
xcrun simctl status_bar "$id" override --time 9:41 --batteryState charged --batteryLevel 100 || true
xcrun simctl install "$id" ios-build/Diablo.app

(cd .. && exec uv run -q --python 3.12 --no-project --with-requirements requirements.txt web/dev/fakehub.py --port "$port" --pace 0.3) > "$shots/hub.log" 2>&1 &
hub=$!
trap 'kill $hub 2>/dev/null || true' EXIT
for _ in $(seq 90); do curl -sf "http://127.0.0.1:$port/v1/health" >/dev/null && break; sleep 1; done
code=$(curl -sf -X POST -H "X-Diablo-Token: $token" "http://127.0.0.1:$port/v1/pair/code" | python3 -c 'import json, sys; print(json.load(sys.stdin)["code"])')

echo "$(date +%T) the hub is up"

cd "$shots"
maestro --device "$id" test -e LINK="diablo-next://pair?host=http://127.0.0.1:$port&code=$code" --debug-output "$shots/debug" --flatten-debug-output ../../ios-test/main.yaml
