#!/usr/bin/env bash
# Every state of the meal card, rendered headless into captures/: a last meal, nothing logged,
# working, logged, the hub down, and words that became a chat.
set -u
cd "$(dirname "$0")/.."
ago=$(( $(date +%s) - 5 * 3600 - 20 * 60 ))
last="{\"ts\": $ago, \"what\": \"Pasta with pesto\", \"kcal\": 650}"
scripts/shot.sh ask "--last=$last"
scripts/shot.sh never "--last="
scripts/shot.sh working "--last=$last" "--draft=Two eggs on toast and a coffee" --preview working
scripts/shot.sh logged "--last=$last" --preview logged \
    '--logged={"what": "Two eggs on toast and a coffee", "kcal": 410, "today_kcal": 1060}'
scripts/shot.sh down "--last=$last" "--draft=Two eggs on toast and a coffee" --preview down
scripts/shot.sh chat "--last=$last" "--draft=Let's have a chat" --preview chat
