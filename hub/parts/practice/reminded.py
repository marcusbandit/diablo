"""Whether a reminder to practise is needed any more (hub/parts/reminders/conditions.py asks)."""

from . import daily


def already(text, now, since=None):
    """Why, when he has practised today and the reminder asks for just that, else "". With since, practice after that moment."""
    return daily.needless(text, now, since)
