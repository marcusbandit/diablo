"""Practice as a daily must: one tick for each day, the way his creatine has one (hub/parts/desktop/checkins.py).

The owner asked on 2026-12-31 that Japanese practice be as fixed a part of the day as his creatine. A day starts at
04:00 his time, like the creatine's and the meal log's. Three things tick it: a session he finished ("session"), his
yes to the check-in's card or done on a reminder to practise ("card", "reminder"), and a line of his that says he
practised, or a yes when either persona asked him ("said"). Nothing else does, and nobody may say he practised
without reading this: japanese_coach and its status carry the line of told(), and the check-in, its reminder and every
reminder of his that asks for practice go by done().

A session is finished when he answered something in it and it came to its end or he ended it. One that was left
open and closed by itself counts only with ENOUGH answers in it.
"""

import datetime as dt
import logging
import re
import time

from ... import clock, origin as origins, owner, personas
from . import language, store

logger = logging.getLogger("diablo.hub.practice")

SESSION, SAID = "session", "said"
ENOUGH = 5
SCAN = 5000
WHY = "he has practised today"
_LANGUAGE = r"(?:japanese|japansk|kanji|kana|hiragana|katakana)"
_WORK = r"(?:practi[cs]e|practi[cs]ing|session|lesson|study|studying|studies|words|cards|flashcards|homework|øvelse|øvelser)"
_FILLER = r"(?:(?:yes|yeah|yep|ja|ok|okay|well|so|and|oh|sir|just|already|also|actually|then|hey|today|earlier|this morning)\s+)*"
_ME = r"(?:(?:i|i've|ive|jeg|har)\s+)?(?:(?:have|just|already|also|actually|finally|har|lige|allerede)\s+)*"
_MINE = r"(?:(?:my|some|the|a|an|today's|all|of|with|bit|little|lot|round|min|mit|mine|noget|lidt|daily|quick|short|long)\s+)*"
_END = r"(?=\s*(?:$|[.,;!])|\s+(?:today|already|now|earlier|this|for|just|before|and|with|in|on|at|i dag|allerede|session|til)\b)"
PRACTISED = re.compile(
    rf"^\s*{_FILLER}{_ME}(?:(?:been\s+)?(?:practi[cs]ing|studying)|practi[cs]ed|studied|reviewed|drilled|øvet|øvede)\s+{_MINE}{_LANGUAGE}\b"
    rf"|^\s*{_FILLER}{_ME}(?:did|done|finished|completed|lavet|lavede)\s+(?:doing\s+|practi[cs]ing\s+)?{_MINE}{_LANGUAGE}(?:\s+{_WORK})?{_END}"
    rf"|^\s*{_FILLER}{_MINE}{_LANGUAGE}(?:\s+{_WORK})?\s+(?:(?:is|has|been|er|already|all|now)\s+)*(?:done|finished|færdig)\b", re.I)
OTHER_DAY = re.compile(r"\b(?:yesterday|tomorrow|last|ago|every|always|often|usually|never|used to|once|years?|months?|weeks?|igår|i går|imorgen|i morgen|"
                       r"since|back in|back when|growing up|as a (?:kid|child|teenager|student)|the other day|(?:19|20)\d\d|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|"
                       r"(?:in|at|during) (?:(?:high|middle|primary|elementary|secondary) school|school|college|university|uni))\b|\bbefore\s*(?:$|[.,;!])", re.I)
NOT_SO = re.compile(r"\b(?:no|not|nope|nah|never|need|needs|should|could|would|will|gonna|want|wanna|if|when|until|unless|almost|nearly|half|later|forgot|ikke|nej|skal|vil)\b"
                    r"|n't\b|'ll\b|\bgoing\s+to\b", re.I)
_YOUR = r"(?:(?:your|any|some|the|a|an|today's|all|of|bit|little|round|daily|quick|short)\s+)*"
_ASKED_END = r"(?=\s*[?,.]|\s+(?:today|yet|already|now|earlier|this|so|in|for|before|after|on|at)\b)"
ASKED = re.compile(
    rf"\b(?:did|have) you\s+(?:(?:already|just|manage to|get to|remember to|find time to|even|actually)\s+)*"
    rf"(?:(?:practi[cs]ed?|study|studied|review|reviewed|drill|drilled)(?:\s+{_YOUR}{_LANGUAGE}(?:\s+{_WORK})?)?{_ASKED_END}"
    rf"|(?:do|done|finish|finished|complete|completed|have|had|get|gotten|got|fit in|squeeze in)\s+{_YOUR}(?:{_LANGUAGE}(?:\s+{_WORK})?|practi[cs]e(?:\s+session)?){_ASKED_END})[^?]*\?", re.I)
