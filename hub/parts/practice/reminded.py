"""Whether a reminder to practise is needed any more (hub/parts/reminders/conditions.py asks)."""

import re

from . import store

ABOUT_RE = re.compile(r"\b(?:japanese|coach mode|language practi[cs]e|practi[cs]e (?:your |my |the )?(?:japanese|language|kana|kanji))\b", re.I)
PRACTISE_RE = re.compile(r"\b(?:practi[cs]e|practi[cs]ing|coach|study|studying|session|learn|øv)\b", re.I)
BACK_S = 6 * 3600


def already(text, now):
    """Why, when he finished a practice session lately and the reminder asks for just that, else ""."""
    if not ABOUT_RE.search(text) or not PRACTISE_RE.search(text):
        return ""
    finished = any(now - BACK_S <= float(row["ended"] or 0) <= now for row in store.coach_sessions(5))
    return "he has practised already" if finished else ""
