"""A set of push-ups about once an hour (pushup/README.md). While its card is up the ears run it by voice
(voice/workcard.py)."""

from voice.need import file

ID = "pushup"
TITLE = "Push-ups"
NEEDS = (file("~/.local/bin/pushup", "pushup/install.sh run on this box"),)
UNITS = ("pushup",)
LINE = "workcard:handle"