WANTS = re.compile(r"\b(?:remind|start|begin|let|let's|lets|ask|tell|show|open|play|please|soon|tonight|do (?:it|that|one)|(?<!just )now|in (?:an?|\d+|half|\w+) (?:\w+ )?(?:hours?|minutes?|mins?|bit|while|moment|sec|seconds?))\b", re.I)
YES = frozenset("yes yeah yep yup ja already done absolutely definitely".split())
I_DID = (("i", "did"), ("i", "have"))
ABOUT_RE = re.compile(r"\b(?:japanese|coach mode|language practi[cs]e|practi[cs]e (?:your |my |the )?(?:japanese|language|kana|kanji))\b", re.I)
PRACTISE_RE = re.compile(r"\b(?:practi[cs]e|practi[cs]ing|coach|study|studying|session|learn|øv)\b", re.I)
ERRAND_RE = re.compile(r"\b(?:buy|order|book|pay|call|write|e-?mail|text|send|reply|answer|renew|cancel|exam|test|class|teacher|tutor|partner|group|club|course|lecture|room|sign up|register|"
                       r"meet|meeting|pick up|return|hand in)\b|\bwith (?!an?\b|some\b|your\b|the\b)|\bat (?!\d|noon\b|home\b|your\b|least\b)", re.I)
_CLAUSE = re.compile(r"[^.,;!?]*(?:[.,;!?]+|$)")


def day(now):
    """The day a moment counts for, the creatine's (checkins.creatine_day)."""
    return (dt.datetime.fromtimestamp(now, owner.zone()) - dt.timedelta(hours=clock.DAY_ROLL_H)).date().isoformat()


def day_start(now):
    return dt.datetime.combine(dt.date.fromisoformat(day(now)), dt.time(clock.DAY_ROLL_H), owner.zone()).timestamp()


def asks_for_it(text):
    """Whether a reminder asks for his practice alone: no errand, and nobody and no place to be at for it."""
    text = str(text or "")
    return bool(ABOUT_RE.search(text) and PRACTISE_RE.search(text) and not ERRAND_RE.search(text))


def finished(session):
    """Whether a session that ended counts as practice done."""
    state = session["state"]
    answered = int(state.get("right") or 0) + int(state.get("missed") or 0)
    return answered >= (ENOUGH if state.get("left_open") else 1)


def says_so(text):
    """Whether a line of his says that he practised today: in his own person, no question, no plan and no other day."""
    line = str(text or "").replace("’", "'")
    if OTHER_DAY.search(line):
        return False
    return any(PRACTISED.search(clause) and "?" not in clause and not NOT_SO.search(clause) for clause in _CLAUSE.findall(line))


def asked(text):
    """Whether a persona's line asks him if he practised today."""
    return bool(ASKED.search(str(text or ""))) and not OTHER_DAY.search(str(text or ""))


def agrees(text):
    """Whether his reply to that question is a yes, and not one that asks for something or means to do it still."""
    line = str(text or "").replace("’", "'")
    words = personas.words(line)
    return bool(words) and "?" not in line and not NOT_SO.search(line) and not OTHER_DAY.search(line) and not WANTS.search(line) and (words[0] in YES or tuple(words[:2]) in I_DID)


def evidence(now, messages=None, since=None):
    """How he has practised today, or since a moment, as far as the hub's own log shows, SESSION or SAID, or None."""
    from ... import db

    start = day_start(now) if since is None else since
    if any(map(finished, store.coach_ended_since(start, now))):
        return SESSION
    open_question = {}
    for message in db.messages_since(start, limit=SCAN) if messages is None else messages:
        if message.get("ts") is not None and message["ts"] > now or not origins.is_turn(message):
            continue
        who, text = personas.of((message.get("meta") or {}).get("persona")), message.get("text")
        if message.get("role") == "user":
            if says_so(text) or open_question.get(who) and agrees(text):
                return SAID
            open_question[who] = False
        elif message.get("role") == "assistant":
            open_question[who] = asked(text)
    return None


def done(now=None, keep=True):
    """What ticked today, or None while he has not practised as far as anybody knows. keep off only reads: the house
    tools run in a process of their own."""
    now = time.time() if now is None else now
    row = store.practice_day(day(now))
    if row:
        return row["source"]
    source = evidence(now)
    if source and keep:
        tick(source, now)
    return source


def tick(source, now, on=None):
    """Marks a day as practised, once: today, or the day on for an answer to something asked before it turned."""
    if store.practice_day_add(on or day(now), source, now):
        logger.info("practice of the day settled by %s", source)


def needless(text, now, since=None):
    """Why a reminder need not reach him, when it asks for nothing but practice and today has its tick, else "". With since only
    practice after that moment counts: a second round he set for himself outlives the tick of the first."""
    return WHY if asks_for_it(text) and (done(now) if since is None else evidence(now, since=since)) else ""


def reminder_done(text, now, due):
    """Done on a reminder to practise is his word that he did, for the day it came due."""
    if asks_for_it(text):
        tick("reminder", now, day(due))


def going():
    """Whether a session is open now."""
    return store.coach_session() is not None


def told(now=None):
    """Today's log in a line, for the brains, who may not say he practised without it."""
    now = time.time() if now is None else now
    source = done(now, keep=False)
    if source == SESSION:
        ended = max((row["ended"] for row in store.coach_ended_since(day_start(now), now) if finished(row)), default=None)
        at = f" at {dt.datetime.fromtimestamp(ended, owner.zone()):%H:%M}" if ended else ""
        return f"Practice today: done, he finished a session{at}."
    if source:
        return "Practice today: done, he said so himself. No finished session is logged."
    return f"Practice today: not done yet. No finished {language.active().name} session is logged and he has not said he practised."


def log(days=30):
    """The days he practised, oldest first, each {day, source, at}, for GET /v1/coach/days."""
    return store.practice_days(days)
