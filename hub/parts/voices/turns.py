"""What the voices add to a spoken turn, and the voice its reply is said in."""

from ... import voicebook
from ...turnnotes import Note


def note(asked):
    return Note(voicebook.vibes_line(asked.persona), 40) if asked.aloud and not asked.machine else None


def voice(persona, turn, done):
    """The voice of a reply. done uses up a pick made for one reply."""
    return (voicebook.take if done else voicebook.speaking)(persona, turn=turn)
