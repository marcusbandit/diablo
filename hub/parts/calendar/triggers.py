"""The kinds of events his calendars tell of (telling.py), as he and the brain read them."""

from ...part import Field, Trigger
from .words import TRIGGERS

NEW, CHANGED, SOON = "calendar.new", "calendar.changed", "calendar.soon"


def _trigger(kind, words, what, *more, order):
    fields = (Field("who", words["who"]), Field("calendar", words["calendar"]), *more)
    return Trigger(kind, words["title"], what, fields=fields, who="who", order=order)


DECLARED = (
    _trigger(NEW, TRIGGERS["new"], "An event came into one of his calendars that you did not put there. The text says when it is, where, who is in it and its note.", order=30),
    _trigger(CHANGED, TRIGGERS["changed"], "An event to come was moved, canceled or changed by somebody other than you. The text says how it is now and how it was.",
             Field("change", TRIGGERS["changed"]["change"], tuple(TRIGGERS["changed"]["options"].items())), order=31),
    _trigger(SOON, TRIGGERS["soon"], "An event begins within a quarter of an hour. Whole days do not count. The text says when it is, where, who is in it and its note.", order=32),
)
