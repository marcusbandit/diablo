"""What the reminders add to a turn of his."""

from ... import duereminders
from ...turnnotes import Note


def note(asked):
    return Note(duereminders.open_note(), 20) if asked.his and not asked.guest else None
