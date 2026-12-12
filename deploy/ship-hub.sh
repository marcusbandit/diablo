#!/usr/bin/env bash
# Ships hub/ and the web app from this checkout to the live hub (the hub box in DIABLO_FLEET, or DIABLO_PI).
# Usage: deploy/ship-hub.sh [--dry-run]
# Builds the web app (web/, React) into web/dist here, keeps a dated copy of the
# live hub/ and web/ first (the newest 5 are kept), sends hub/ and web/dist/,
# restarts diablo-hub and waits for /v1/health.
set -euo pipefail
LOCAL_ENV="${DIABLO_LOCAL_ENV:-$HOME/.config/diablo/local.env}"
[[ -f "$LOCAL_ENV" ]] && . "$LOCAL_ENV"
. "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."

HOST=$(diablo_host DIABLO_PI hub)
DEST=diablo-hub
URL=${DIABLO_HUB_URL:-http://$HOST:${DIABLO_HUB_PORT:-8755}}
DRY=()
[[ "${1:-}" == "--dry-run" ]] && DRY=(--dry-run)

deploy/build-web.sh ship-hub

rev=$(git rev-parse --short HEAD)
stamp=$(date +%Y%m%d-%H%M%S)
opts=(-a --delete --exclude __pycache__ --exclude '*.pyc')

if [[ ${#DRY[@]} -eq 0 ]]; then
  ssh "$HOST" "cp -a $DEST/hub $DEST/hub.bak-$stamp && cp -a $DEST/web $DEST/web.bak-$stamp \
    && ls -1d $DEST/hub.bak-2* | sort | head -n -5 | xargs -r rm -rf \
    && ls -1d $DEST/web.bak-2* | sort | head -n -5 | xargs -r rm -rf"
fi
rsync "${opts[@]}" "${DRY[@]}" -i hub/ "$HOST:$DEST/hub/"
# The live web/ is the build alone. Fonts go without --delete, so fonts only the Pi has stay.
rsync "${opts[@]}" "${DRY[@]}" -i --exclude fonts web/dist/ "$HOST:$DEST/web/"
rsync -a "${DRY[@]}" -i web/dist/fonts/ "$HOST:$DEST/web/fonts/"
[[ ${#DRY[@]} -gt 0 ]] && exit 0

ssh "$HOST" "echo $rev > $DEST/hub/REVISION && sudo -n systemctl restart diablo-hub"
for _ in $(seq 1 30); do
  if curl -fsS -m 2 "$URL/v1/health" >/dev/null 2>&1; then
    echo "ship-hub: $rev live on $HOST (backups $DEST/hub.bak-$stamp and web.bak-$stamp)"
    exit 0
  fi
  sleep 1
done
echo "ship-hub: the hub did not answer after the restart; roll back with:" >&2
echo "  ssh $HOST 'rm -rf $DEST/hub $DEST/web && cp -a $DEST/hub.bak-$stamp $DEST/hub && cp -a $DEST/web.bak-$stamp $DEST/web && sudo -n systemctl restart diablo-hub'" >&2
exit 1
