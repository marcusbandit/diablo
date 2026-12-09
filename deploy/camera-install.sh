#!/bin/sh
# Installs diablo-camera on the box the webcam hangs on: a copy of camera/ that outlives the
# checkout, the user unit, and a restart. Run it again after a pull that changes camera/.
# The settings live in ~/.config/diablo/local.env (DIABLO_CAMERA_*, see deploy/local.env.example).
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
dest="$HOME/.local/share/diablo-camera"

mkdir -p "$dest/camera" "$HOME/.config/systemd/user"
cp "$repo/camera/__init__.py" "$repo/camera/server.py" "$dest/camera/"
cp "$repo/deploy/diablo-camera.service" "$HOME/.config/systemd/user/diablo-camera.service"
systemctl --user daemon-reload
systemctl --user enable diablo-camera.service
systemctl --user restart diablo-camera.service
if ! id -nG | tr ' ' '\n' | grep -qx video; then
  echo "warning: $(id -un) is not in the video group; the camera opens only with an ACL on the device" >&2
fi
echo "diablo-camera installed on port 8759, tailnet only."
