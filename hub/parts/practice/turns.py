"""What the lessons add to a turn of his."""

from ... import duty, settings
from . import coach, japanese
from ...turnnotes import Note


def note(asked):
    """The [japanese coach] note while coach mode is on (hub/parts/practice/coach.py), else the chance [japanese] note
    (hub/parts/practice/japanese.py) over his green words."""
    if not asked.his:
        return None
    put = None if duty.is_standby() or asked.tentative else settings.set_setting
    said = coach.note(asked.text, put=put) if coach.coaching() else japanese.note(asked.text, put=put, green=coach.green_words())
    return Note(said, 50, about="japanese")


def opened(line, text, rng):
    """The prepared intro line, now and then opening with a Japanese word he has learned (japanese.py opened)."""
    return japanese.opened(line, text, rng=rng, green=coach.green_words())
