#!/usr/bin/env bash
# Render the meal card in a Broadway display and screenshot it headless, so nothing lands on the real desktop.
# usage: scripts/shot.sh NAME [card args...]
set -u
cd "$(dirname "$0")/.."
mkdir -p captures
name=$1; shift
display=${MEALCARD_BROADWAY:-7}
port=$((8080 + display))
export SHOT_SIZE=${SHOT_SIZE:-1600,1000}
pgrep -f "gtk4-broadwayd :$display\$" >/dev/null || { gtk4-broadwayd ":$display" >"/tmp/mealcard-broadway-$display.log" 2>&1 & sleep 0.5; }
env -u WAYLAND_DISPLAY GDK_BACKEND=broadway BROADWAY_DISPLAY=":$display" \
    ./mealcard card --close-after 15 --arm-delay 0 "$@" >/dev/null 2>"captures/$name.log" &
ui=$!
sleep "${SHOT_WAIT:-1.5}"
timeout 25 google-chrome-stable --headless=new --disable-gpu --hide-scrollbars --window-size="$SHOT_SIZE" \
    --virtual-time-budget=4000 --screenshot="captures/$name.png" "http://127.0.0.1:$port/" >/dev/null 2>&1
kill "$ui" 2>/dev/null
wait "$ui" 2>/dev/null
file "captures/$name.png"
