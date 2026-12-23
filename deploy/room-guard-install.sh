#!/bin/sh
# Installs diablo-room-guard on the box the room camera hangs on: a copy of guard/ and camera/ that outlives
# the checkout, the diablo-guard command with its completions, the user unit, and a restart. Run it again after
# a pull that changes guard/. The settings are DIABLO_GUARD_* in ~/.config/diablo/local.env. docs/room-guard.md.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
dest="$HOME/.local/share/diablo-room-guard"
zsh="$HOME/.local/share/zsh/site-functions"
bash="$HOME/.local/share/bash-completion/completions"

mkdir -p "$dest/guard" "$dest/camera" "$HOME/.local/bin" "$zsh" "$bash"
cp "$repo/guard/__init__.py" "$repo/guard/__main__.py" "$repo/guard/screen.py" "$repo/guard/service.py" "$repo/guard/watch.py" "$dest/guard/"
cp "$repo/camera/__init__.py" "$repo/camera/server.py" "$dest/camera/"
install -m 755 "$repo/deploy/diablo-guard" "$HOME/.local/bin/diablo-guard"
cp "$repo/guard/completions/_diablo-guard" "$zsh/_diablo-guard"
cp "$repo/guard/completions/diablo-guard.bash" "$bash/diablo-guard"
"$repo/deploy/install-units.sh" --enable --restart diablo-room-guard.service
echo "diablo-room-guard installed; diablo-guard status says how it stands."
