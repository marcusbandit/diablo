"""What the voices add to a spoken turn."""

from ... import voicebook
from ...turnnotes import Note


def note(asked):
    return Note(voicebook.vibes_line(asked.persona), 40) if asked.aloud and not asked.machine else None
