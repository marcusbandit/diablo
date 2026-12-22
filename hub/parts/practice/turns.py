"""What the lessons add to a turn of his."""

from ... import duty, japanese, settings
from . import coach
from ...turnnotes import Note


def note(asked):
    """The [japanese coach] note while coach mode is on (hub/parts/practice/coach.py), else the chance [japanese] note
    (hub/japanese.py) over his green words."""
    if not asked.his:
        return None
    put = None if duty.is_standby() else settings.set_setting
    said = coach.note(asked.text, put=put) if coach.coaching() else japanese.note(asked.text, put=put, green=coach.green_words())
    return Note(said, 50, about="japanese")
