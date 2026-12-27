"""The question asked after something he said he would do (promises.py): how it is set, and what his answer comes to."""

import logging
import re

from ... import snooze
from . import reminders

logger = logging.getLogger(__name__)

PROMISE = "promise"
LABELS = ("I did it", "No, I forgot")
LATE_MIN = 180

FORGOT_RE = re.compile(r"\b(?:forgot|forgotten|no|nope|not yet|didn['’]?t|haven['’]?t|glemt|glemte|nej|ikke)\b", re.I)

LINES = {
    "forgot": "No harm done, sir.",
    "later": "I will ask again in {when}.",
}


def set_question(question, due, now):
    """Puts the question in the reminder store for that time. The id of its row, or None."""
    minutes = max(1, round((due - now) / 60))
    reply = reminders.run(["add", "--source", PROMISE, "--late", str(LATE_MIN), "--", f"+{minutes}m", question])
    if not reply.get("ok"):
        logger.warning("a promise of his could not be kept in mind: %s", reply.get("error"))
        return None
    return (reply.get("result") or {}).get("id")


def not_kept(found, minutes, now):
    """He did not do it: (what to say, what became of it). A time he names asks once more then."""
    if minutes and set_question(found["text"], now + int(minutes) * 60, now):
        return LINES["later"].format(when=snooze.minutes_words(int(minutes))), "later"
    return LINES["forgot"], "forgot"


def reply_choice(text):
    """What a short line right after the question answers: (the option, minutes or None), or (None, None) for the brain."""
    minutes = snooze.snooze_minutes(text)
    picked, _ = snooze.reply_choice(text)
    if picked == snooze.DONE:
        return 0, None
    if picked is not None:
        return (None, None) if snooze.vague(text) else (1, minutes)
    short = len(snooze.plain(text)) <= 5 and not str(text).strip().endswith("?")
    return (1, None) if short and FORGOT_RE.search(text) else (None, None)
