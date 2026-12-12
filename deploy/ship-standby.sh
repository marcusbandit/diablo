#!/usr/bin/env bash
# Ships hub/ and web/ from this checkout to the standby hub (the standby box in DIABLO_FLEET, or DIABLO_STANDBY).
# Usage: deploy/ship-standby.sh [--dry-run]
# First run also makes the venv, copies the Pi's config.toml with a [standby]
# table added, and installs diablo-standby.service as a user unit.
set -euo pipefail
LOCAL_ENV="${DIABLO_LOCAL_ENV:-$HOME/.config/diablo/local.env}"
[[ -f "$LOCAL_ENV" ]] && . "$LOCAL_ENV"
. "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."

HOST=$(diablo_host DIABLO_STANDBY standby)
PI=$(diablo_host DIABLO_PI hub)
PRIMARY=${DIABLO_HUB_URL:-http://$PI:${DIABLO_HUB_PORT:-8755}}
URL=${DIABLO_STANDBY_URL:-http://$HOST:${DIABLO_HUB_PORT:-8755}}
DEST=diablo-hub
DRY=()
[[ "${1:-}" == "--dry-run" ]] && DRY=(--dry-run)

if [[ -n "$(git status --porcelain -- deploy/diablo-standby.service)" ]]; then
  echo "ship-standby: deploy/diablo-standby.service has uncommitted changes; commit first." >&2
  exit 1
fi
# Build before anything reaches the standby, so a failed build leaves it as it was.
deploy/build-web.sh ship-standby

rev=$(git rev-parse --short HEAD)
opts=(-a --delete --exclude __pycache__ --exclude '*.pyc')

ssh "$HOST" "mkdir -p $DEST/hub $DEST/web .config/systemd/user"
rsync "${opts[@]}" "${DRY[@]}" -i hub/ "$HOST:$DEST/hub/"
# The standby serves the build, not web/'s React source. Fonts go without --delete, as in ship-hub.sh.
rsync "${opts[@]}" "${DRY[@]}" -i --exclude fonts web/dist/ "$HOST:$DEST/web/"
rsync -a "${DRY[@]}" -i web/dist/fonts/ "$HOST:$DEST/web/fonts/"
[[ ${#DRY[@]} -gt 0 ]] && exit 0

if ! ssh "$HOST" "test -f $DEST/config.toml"; then
  ssh "$PI" "cat $DEST/config.toml" | ssh "$HOST" "umask 077 && cat > $DEST/config.toml.new \
    && printf '\n[standby]\nprimary = \"%s\"\n' '$PRIMARY' >> $DEST/config.toml.new \
    && mv $DEST/config.toml.new $DEST/config.toml"
  echo "ship-standby: copied the Pi's config to $HOST with [standby] primary = $PRIMARY"
fi

ssh "$HOST" "(test -x $DEST/venv/bin/python || uv venv -q --python 3.12 $DEST/venv) \
  && uv pip install -q --python $DEST/venv/bin/python -r $DEST/hub/requirements.txt"

scp -q deploy/diablo-standby.service "$HOST:.config/systemd/user/diablo-standby.service"
ssh "$HOST" "echo $rev > $DEST/hub/REVISION && systemctl --user daemon-reload \
  && systemctl --user enable -q diablo-standby && systemctl --user restart diablo-standby"
if ! ssh "$HOST" 'loginctl show-user "$USER" -p Linger' | grep -q Linger=yes; then
  echo "ship-standby: linger is off on $HOST, so the standby stops at logout; turn it on with: ssh $HOST loginctl enable-linger" >&2
fi
for _ in $(seq 1 30); do
  if state=$(curl -fsS -m 2 "$URL/v1/standby/status" 2>/dev/null); then
    echo "ship-standby: $rev live on $HOST: $state"
    exit 0
  fi
  sleep 1
done
echo "ship-standby: the standby did not answer; look at: ssh $HOST journalctl --user -u diablo-standby -n 50" >&2
exit 1
