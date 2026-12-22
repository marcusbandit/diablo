"""The room camera: owns the webcam and shows frames on the tailnet while someone watches (camera/server.py)."""

from deploy.services.service import ANY, SETTINGS, SHARE, Service
from voice.need import file, program

ID = "camera"
TITLE = "Room camera"
NEEDS = (program("ffmpeg"), program("tailscale"), file("~/.local/share/diablo-camera", "deploy/camera-install.sh run on this box"))
UNITS = (
    Service(
        name="diablo-camera", title="Diablo room camera: owns the webcam, frames on the tailnet only while someone watches", box=ANY,
        by="deploy/camera-install.sh", needs=("ffmpeg", "tailscale"),
        run="/usr/bin/python3 -m camera.server", folder=f"{SHARE}/diablo-camera", env_files=(f"-{SETTINGS}",),
        gives_up=False, memory="256M", cpu="150%", nice=5,
    ),
)
