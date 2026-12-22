"""Pose, gestures and objects on the room camera (vision/service.py)."""

from deploy.services.service import ANY, SETTINGS, SHARE, Service
from voice.need import file, module

ID = "vision"
TITLE = "Vision on the room camera"
NEEDS = (module("camera", "the room camera"), file("~/.local/share/diablo-vision/venv", "deploy/vision-install.sh run on this box"))
UNITS = (
    Service(
        name="diablo-vision", title="Diablo vision: pose, gestures and objects on the room camera", box=ANY,
        by="deploy/vision-install.sh", needs=("diablo-camera",),
        run=f"{SHARE}/diablo-vision/venv/bin/python -m vision.service", folder=f"{SHARE}/diablo-vision",
        env_files=(f"-{SETTINGS}",), after=("diablo-camera.service",), wants=("diablo-camera.service",),
        restart_s=5, gives_up=False, memory="900M", cpu="150%", nice=10,
    ),
)
