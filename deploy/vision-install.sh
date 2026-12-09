#!/bin/sh
# Installs diablo-vision beside diablo-camera: a copy of vision/ and camera/, its own venv, the two
# YOLO11n models as ONNX, the user unit, and a restart. Run it again after a pull that changes vision/.
# The models are made on this box once, in a throwaway venv that is removed afterwards
# (ultralytics with a CPU-only torch); they are AGPL-3.0 and never go in the repo.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
dest="$HOME/.local/share/diablo-vision"
models="$dest/models"

command -v uv >/dev/null || { echo "vision-install: needs uv" >&2; exit 1; }
mkdir -p "$dest/vision" "$dest/camera" "$models" "$HOME/.config/systemd/user" "$HOME/.cache"
cp "$repo/vision/__init__.py" "$repo/vision/detector.py" "$repo/vision/service.py" "$dest/vision/"
cp "$repo/camera/__init__.py" "$repo/camera/server.py" "$dest/camera/"

[ -x "$dest/venv/bin/python" ] || uv venv -q -p 3.12 "$dest/venv"
uv pip install -q -p "$dest/venv/bin/python" -r "$repo/vision/requirements.txt"

if [ ! -s "$models/yolo11n-pose.onnx" ] || [ ! -s "$models/yolo11n.onnx" ]; then
  work="$(mktemp -d "$HOME/.cache/diablo-vision-export.XXXXXX")"
  trap 'rm -rf "$work"' EXIT
  echo "making the models once in $work, a few minutes"
  uv venv -q -p 3.12 "$work/venv"
  uv pip install -q -p "$work/venv/bin/python" --index-url https://download.pytorch.org/whl/cpu torch torchvision
  uv pip install -q -p "$work/venv/bin/python" ultralytics==8.4.231 onnx onnxslim
  (cd "$work" && systemd-run --user --scope -q -p MemoryMax=3G -p MemorySwapMax=0 "$work/venv/bin/python" -c "
from ultralytics import YOLO
for m in ('yolo11n-pose', 'yolo11n'):
    YOLO(m + '.pt').export(format='onnx', imgsz=[384, 640], dynamic=False, simplify=True, opset=17)
")
  cp "$work/yolo11n-pose.onnx" "$work/yolo11n.onnx" "$models/"
fi

cp "$repo/deploy/diablo-vision.service" "$HOME/.config/systemd/user/diablo-vision.service"
systemctl --user daemon-reload
systemctl --user enable diablo-vision.service
systemctl --user restart diablo-vision.service
echo "diablo-vision installed; it keeps the camera on while it runs."
