"""The people in his photos: an index of faces on the box that holds them (deploy/people-install.sh)."""

from deploy.services.service import DESKTOP, Service, Timer
from voice.need import file

ID = "people"
TITLE = "People in his photos"
NEEDS = (file("~/.local/share/diablo/people/venv", "deploy/people-install.sh run on this box"),)
UNITS = (
    Service(
        name="diablo-people-scan", title="Diablo people index: faces in new photos", box=DESKTOP,
        by="deploy/people-install.sh", needs=("~/.local/share/diablo/people/venv",),
        run="@REPO@/deploy/diablo-people scan --budget 2700", folder="@REPO@", once=True,
        timer=Timer(title="Diablo people index: scan every hour", after_boot="10min", every="1h"),
        nice=15, idle_disk=True, cpu="200%", memory="2G",
        order=("Nice", "IOSchedulingClass", "CPUQuota", "MemoryMax", "MemorySwapMax"),
    ),
)
