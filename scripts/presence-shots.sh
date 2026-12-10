#!/usr/bin/env bash
# Shoots the orb, its cards and the central card into captures/presence/ (gitignored).
#
# By default offscreen: presence/preview/render.py draws the real components with Qt, no
# compositor and no window, so it works with the screen locked and never lands on a workspace.
#
# --live shoots on the real compositor instead: a throwaway Quickshell instance of this
# checkout's presence/, its own state dir, a fixed cursor and no hub feed, so it never moves the
# real pointer or reads anything real. Needs an unlocked Wayland session with grim.
# Usage: scripts/presence-shots.sh [--live] [scene...]
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "${1:-}" != "--live" ]]; then
  exec python3 presence/preview/render.py captures/presence "$@"
fi
shift

out=captures/presence
mkdir -p "$out"
state=$(mktemp -d)
trap 'kill "${qs_pid:-}" ${ears_pid:-} 2>/dev/null || true; rm -rf "$state"' EXIT
mkdir -p "$state/diablo"

# The focused monitor, in Hyprland's global layout coordinates.
read -r mx my mw mh < <(hyprctl monitors -j | python3 -c 'import json,sys; m=[m for m in json.load(sys.stdin) if m["focused"]][0]; print(m["x"], m["y"], int(m["width"]/m["scale"]), int(m["height"]/m["scale"]))')

card() { # id title big line [video]
  printf '{"id":"%s","kind":"quick","title":"%s","big":"%s","lines":["%s"],"at":%s,"ttl":120}' "$1" "$2" "$3" "$4" "$(date +%s)"
}

reply() { # id persona title line: a reply card headed with who says it
  printf '{"id":"%s","kind":"reply","persona":"%s","title":"%s","big":"","lines":["%s"],"at":%s,"ttl":120}' "$1" "$2" "$3" "$4" "$(date +%s)"
}

spoken() { # id: a voiced reply part way through, saying a link wider than the card at the moment of the shot
  python3 - "$1" <<'PY'
import json, sys, time
now = time.time()
words = [[i * 0.15, (i + 1) * 0.15] for i in range(7)] + [[1.05, 4.5]] + [[4.5 + i * 0.3, 4.8 + i * 0.3] for i in range(4)]
first = "Checking whether the last step went through."
second = "The page is up, and the link example.com/someone/a-rather-long-project-name/pulls/42 is on your clipboard."
said = [{"text": first, "at": now - 3, "words": [[i * 0.3, (i + 1) * 0.3] for i in range(7)]}, {"text": second, "at": now + 0.6, "words": words}]
print(json.dumps({"id": sys.argv[1], "kind": "quick", "title": "Diablo", "big": "", "lines": [first + " " + second], "voiced": True, "said": said, "at": int(now), "ttl": 120}), end="")
PY
}

# name | ears state | cursor x,y within the monitor | cards | panel.json | fake ears scene
SCENES=(
  "orb-listening|listening|900,500|"
  "orb-thinking|thinking|900,500|"
  "orb-speaking|speaking|900,500|"
  "card-below|asleep|900,400|$(card a Weather 7° 'cloudy, feels like 4°')"
  "card-above|asleep|900,$((mh - 90))|$(card a Weather 7° 'cloudy, feels like 4°')"
  "card-right-edge|asleep|$((mw - 40)),500|$(card a 'Next bus' '5 min' 'then 20 min')"
  "two-cards|speaking|900,400|$(card a Weather 7° 'cloudy, feels like 4°'),$(reply b diablo Diablo 'Here is the weather for today, sir.')"
  "card-diablo|speaking|900,400|$(reply a diablo Diablo 'The lights are dimmed in the living room, sir.')"
  "card-milim|speaking|900,400|$(reply a milim Milim 'Done! Your lights are down, now go relax!')"
  "cards-switch|speaking|900,400|$(reply a diablo Diablo 'Your build passed, sir. Shall I merge it?'),$(reply b milim Milim 'I already did! It is merged and shipping now.')"
  "card-long-reply|speaking|900,200|$(reply a diablo Diablo 'Here is how the build cache works, sir. Every crate is compiled once and kept, so the next build in any checkout picks it up instead of starting over. First, the cache sits in its own folder beside the builds and keeps the newest twenty gigabytes. Second, a build that changes only the interface skips the cache entirely and costs nothing. Third, when a build fails the cache is left as it was, so a broken change never poisons it. To see what it holds, run cache stats in the terminal, or open https://example.com/docs/build-cache/what-it-keeps-and-for-how-long-in-every-checkout to read the whole page. That is all there is to it, and it should make every build after the first one a good deal quicker.')"
  "card-captions-link|speaking|900,200|spoken"
  "panel-settings|asleep|900,400||{\"open\":true,\"view\":\"settings\"}|trained"
  "panel-voice|asleep|900,400||{\"open\":true,\"view\":\"settings\",\"page\":\"voice\",\"page_at\":1}|trained"
  "panel-training|listening|900,400||{\"open\":true,\"view\":\"settings\"}|speech"
  "panel-now|asleep|900,400||{\"open\":true,\"view\":\"now\",\"card\":{\"title\":\"Weather\",\"big\":\"7°\",\"lines\":[\"Cloudy, feels like 4°. Rain from 16:00.\",\"Tomorrow 4 to 8 degrees, light rain.\"]}}|trained"
)

want=("$@")
for scene in "${SCENES[@]}"; do
  IFS='|' read -r name mood at cards panel ears <<<"$scene"
  if (( ${#want[@]} )) && [[ ! " ${want[*]} " == *" $name "* ]]; then continue; fi
  printf '{"state":"%s"}' "$mood" > "$state/diablo/ears.json"
  [[ "$cards" == spoken ]] && cards=$(spoken a)
  printf '{"cards":[%s]}' "$cards" > "$state/diablo/presence.json"
  printf '%s' "${panel:-{\"open\":false\}}" > "$state/diablo/panel.json"
  if [[ -n "$ears" ]]; then
    python3 scripts/fakeears.py 18758 "$ears" >/dev/null 2>&1 &
    ears_pid=$!
  fi
  cx=$((mx + ${at%,*})); cy=$((my + ${at#*,}))
  XDG_STATE_HOME="$state" DIABLO_PRESENCE_TEST=1 DIABLO_EARS_URL=http://127.0.0.1:18758 DIABLO_PRESENCE_CURSOR="$cx,$cy" \
    qs -p "$PWD/presence" >"$state/qs.log" 2>&1 &
  qs_pid=$!
  sleep 2.2
  # A box around the cursor down to the monitor's bottom, so a tall card fits; the whole monitor for the central card.
  bx=$(( cx - 380 < mx ? mx : cx - 380 )); by=$(( cy - 300 < my ? my : cy - 300 ))
  bw=760; bh=$((my + mh - by))
  (( bx + bw > mx + mw )) && bx=$((mx + mw - bw))
  if [[ -n "$panel" ]]; then grim -g "$mx,$my ${mw}x$mh" -s 0.5 "$out/$name.png"; else grim -g "$bx,$by ${bw}x$bh" "$out/$name.png"; fi
  kill "$qs_pid" ${ears_pid:-} 2>/dev/null || true
  wait "$qs_pid" ${ears_pid:-} 2>/dev/null || true
  ears_pid=""
  if grep -qiE 'error|cannot|unavailable' "$state/qs.log"; then
    echo "$name: QML problems:" >&2
    grep -iE 'error|cannot|unavailable' "$state/qs.log" | head -5 >&2
  fi
  echo "$out/$name.png"
done
