#!/bin/sh
# Installs diablo-vision beside diablo-camera: a copy of vision/ and camera/, its own venv, the pose
# and object models as ONNX, the user unit, and a restart. Run it again after a pull that changes vision/.
# The models are DIABLO_VISION_POSE and DIABLO_VISION_OBJECT_MODEL from local.env, else the defaults
# in vision/service.py. A model that is missing is made on this box, in a throwaway venv that is
# removed afterwards (ultralytics with a CPU-only torch); they are AGPL-3.0 and never go in the repo.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
dest="$HOME/.local/share/diablo-vision"
models="$dest/models"
LOCAL_ENV="${DIABLO_LOCAL_ENV:-$HOME/.config/diablo/local.env}"
[ -f "$LOCAL_ENV" ] && . "$LOCAL_ENV"
default() { sed -n "s/^$1 = \"\(.*\)\"$/\1/p" "$repo/vision/service.py"; }
pose="${DIABLO_VISION_POSE:-$(default POSE_MODEL)}"
objects="${DIABLO_VISION_OBJECT_MODEL:-$(default OBJECTS_MODEL)}"

command -v uv >/dev/null || { echo "vision-install: needs uv" >&2; exit 1; }
mkdir -p "$dest/vision" "$dest/camera" "$models" "$HOME/.config/systemd/user" "$HOME/.cache"
cp "$repo/vision/__init__.py" "$repo/vision/detector.py" "$repo/vision/service.py" "$dest/vision/"
cp "$repo/camera/__init__.py" "$repo/camera/server.py" "$dest/camera/"

[ -x "$dest/venv/bin/python" ] || uv venv -q -p 3.12 "$dest/venv"
uv pip install -q -p "$dest/venv/bin/python" -r "$repo/vision/requirements.txt"

missing=""
for m in "$pose" "$objects"; do [ -s "$models/$m.onnx" ] || missing="$missing $m"; done
if [ -n "$missing" ]; then
  work="$(mktemp -d "$HOME/.cache/diablo-vision-export.XXXXXX")"
  trap 'rm -rf "$work"' EXIT
  echo "making the models once in $work, a few minutes"
  uv venv -q -p 3.12 "$work/venv"
  uv pip install -q -p "$work/venv/bin/python" --index-url https://download.pytorch.org/whl/cpu torch torchvision
  uv pip install -q -p "$work/venv/bin/python" ultralytics==8.4.231 onnx onnxslim
  (cd "$work" && systemd-run --user --scope -q -p MemoryMax=3G -p MemorySwapMax=0 "$work/venv/bin/python" -c "
from ultralytics import YOLO
import sys
for m in sys.argv[1:]:
    YOLO(m + '.pt').export(format='onnx', imgsz=[384, 640], dynamic=False, simplify=True, opset=17)
" $missing)
  for m in $missing; do cp "$work/$m.onnx" "$models/"; done
fi

cp "$repo/deploy/diablo-vision.service" "$HOME/.config/systemd/user/diablo-vision.service"
systemctl --user daemon-reload
systemctl --user enable diablo-vision.service
systemctl --user restart diablo-vision.service
echo "diablo-vision installed; it keeps the camera on while it runs."
