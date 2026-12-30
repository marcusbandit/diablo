"""The question asked after something he said he would do (promises.py): how it is set, and what his answer comes to."""

import json
import logging

from ... import snooze
from . import reminders

logger = logging.getLogger(__name__)

PROMISE = "promise"
LABELS = ("I did it", "No, I forgot")
LATE_MIN = 180
PURPOSE = {
    "why": "he said he would do this himself, so he is asked once whether he did",
    "relates": "what he logs and what he says after his promise",
    "timing": "not needed at all once a log or his own words show that it is done. A little later is better than while he is at it",
    "room_min": 60, "place": "anywhere", "critical": False, "by": "read"}

FORGOT = {"forgot", "forgotten", "no", "nope", "nah", "not", "didn't", "didnt", "haven't", "havent", "glemt", "glemte", "nej", "ikke"}
FORGOT_FILL = FORGOT | snooze.SNOOZE_FILL | {"did", "do", "done", "have", "oh", "sorry", "to", "totally", "completely", "damn", "still", "jeg", "det", "har"}

LINES = {
    "forgot": "No harm done, sir.",
    "later": "I will ask again in {when}.",
}


def set_question(question, due, now):
    """Puts the question in the reminder store for that time. The id of its row, or None."""
    minutes = max(1, round((due - now) / 60))
    reply = reminders.run(["add", "--source", PROMISE, "--late", str(LATE_MIN), f"--purpose={json.dumps(PURPOSE)}", "--", f"+{minutes}m", question])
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
    """What a short line right after the question answers: (the option, minutes or None), or (None, None) for the brain. Every word
    has to belong to the answer, so "no, stop the timer" is an order."""
    minutes = snooze.snooze_minutes(text)
    picked, _ = snooze.reply_choice(text)
    if picked == snooze.DONE:
        return 0, None
    if picked is not None:
        return (None, None) if snooze.vague(text) else (1, minutes)
    words = snooze.plain(snooze.SPAN_RE.sub(" ", " ".join(str(text or "").replace("’", "'").lower().split())))
    if not words or str(text).strip().endswith("?"):
        return None, None
    return (1, minutes) if FORGOT.intersection(words) and all(word in FORGOT_FILL for word in words) else (None, None)
