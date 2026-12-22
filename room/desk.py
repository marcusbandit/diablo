"""The Hue lights follow what the desktop is doing (room/README.md)."""

from voice.need import capability, file

ID = "room"
TITLE = "Room lights"
NEEDS = (capability("windows"), file("~/.local/bin/room", "room/install.sh run on this box"))
UNITS = ("room",)
