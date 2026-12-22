"""What the desktop adds to a turn."""

from ... import onscreen
from ...turnnotes import Note


def note(asked):
    return Note(onscreen.note(), 10)
