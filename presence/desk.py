"""The orb and his cards: the overlay on Linux, drawn by Quickshell (docs/presence.md). A desk without it has the null
overlay: his cards go nowhere, and everything else he does stays."""

from deploy.services.service import DESKTOP, Service
from voice.need import capability, program

ID = "presence"
TITLE = "The orb and his cards"
NEEDS = (capability("windows"), program("qs", "Quickshell (qs) on this box"))
UNITS = (
    Service(
        name="diablo-presence", title="Diablo on the screen: the orb and his answer cards (its own Quickshell, not banditshell)",
        box=DESKTOP, by="diablo setup orb", needs=("qs",),
        run="/usr/bin/qs -p @REPO@/presence", start_with="desktop", after=("graphical-session.target", "diablo-ears.service"),
        explicit=True, before="@REPO@/deploy/wait-for-wayland.sh 60", restart_s=2, memory="600M",
        notes={"ExecStartPre": "The session can reach graphical-session.target before Hyprland exports WAYLAND_DISPLAY;\n"
                               "starting Quickshell in that gap crashes it (xcb fallback, core dump)."},
    ),
)
