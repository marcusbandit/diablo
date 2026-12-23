"""The room guard: somebody in the room while he is out locks the desktop (guard/service.py)."""

from deploy.services.service import ANY, SETTINGS, SHARE, Service
from voice.need import file, module

ID = "guard"
TITLE = "Room guard"
NEEDS = (module("vision", "the detector on the room camera"), file("~/.local/share/diablo-room-guard", "deploy/room-guard-install.sh run on this box"))
UNITS = (
    Service(
        name="diablo-room-guard", title="Diablo room guard: somebody in the room while he is out locks the desktop and pings his phone",
        box=ANY, by="deploy/room-guard-install.sh", needs=("diablo-camera", "diablo-vision"),
        run="/usr/bin/python3 -m guard.service", folder=f"{SHARE}/diablo-room-guard", env_files=(f"-{SETTINGS}",),
        after=("diablo-camera.service", "diablo-vision.service"), wants=("diablo-camera.service", "diablo-vision.service"),
        gives_up=False, watchdog_s=60, memory="128M", cpu="50%",
    ),
)
