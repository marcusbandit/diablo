"""Whether a reminder to train is needed any more (hub/parts/reminders/conditions.py asks)."""

import re

from . import workout

ABOUT_RE = re.compile(r"\b(?:work ?out|training|exercises|træning|træn)\b", re.I)


def already(text, now, since=None):
    """Why, when every exercise of today's round is done and the reminder is about training, else ""."""
    if not ABOUT_RE.search(text):
        return ""
    data = workout.overview() or {}
    today = (data.get("plan") or {}).get("round") or {}
    whole = data.get("day") == workout.day_of(now) and today.get("done") and not today.get("left")
    return "today's exercises are done" if whole else ""
