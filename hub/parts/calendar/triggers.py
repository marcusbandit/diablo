"""The kinds of events his calendars tell of (telling.py), as he and the brain read them."""

from ...part import Field, Trigger

NEW, CHANGED, SOON = "calendar.new", "calendar.changed", "calendar.soon"
WORDS = {
    "new": {"title": "A new event", "who": "Who created it", "calendar": "Calendar"},
    "changed": {"title": "A changed event", "who": "Who created it", "calendar": "Calendar", "change": "What changed", "options": {"moved": "Moved", "cancelled": "Canceled", "other": "Something else"}},
    "soon": {"title": "An event starts soon", "who": "Who created it", "calendar": "Calendar"},
}


def _trigger(kind, words, what, *more, order):
    fields = (Field("who", words["who"]), Field("calendar", words["calendar"]), *more)
    return Trigger(kind, words["title"], what, fields=fields, who="who", order=order)


DECLARED = (
    _trigger(NEW, WORDS["new"], "An event came into one of his calendars that you did not put there. The text says when it is, where, who is in it and its note. Who created it is empty when that is him.", order=30),
    _trigger(CHANGED, WORDS["changed"], "An event to come was moved, canceled or changed by somebody other than you. The text says how it is now and how it was.",
             Field("change", WORDS["changed"]["change"], tuple(WORDS["changed"]["options"].items())), order=31),
    _trigger(SOON, WORDS["soon"], "An event begins within a quarter of an hour. Whole days do not count. The text says when it is, where, who is in it and its note.", order=32),
)
