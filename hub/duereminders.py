"""Due reminders reach him: said aloud at his desk, a card on the desktop, and a ping on his phone.

Found on 2026-12-12: a reminder set by voice at the desk ("remind me again in 10 minutes") came due
mid conversation, the reminder service logged it sent, and it only landed as a line in the app. Nothing
said it, and the app has no notifier of its own, so nothing pinged the phone either.

The reminder service hands every due reminder to POST /v1/notify with kind reminder and a client id
`remind-task-<reminder>-<due>-<claimed>`, with `-now` after it when he asked for it at once. arrive() takes that before the line is stored:

    ledger    one entry per client id in STATE, so a retry or a hub restart never makes a second one
    card      a question in its own conv with Done, In 10 minutes and Dismiss, attached to the stored line, so
              the apps show the same choice; a newer occurrence of a reminder replaces the card before it
    phone     push() sends the phone a notify command (the bedtime nudge's road), at the desk or away

The loop (run) looks every TICK_S seconds at the entries still waiting to be said:

    at desk   ears reporting and not off, screen unlocked, and the desk touched in the last
              proactive.active_min minutes, a spoken turn in that time, or the ears in a conversation
    away      the ears off or the screen locked for AWAY_GRACE_S: the phone ping alone is right
    still     unlocked with the ears on, but nothing moved: typing looks like that too, so a touch within
              STILL_S still gets it said, and after that it counts as away
    card      at the desk the reminder goes up as a card beside the orb that stays until it is done,
              snoozed, dismissed or the question expires (QUESTION_TTL_S)
    spoken    once the ears are asleep (the gap after a conversation), no call, no dictation, no guests,
              unlocked, and at night only while he is plainly working; the ears say it and open the
              question window, so "done", "snooze" or "in ten minutes" answer it right after (reply_choice)

A reminder he set himself skips every nudge limit: no cooldown after a turn, no gap after a check-in,
no daily cap, and a fullscreen window does not hold it. Once he was seen at the desk it is kept until it is
said, answered or its card expires. A reminder that asks for nothing but his creatine goes quiet, card and
pings with it, once the day's creatine is ticked (checkins.creatine_done). The client id goes to the ears as the line's key, and the ears take a
key once, so a timeout, a retry or a hub restart never says it twice.

Found on 2026-12-14: reminders he had dealt with still counted as waiting on him, and the rest were never raised.
Every turn of his now carries the open ones with their ids (open_note), so a late "done" can settle one, one
that only told him to get up clears itself once he is talking, and hub/waiting.py brings what is left up once
at the desk (bring_back).

A reminder can be only for when he is home (add_reminder's home_only). Then POST /v1/notify asks hub/athome.py
before arrive() is called: while he is not known to be home it answers that the reminder is held, nothing is
stored, shown, said or pinged, and the reminder service asks again until he is or the day's limit passes. The
second tries make the same check: the phone ping (ping_again) and the ask at the desk (say_again).

What is said, shown and pinged is worded for what he is doing at that moment (hub/reminderfit.py): a reminder
that tells him to put the phone down while he watches a video at the desk says to close the video instead. The
stored text never changes, and without a moment to read the words go out as they are.

A reminder is written for the minute it comes due, so its words run out (hub/moments.py). Found on 2026-12-21: one
for a meeting was read out as still open many hours after it, "in 30 minutes" and all. Every road
that says, shows or pings one now asks the clock first. The time left is counted from now, on something that
stays up it gives way to the clock time, and once the moment has passed the reminder is closed with its card and never
said, shown, pinged or listed again. One about an event or something with a deadline leaves one short question
in the past tense, asked once at the desk ("How was the meeting with Alex?"); any other goes in silence. A chore
that names no moment stays open as before, a repeating one only for the day it came.

A snooze sets a real reminder through the remind CLI (modules/reminders.py), and every outcome, spoken,
shown, pushed and the answer, stays in the ledger, which list_reminders with include_past reads.
"""

import asyncio
import datetime as dt
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from . import moments, owner, proactive, reminderfit, settings
from . import origin as origins

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_DUE_REMINDERS_STATE") or Path.home() / ".local" / "state" / "diablo" / "due-reminders.json")
CONV = "reminders"
KIND = "reminder"
CLIENT_RE = re.compile(r"^remind-task-(\d+)-(\d+)-(\d+)(?:-now)?$")
ZONE = owner.zone()

TICK_S = 10
PROBE_S = 20
AWAY_GRACE_S = 180
STILL_S = 15 * 60
REPLY_S = 180
LATE_S = 30 * 60
AWAKE_S = 10 * 60
UP_HOURS = range(3, 14)
NOTE_MOST = 8
NOTE_TEXT = 200
QUESTION_TTL_S = 12 * 3600
CARD_TTL_S = QUESTION_TTL_S
EARS_FRESH_S = 60
EARS_AWAY = ("off", "untrained")
NIGHT_ACTIVE_S = 120
HOUR_RE = re.compile(r"^The hour you named has arrived\.\s*")
PASSED = "passed"
PASSED_WHY = "its moment had passed"
FOLLOW_KEEP_S = 12 * 3600
NEXT_RE = re.compile(r"\s+I shall remind you again [^.]*\.\s*$")
KEEP_S = 14 * 24 * 3600
KEEP_MOST = 300
SNOOZE_DEFAULT_MIN = 10
SNOOZE_MAX_MIN = 24 * 60
REPLY_WORDS = 8
SNOOZE_REPLY_WORDS = 24
PUSH_TEXT = 400

LINES = {
    "header": "Reminder",
    "push_title": "Reminder due",
    "done": "Very good, sir. Marked done.",
    "snoozed": "I will remind you again in {when}.",
    "dismissed": "As you wish. I have cleared it.",
    "snooze_failed": "I could not reschedule it: {why}",
    "nothing": "I did not catch that.",
    "again": "Still open from earlier: {text}",
    "note": ("[due reminders still open, by question id: {open}. When this line plainly says one of them is done, or that he "
             "does not want it, withdraw it with cancel_question and that id, however long ago it came due, also when all you "
             "did was log the thing or hide its card. A bare yes, ok or done that could be about something else settles none. "
             "One that told him to get up is over once he has clearly been up a while: withdraw it too, and when it also asked "
             "something else of him, tell him that part once before you do.]"),
}
LABELS = ("Done", "In 10 minutes", "Dismiss")
DONE, SNOOZE, DISMISS = 0, 1, 2

WORD_RE = re.compile(r"[a-z0-9æøå']+")
DONE_WORDS = {"done", "did", "finished", "took", "taken", "yes", "yeah", "yep", "yup", "complete", "completed", "ja"}
DONE_FILL = DONE_WORDS | {"i", "it", "i've", "ive", "have", "already", "just", "now", "sir", "thanks", "thank", "you",
                          "that", "all", "is", "it's", "its", "and", "ok", "okay"}
SNOOZE_WORDS = {"snooze", "later", "again", "remind", "postpone", "delay"}
SNOOZE_CUES = SNOOZE_WORDS | {"in", "give", "after", "another", "more", "wait"}
NOT_YET = ("not", "yet")
SNOOZE_FILL = SNOOZE_CUES | {"not", "yet", "no", "nope", "could", "can", "would", "will", "you", "please", "me", "it", "that",
                             "this", "about", "for", "by", "sir", "thanks", "thank", "ok", "okay", "just", "i", "i'll",
                             "need", "the", "reminder", "time", "a", "bit", "little", "while", "haven't", "havent", "nej",
                             "ikke", "tell", "ask", "and", "then", "now", "diablo"}
NO_OPEN = {"no", "nope", "nah", "not", "haven't", "havent", "later", "nej", "ikke"}
DISMISS_WORDS = {"dismiss", "cancel", "skip", "stop", "forget", "ok", "okay", "thanks", "thank", "got", "noted",
                 "understood", "alright", "mind"}
DISMISS_FILL = DISMISS_WORDS | {"it", "that", "this", "the", "reminder", "you", "never", "about", "sir", "please", "fine",
                                "i", "just", "i've", "ive", "all", "right", "diablo"}
VAGUE = {"yes", "yeah", "yep", "yup", "ja", "ok", "okay", "alright", "sir", "thanks", "thank", "you", "please", "just", "do",
         "it", "that", "did", "i", "got"}
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
           "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
           "fifty": 50, "sixty": 60, "ninety": 90, "couple": 2, "few": 3}
TENS = {"twenty", "thirty", "forty", "fifty"}
AMOUNT = r"(\d+(?:[.,]\d+)?|(?:twenty|thirty|forty|fifty)[\s-](?:one|two|three|four|five|six|seven|eight|nine)|" \
         r"a\s+couple\s+of|a\s+few|couple\s+of|few|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")"
UNIT = r"(min|mins|minute|minutes|hr|hrs|hour|hours)\b"
DURATION_RE = re.compile(rf"\b{AMOUNT}\s+(?:more\s+)?{UNIT}")
HALF_HOUR_RE = re.compile(r"\bhalf\s+(?:an\s+)?hour\b")
QUARTER_RE = re.compile(r"\bquarter\s+(?:of\s+)?(?:an\s+)?hour\b")
HOUR_HALF_RE = re.compile(r"\b(?:an|one)\s+hour\s+and\s+a\s+half\b")
SPAN = "(?:" + "|".join(found.pattern for found in (HOUR_HALF_RE, HALF_HOUR_RE, QUARTER_RE, DURATION_RE)) + ")"
SPAN_RE = re.compile(SPAN)
AGAIN_RE = re.compile(rf"\b(?:remind|tell|ask)\s+me\s+(?:about\s+(?:it|this|that)\s+)?again\s+(?:in\s+|after\s+)?{SPAN}"
                      r"(?:[\s,]+(?:please|diablo|sir|thanks|thank\s+you|ok|okay))*[\s.!?]*$")
TAKE_CREATINE_RE = re.compile(r"\b(?:take|drink|have|tag|drik)\s+(?:(?:your|my|the|some|din|min)\s+)?(?:creatine|kreatin)\b"
                              r"|^\s*(?:creatine|kreatin)\W*$", re.IGNORECASE)
UP_RE = re.compile(r"\b(?:(?:get|getting) (?:yourself )?(?:up|out of bed)|wak(?:e|ing)(?: up)?|out of bed|rise and shine"
                   r"|stå op|vågn(?: op)?)\b")
UP_FILL = {"time", "to", "now", "sir", "please", "it", "is", "it's", "its", "you", "need", "should", "must", "have", "got",
           "the", "a", "day", "already", "and", "good", "morning", "afternoon", "hey", "come", "on", "of", "bed", "your",
           "start", "today", "for"}
CREATINE_LOOK_S = 60
CANCELLED_LOOK_S = 60
PUSH_AGAIN_S = 30
PUSH_AGAIN_MOST_S = 300
NOT_HOME_S = 300

_lock = threading.RLock()


def on(value):
    return settings.is_on(value)


def config():
    return {
        "speak": on(settings.get("reminders.speak") or settings.DEFAULTS.get("reminders.speak", "on")),
        "active_min": proactive.config()["active_min"],
        "night": str(settings.get("proactive.night") or ""),
    }


def parse_client(client_id):
    """(reminder id, due epoch) from the reminder service's client id, or None for anything else."""
    found = CLIENT_RE.match(str(client_id or ""))
    if not found:
        return None
    return int(found.group(1)), int(found.group(2))


def load(path=None):
    try:
        found = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        return {"entries": {}}
    if not isinstance(found, dict) or not isinstance(found.get("entries"), dict):
        return {"entries": {}}
    return found


def save(state, path=None):
    path = Path(path or STATE)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)
    except OSError:
        logger.exception("could not keep the due reminders")


def update(change, path=None):
    with _lock:
        state = load(path)
        out = change(state)
        save(state, path)
        return out


def prune(state, now):
    entries = state["entries"]
    keep = sorted(entries.items(), key=lambda kv: float(kv[1].get("at") or 0))
    keep = [(k, v) for k, v in keep if now - float(v.get("at") or 0) <= KEEP_S or v.get("state") == "waiting"]
    state["entries"] = dict(keep[-KEEP_MOST:])


def entry(client_id, path=None):
    return load(path)["entries"].get(str(client_id))


def own_rows():
    from .modules import reminders

    try:
        reply = reminders.run(["list", "--all"])
    except Exception:
        logger.exception("could not read the reminders")
        return {}
    rows = reply.get("result") or [] if reply.get("ok") else []
    return {row.get("id"): row for row in rows if isinstance(row, dict)}


def own_row(reminder_id):
    """The reminder as the remind CLI holds it, for its own words and its kind; {} when unread."""
    return own_rows().get(reminder_id, {})


def home_only(found):
    """Whether a reminder is only for when he is home, as it is set now, else as it was when it came due."""
    return bool(own_row(found.get("reminder")).get("home_only", found.get("home_only")))


def kept_for_home(found):
    """Whether it must stay quiet now because he is not known to be home. Asks his phone, so never on the loop."""
    from . import athome

    return home_only(found) and not athome.is_home()


def called_off(client_id):
    """What he changed while his phone was asked: "cancelled", "anywhere" for one that may come wherever he is
    now, or ""."""
    row = own_row(parse_client(client_id)[0])
    if row.get("status") == "cancelled":
        return "cancelled"
    return "anywhere" if row.get("home_only") is False else ""


def moment_of(found):
    """When a reminder came due: what its words were written for."""
    return float(found.get("due") or found.get("at") or 0)


def own_words(found):
    return str(found.get("text") or found.get("said") or "").strip()


def passed(found, now):
    """Whether a reminder's words are over, so none of them may reach him any more."""
    return moments.over(own_words(found), moment_of(found), now, ZONE)


def after_words(text, due, now, repeats=False, path=None):
    """The one question to ask after a reminder whose moment passed, for its ledger entry: {"follow": {...}}. {} for one
    that needs none, a repeating one, or an event another reminder already leaves the same question about."""
    from . import checkins

    found = None if repeats or checkins.creatine_reminder(text) else moments.follow_up(text, due, ZONE)
    if found is None:
        return {}
    question, start = found
    for other in load(path)["entries"].values():
        same = other.get("follow") or {}
        if same.get("text") == question and abs(float(same.get("from") or 0) - start) < FOLLOW_KEEP_S:
            return {}
    until = max(start, due) + FOLLOW_KEEP_S
    return {"follow": {"text": question, "from": start, "until": until}} if now < until else {}


def follow_ups(now=None, path=None):
    """The entries with a question left to ask about what has been, oldest first."""
    now = time.time() if now is None else now
    out = [dict(f) for f in load(path)["entries"].values() if f.get("follow") and not f["follow"].get("closed")
           and float(f["follow"]["from"]) <= now < float(f["follow"]["until"])]
    return sorted(out, key=lambda f: float(f["follow"]["from"]))


def just_asked(now=None, path=None):
    """Whether a question about what has been was put to him so lately that he may be answering it."""
    now = time.time() if now is None else now
    return any(now - float((f.get("follow") or {}).get("asked_at") or 0) <= REPLY_S for f in load(path)["entries"].values())


def still_open(client_id, path=None):
    """The entry while it has no answer and its question is pending, else None."""
    return next((found for found in open_ones(path=path) if found["client_id"] == client_id), None)


def arrive(client_id, said, now=None, path=None, at_home=False, late=False):
    """late: the service says its moment has passed, and said is the question it leaves. A due reminder from the reminder service. Its ledger entry and question, made once per client id:
    a retry or a restart gets the same ones back. None for a notify that is not a due reminder, the word
    about a task that came too late to run among them."""
    from . import questions

    parsed = parse_client(client_id)
    if parsed is None:
        return None
    now = time.time() if now is None else now
    found = entry(client_id, path)
    if found is not None:
        return found
    reminder_id, due = parsed
    row = own_row(reminder_id)
    if row.get("kind") == "task":
        return None
    text = str(row.get("text") or "").strip() or " ".join(str(said or "").split())
    repeats = str(row.get("repeats") or "once") != "once"
    kept_as = {"client_id": str(client_id), "reminder": reminder_id, "due": due, "text": text, "said": str(said or ""), "at": now,
               **({"repeats": True} if repeats else {}), **({"home_only": True} if at_home else {})}
    if late or moments.over(text, due, now, ZONE):
        return arrive_late(kept_as, now, path, asks=late and not row)
    asked = questions.ask(f"{CONV}-{reminder_id}-{due}", {
        "header": LINES["header"], "question": moments.lasting(text, due, ZONE)[:300], "allow_text": True, "harmless": True,
        "options": [{"label": label} for label in LABELS], "recommended": None,
    }, now=now, ttl_s=QUESTION_TTL_S, action={"kind": KIND, "client_id": str(client_id)}, origin="reminder")
    made = {**kept_as, "question": asked["id"], "state": "waiting"}

    def kept(state):
        prune(state, now)
        earlier = state["entries"].get(str(client_id))
        if earlier is not None:
            return earlier
        state["entries"][str(client_id)] = made
        return made

    out = update(kept, path)
    if out is not made:
        questions.cancel(question_id=asked["id"])
        return out
    replace_earlier(made, path)
    return out


def arrive_late(made, now, path=None, asks=False):
    """One whose moment passed before it got here, the Pi down or the reminder held: noted, with nothing to show,
    say or ping but the question it may leave. asks: the reminder could not be read, so what the service sent is
    that question."""
    made = {**made, "question": "", "state": "settled", "answer": PASSED, "why": PASSED_WHY,
            **after_words(made["text"], made["due"], now, made.get("repeats"), path)}
    if asks:
        start = now + moments.SETTLE_S
        made["follow"] = {"text": made["text"], "from": start, "until": start + FOLLOW_KEEP_S}

    def kept(state):
        prune(state, now)
        return state["entries"].setdefault(made["client_id"], made)

    out = update(kept, path)
    if out is made:
        replace_earlier(made, path)
        logger.info("reminder %s came too late to be said: %s", made["reminder"], PASSED_WHY)
    return out


def skipped(found):
    """Whether arrive() took a reminder only to note that it came too late."""
    return bool(found) and found.get("answer") == PASSED and not found.get("question")


def replace_earlier(made, path=None):
    """A repeating reminder keeps one card: the occurrence before, still unanswered, goes."""
    from . import questions

    for found in load(path)["entries"].values():
        if found["client_id"] == made["client_id"] or found.get("reminder") != made["reminder"] or found.get("answer"):
            continue
        asked = questions.get(found.get("question") or "")
        if asked is None or asked.get("state") != "pending":
            continue
        questions.cancel(question_id=asked["id"])
        fields = {"answer": "unanswered"}
        if found.get("state") == "waiting":
            fields.update(state="settled", why="it came due again before it was said")
        note(found["client_id"], path, **fields)
        if found.get("shown_at"):
            drop_card(found)


def on_question(question, path=None):
    from . import duty

    if duty.is_standby():
        return
    action = question.get("action") or {}
    if action.get("kind") != KIND or question.get("state") not in ("cancelled", "expired"):
        return
    found = entry(action.get("client_id"), path)
    if found is None or found.get("answer") or found.get("question") != question.get("id"):
        return
    fields = {"answer": "cleared" if question["state"] == "cancelled" else "unanswered"}
    if found.get("state") == "waiting":
        fields.update(state="settled", why=f"the card was {question['state']} before it was said")
    note(found["client_id"], path, **fields)
    if found.get("shown_at"):
        drop_card(found)


def open_ones(now=None, path=None):
    """The due reminders still asking for him, oldest first."""
    from . import questions

    out = []
    for found in load(path)["entries"].values():
        if found.get("answer"):
            continue
        asked = questions.get(found.get("question") or "", now)
        if asked is not None and asked.get("state") == "pending":
            out.append(dict(found))
    return sorted(out, key=lambda f: float(f.get("at") or 0))


def open_note(now=None, path=None):
    """What a turn is told about them, so a "done" said at any time and on any channel can settle one."""
    now = time.time() if now is None else now
    found = [f for f in open_ones(now, path) if not passed(f, now)][-NOTE_MOST:]
    listed = "; ".join(f'{f["question"]} (came due {local_time(f.get("at") or 0)}): '
                       f'"{" ".join(worded(f, now).split())[:NOTE_TEXT]}"' for f in found)
    return LINES["note"].format(open=listed) if found else ""


def card_question(show, now=None):
    """The question id behind a reminder's card while that question is still open; "" for anything else."""
    from . import questions

    kind, _, question_id = str(show or "").partition("-")
    if kind != KIND or not question_id:
        return ""
    asked = questions.get(question_id, now)
    return question_id if asked and asked.get("state") == "pending" else ""


def only_up(text):
    """Whether a reminder asks nothing of him but to get up."""
    low = " ".join(str(text or "").replace("’", "'").lower().split())
    rest = UP_RE.sub(" ", low)
    return rest != low and all(word in UP_FILL for word in WORD_RE.findall(rest))


def gets_up(found):
    """A wake-up: only_up, and due in the hours he wakes, so a "get up" break later in the day stays."""
    return only_up(found.get("text")) and dt.datetime.fromtimestamp(float(found.get("at") or 0), ZONE).hour in UP_HOURS


def still_in_bed(text):
    """A line that says he is not up yet."""
    words = plain(text)
    return reply_choice(text)[0] == SNOOZE or NOT_YET in set(zip(words, words[1:]))


def close(found, answer, why, now, path=None, **more):
    """Settles a reminder the hub can tell is over, with no line about it."""
    from . import questions

    fields = {"answer": answer, "answered_at": now, **more}
    if found.get("state") == "waiting":
        fields.update(state="settled", why=why)
    note(found["client_id"], path, **fields)
    questions.cancel(question_id=found["question"], now=now)
    if found.get("shown_at"):
        drop_card(found)


def bring_back(now=None, path=None):
    """The open ones to put to him at the desk once more: never said because he was away, or said LATE_S ago
    with no answer, and after them the questions left by those whose moment has passed. hub/waiting.py picks the
    moment. A creatine one has the creatine check-in instead."""
    from . import checkins

    now = time.time() if now is None else now
    out = []
    for found in open_ones(now, path):
        if found.get("again_at") or checkins.creatine_reminder(found.get("text")):
            continue
        if now < float(found.get("not_home_until") or 0):
            continue
        if not gets_up(found) and (passed(found, now) or day_over(found, now)):
            continue
        if gets_up(found) and now - float(found.get("at") or 0) < AWAKE_S:
            continue
        late = found.get("state") == "spoken" and now - float(found.get("spoken_at") or now) >= LATE_S
        if late or found.get("state") == "away":
            out.append(found)
    return out + [f for f in follow_ups(now, path) if now >= float(f.get("not_home_until") or 0)]


def day_over(found, now):
    """A repeating reminder is offered on the day it came and no later: its next time is close."""
    return bool(found.get("repeats")) and moments.day_over(found.get("at") or now, now, ZONE)


def raised(found, now):
    """What bringing one up again is about: its question about what has been, else its own words."""
    if found.get("answer") == PASSED and found.get("follow"):
        return found["follow"]["text"]
    return worded(found, now)


def ask_after(found, now, path=None):
    """Asks the question a passed reminder left, once. No card: what he says to it is a turn like any other, so
    the line goes in the conversation for the brain to read. Let go when he already spoke of it."""
    from . import deliver, personas, waiting

    client_id, follow = found["client_id"], found["follow"]
    if waiting.just_talked({"id": client_id, "title": "", "text": follow["text"]}, now, now - float(follow["from"]) + moments.SETTLE_S):
        note(client_id, path, follow=dict(follow, closed="he spoke of it himself"))
        return None
    if kept_for_home(found):
        note(client_id, path, not_home_until=now + NOT_HOME_S)
        return None
    said = say(follow["text"], f"{client_id}-after")
    if not said.get("ok"):
        logger.info("reminder %s: its question was not asked yet: %s", found.get("reminder"), said.get("why"))
        return False
    note(client_id, path, follow=dict(follow, closed="asked", asked_at=now))
    deliver.store(follow["text"], KIND, meta={"pushed": False, "persona": personas.DIABLO})
    personas.spoke(personas.DIABLO)
    logger.info("reminder %s: asked how it went at the desk", found.get("reminder"))
    return True


def say_again(client_id, now=None, path=None):
    """Says one of bring_back's, with its card. True when said, False when the ears would not, None when it
    is no longer one to say. The reply window opens again, so "done" answers it. A wake-up is closed instead:
    he is at the desk."""
    from . import personas

    now = time.time() if now is None else now
    found = next((f for f in bring_back(now, path) if f["client_id"] == client_id), None)
    if found is None:
        return None
    if found.get("answer") == PASSED:
        return ask_after(found, now, path)
    if gets_up(found):
        close(found, "up", "he was already up", now, path)
        return None
    if kept_for_home(found):
        note(client_id, path, not_home_until=now + NOT_HOME_S)
        return None
    if still_open(client_id, path) is None:
        return None
    text, stays = shown_text(found, now), shown_text(found, now, stays=True)
    said = say(LINES["again"].format(text=text), f"{client_id}-again")
    if not said.get("ok"):
        logger.info("reminder %s not said again yet: %s", found.get("reminder"), said.get("why"))
        return False
    show_card(found, stays)
    note(client_id, path, state="spoken", spoken_at=now, again_at=now, shown_at=found.get("shown_at") or now, why=None)
    personas.spoke(personas.DIABLO)
    logger.info("reminder %s brought up again at the desk", found.get("reminder"))
    return True


def question_block(found):
    from . import questions

    asked = questions.get((found or {}).get("question") or "")
    return questions.public(asked) if asked else None


def note(client_id, path=None, **fields):
    def changed(state):
        found = state["entries"].get(str(client_id))
        if found is None:
            return None
        found.update(fields)
        return dict(found)

    return update(changed, path)


def words(found, now):
    """What to say or ping for an entry. The reminder service closes a repeating one with when it comes next
    ("tomorrow"), true on the day it came due: on a later day that line is worded again, or left out."""
    said = str(found.get("said") or found.get("text") or "")
    if now - moment_of(found) >= LATE_S:
        said = HOUR_RE.sub("", said)
    if day_of(now) == day_of(found.get("at") or now) or not NEXT_RE.search(said):
        return said
    coming = own_row(found.get("reminder")).get("next_words")
    return NEXT_RE.sub("", said) + (f"\n\nI shall remind you again {coming}." if coming else "")


def look_now(now):
    """How the moment is read when the loop has not read it this tick."""
    return lambda: _loop.moment(now)


def worded(found, now, stays=False):
    """The reminder's own words as the clock has them now. stays is for a card, which must hold while time runs."""
    text = moments.lasting(own_words(found), moment_of(found), ZONE) if stays else own_words(found)
    return moments.now_words(text, moment_of(found), now, ZONE)


def shown_text(found, now, look=None, stays=False):
    """The reminder's own words, true to the clock and fitted to the moment, for the card and the line said again."""
    text = worded(found, now, stays)
    text = text if text == own_words(found) else moments.capital(text)
    return reminderfit.fit_now(text, look or look_now(now), now)


def as_now(found, said, now=None):
    """The line the app keeps, with the reminder's own words as the clock has them when it gets there."""
    text = own_words(found)
    return said.replace(text, worded(found, time.time() if now is None else now), 1) if text and text in said else said


def delivered(found, said, now, look=None):
    """What to say or ping, fitted to the moment. The reminder service wraps the reminder's own words in a
    line of its own, so those words are fitted once and put back in it, and the card says the same."""
    look = look or look_now(now)
    text = str(found.get("text") or "").strip()
    if text and text in said:
        return said.replace(text, shown_text(found, now, look), 1)
    tail = NEXT_RE.search(said)
    body = said[:tail.start()] if tail else said
    body = moments.now_words(body, float(found.get("at") or now), now, ZONE)
    return reminderfit.fit_now(body, look, now) + (said[tail.start():] if tail else "")


def day_of(at):
    return dt.datetime.fromtimestamp(float(at), ZONE).date()


async def push(client_id, send, path=None):
    """The phone ping: the notify command the bedtime nudge uses, once per entry."""
    found = entry(client_id, path)
    if found is None or found.get("pushed") or passed(found, time.time()):
        return found
    return await ping(found, send, path)


async def ping(found, send, path=None, now=None):
    client_id, tries = found["client_id"], int((found.get("pushed") or {}).get("tries") or 0) + 1
    note(client_id, path, pushed={"state": "sending", "at": time.time(), "tries": tries})
    now = time.time() if now is None else now
    said = await asyncio.to_thread(words, found, now)
    said = await asyncio.to_thread(delivered, found, said, now)
    text = " ".join(said.split())[:PUSH_TEXT]
    try:
        buttons = {"question": found["question"], "choices": list(LABELS)} if found.get("question") else {}
        answer = await send({"op": "notify", "title": LINES["push_title"], "text": text, "label": "reminder", **buttons})
    except Exception as error:
        logger.warning("reminder %s: the phone ping failed: %s", found.get("reminder"), error)
        answer = {"state": "failed", "detail": str(error)[:200]}
    answer = answer if isinstance(answer, dict) else {}
    state = answer.get("state")
    if state == "done":
        pushed = "shown"
    elif state == "pending" and answer.get("claimed"):
        pushed = "shown"
    elif state == "pending" or (state == "expired" and not answer.get("claimed")):
        pushed = "queued"
    else:
        pushed = "failed"
    detail = str(answer.get("detail") or "")[:200]
    logger.info("reminder %s: phone ping %s %s", found.get("reminder"), pushed, detail)
    command = {"command": answer["id"]} if pushed == "queued" and answer.get("id") else {}
    return note(client_id, path, pushed={"state": pushed, "at": time.time(), "tries": tries, **command,
                                         **({"detail": detail} if detail else {})})


async def ping_again(send, now=None, path=None):
    """The pings no phone picked up, sent again while the reminder is unanswered: an asleep or offline phone
    drops one after seconds, so it would never ring. One the phone took after all counts as shown."""
    from . import questions
    from .modules import phone

    now = time.time() if now is None else now
    for found in load(path)["entries"].values():
        pushed = found.get("pushed") or {}
        if pushed.get("state") != "queued" or found.get("answer"):
            continue
        record = phone.queue.get(pushed.get("command"))
        if record is not None and record["claimed"] is not None:
            note(found["client_id"], path, pushed={"state": "shown", "at": float(record["claimed"]), "tries": pushed.get("tries")})
            continue
        if record is not None and now <= record["expires"]:
            continue
        if now - float(pushed.get("at") or 0) < min(PUSH_AGAIN_MOST_S, PUSH_AGAIN_S * 2 ** (int(pushed.get("tries") or 1) - 1)):
            continue
        asked = questions.get(found.get("question") or "", now)
        if asked is None or asked.get("state") != "pending":
            continue
        if passed(found, now) or day_over(found, now):
            continue
        if await asyncio.to_thread(kept_for_home, found):
            note(found["client_id"], path, pushed=dict(pushed, at=now, tries=int(pushed.get("tries") or 1) + 1))
            continue
        if still_open(found["client_id"], path) is not None:
            await ping(found, send, path, now)


def recover(path=None):
    """After a restart, a phone ping that was cut off is kept as unsure and not sent again."""
    def fixed(state):
        for found in state["entries"].values():
            if (found.get("pushed") or {}).get("state") == "sending":
                found["pushed"] = dict(found["pushed"], state="unsure")

    update(fixed, path)


def presence(ctx, cfg, now, last_spoken_s=None):
    """"desk", "away" or "still" (unlocked, the ears on, but no sign of him lately) from what the hub
    knows. A conversation with the ears is the desk, whatever the pointer does."""
    ears, age = ctx.get("ears"), ctx.get("ears_age")
    if age is None or age > EARS_FRESH_S or not ears or ears in EARS_AWAY:
        return "away"
    if ctx.get("screen") == "locked":
        return "away"
    if ears != "asleep":
        return "desk"
    window = cfg["active_min"] * 60
    idle = (ctx.get("desk") or {}).get("idle_s")
    if idle is not None and idle <= window:
        return "desk"
    if last_spoken_s is not None and last_spoken_s <= window:
        return "desk"
    return "still"


def holds(ctx, cfg, now, moment=None):
    """Why the ears may not say a due reminder right now; empty when they may."""
    out = []
    if not cfg["speak"]:
        out.append("spoken reminders are off")
    if ctx.get("guests"):
        out.append("guests are over")
    if ctx.get("streaming"):
        out.append("streamer mode is on")
    if ctx.get("screen") != "unlocked":
        out.append(f"the screen is {ctx.get('screen') or 'unknown'}")
    ears = ctx.get("ears")
    if ears != "asleep":
        out.append(f"the ears are {ears or 'not reporting'}")
    desk = ctx.get("desk") or {}
    if desk.get("call"):
        out.append(f"he is in a call ({desk['call']})")
    if desk.get("dictating"):
        out.append("he is dictating")
    idle = desk.get("idle_s")
    if proactive.at_night(cfg["night"], moment or dt.datetime.fromtimestamp(now)):
        if idle is None or idle > NIGHT_ACTIVE_S:
            out.append("it is night")
    return out


def card(found, text=None):
    return {"id": f"reminder-{found['question']}", "kind": KIND, "title": LINES["header"], "big": "",
            "lines": [text or found.get("text") or found.get("said") or ""], "ttl": float(CARD_TTL_S),
            "question": found["question"], "choices": list(LABELS), "dismiss": DISMISS}


def show_card(found, text=None):
    from . import events

    events.publish({"kind": "screen", "card": card(found, text), "size": "small"})


def drop_card(found):
    """The desktop card down, in the screen store too, once the reminder is settled."""
    from . import events, onscreen

    card_id = f"reminder-{found.get('question')}"
    try:
        for item in onscreen.items():
            full = onscreen.get(item["id"]) or {}
            if str(full.get("show") or "") == card_id:
                onscreen.hide(item["id"])
                return
    except Exception:
        logger.exception("could not find the reminder card in the screen store")
    events.publish({"kind": "screen", "drop": card_id})


def say(line, key):
    return proactive.desk_call(["say", line], persona="diablo", key=key)


def last_spoken_s(now):
    """Seconds since his last spoken line at the desk, or None."""
    from . import db

    try:
        rows = db.messages_since(now - 3600, limit=200)
    except Exception:
        return None
    times = [float(m["ts"]) for m in rows if m.get("source") == "voice" and m.get("role") == "user" and m.get("ts")
             and (((m.get("meta") or {}).get("origin") or {}).get("client") or "ears") == "ears"]
    return max(0.0, now - max(times)) if times else None


class Loop:
    def __init__(self, path=None):
        self.path = path
        self.desk = proactive.Desk()
        self.probed_at = 0.0
        self.snapshot = {}
        self.recovered = False
        self.looking = {}
        self.creatine_at = 0.0
        self.cancelled_at = 0.0
        self.last = {}
        self.reading = threading.Lock()

    def context(self, now):
        """What the loop reads of the desk. The tick, a phone ping and a line said again can each ask, from
        their own threads, so one reads at a time."""
        with self.reading:
            return self.read(now)

    def read(self, now):
        from . import character, lockguard, selfrestart, streamer

        ears = selfrestart.ears_view()
        ctx = {"guests": character.guests(), "streaming": streamer.on(), "ears": ears["state"], "ears_age": ears["age"]}
        if ears["age"] is None or ears["age"] > EARS_FRESH_S or not ears["state"] or ears["state"] in EARS_AWAY:
            return dict(ctx, screen=None, desk={})
        ctx["screen"] = lockguard.screen()
        if now - self.probed_at >= PROBE_S:
            self.snapshot = self.desk.observe(proactive.desk_call(["probe"]), now, gap_s=3 * PROBE_S)
            self.probed_at = now
        ctx["desk"] = self.snapshot
        return ctx

    def moment(self, now, ctx=None, where=None):
        """The moment a reminder is worded for (reminderfit.scene): the desk only while he is at it."""
        if ctx is None:
            ctx = self.context(now)
        if where is None:
            where = presence(ctx, config(), now, last_spoken_s(now))
        return reminderfit.scene(where, ctx.get("desk"), reminderfit.phone_scene(now))

    def settle(self, waiting, now):
        """Entries whose question was answered elsewhere, or expired, stop waiting."""
        from . import questions

        left = []
        for found in waiting:
            asked = questions.get(found.get("question") or "", now)
            if asked is not None and asked.get("state") == "pending":
                left.append(found)
                continue
            gone = (asked or {}).get("state") or "gone"
            held = f", held because {found['why']}" if found.get("why") else ""
            note(found["client_id"], self.path, state="settled", why=f"the card was {gone} before it was said{held}")
            if found.get("shown_at"):
                drop_card(found)
        return left

    def tick(self, now=None):
        """Synchronous, in a worker thread. The client id it said, or None."""
        now = time.time() if now is None else now
        if not self.recovered:
            recover(self.path)
            self.recovered = True
        try:
            self.drop_creatine(now)
        except Exception:
            logger.exception("could not check whether the creatine is taken")
        try:
            self.drop_cancelled(now)
        except Exception:
            logger.exception("could not check for cancelled reminders")
        try:
            self.drop_woken(now)
        except Exception:
            logger.exception("could not check for reminders to get up")
        try:
            self.drop_passed(now)
        except Exception:
            logger.exception("could not check for reminders whose moment has passed")
        cfg = config()
        waiting = [dict(f) for f in load(self.path)["entries"].values() if f.get("state") == "waiting"]
        waiting = self.settle(sorted(waiting, key=lambda f: float(f.get("at") or 0)), now)
        self.last = {"at": now, "waiting": len(waiting)}
        if not waiting:
            return None
        ctx = self.context(now)
        where = presence(ctx, cfg, now, last_spoken_s(now))
        why = holds(ctx, cfg, now)
        self.last.update(where=where, why=why)
        for found in waiting:
            since = self.looking.get(found["client_id"])
            if since is None or since[0] != where:
                since = self.looking[found["client_id"]] = (where, now)
            if where != "desk":
                looked = now - since[1]
                if not found.get("seen_desk_at") and looked > (AWAY_GRACE_S if where == "away" else STILL_S):
                    note(found["client_id"], self.path, state="away", why="he was away from the desk")
                continue
            if ctx.get("guests") or ctx.get("streaming"):
                note(found["client_id"], self.path, why="guests are over" if ctx.get("guests") else "streamer mode is on")
                continue
            look = lambda: self.moment(now, ctx, where)
            if not found.get("shown_at"):
                show_card(found, shown_text(found, now, look, stays=True))
                found = note(found["client_id"], self.path, shown_at=now, seen_desk_at=found.get("seen_desk_at") or now)
            elif not found.get("seen_desk_at"):
                found = note(found["client_id"], self.path, seen_desk_at=now)
            if why:
                note(found["client_id"], self.path, why=", ".join(why))
                continue
            if self.speak(found, now, look):
                return found["client_id"]
            return None
        return None

    def drop_cancelled(self, now):
        found_open = open_ones(now, self.path)
        if not found_open or now - self.cancelled_at < CANCELLED_LOOK_S:
            return
        self.cancelled_at = now
        rows = own_rows()
        for found in found_open:
            if rows.get(found.get("reminder"), {}).get("status") == "cancelled":
                close(found, "cancelled", "the reminder was cancelled", now, self.path)

    def drop_creatine(self, now):
        """Creatine he took after its reminder came due: the reminder is done, whichever voice he told."""
        from . import checkins

        found_open = [f for f in open_ones(now, self.path) if checkins.creatine_reminder(f.get("text"))]
        if not found_open:
            return
        if all(f.get("state") != "waiting" for f in found_open) and now - self.creatine_at < CREATINE_LOOK_S:
            return
        self.creatine_at = now
        if not checkins.creatine_done(now):
            return
        for found in found_open:
            close(found, "done", checkins.TAKEN_WHY, now, self.path)
            logger.info("reminder %s settled: %s", found.get("reminder"), checkins.TAKEN_WHY)

    def drop_woken(self, now):
        """A wake-up is over once he has said or typed something AWAKE_S or more after it came due."""
        from . import db

        found_open = [f for f in open_ones(now, self.path) if now - float(f.get("at") or 0) >= AWAKE_S and gets_up(f)]
        if not found_open:
            return
        since = min(float(f["at"]) for f in found_open) + AWAKE_S
        lines = [float(m["ts"]) for m in db.messages_since(since)
                 if m.get("ts") and m["ts"] <= now and m.get("role") == "user" and origins.is_turn(m)
                 and not still_in_bed(m.get("text"))]
        for found in found_open:
            if any(at >= float(found["at"]) + AWAKE_S for at in lines):
                close(found, "up", "he was already up", now, self.path)
                logger.info("reminder %s settled: he is up", found.get("reminder"))

    def drop_passed(self, now):
        """The ones whose moment has passed, and yesterday's of a repeating one, go with their cards. One he can
        still answer by voice stays for that long. What the creatine one asks holds all day."""
        from . import checkins

        for found in open_ones(now, self.path):
            if found.get("spoken_at") and now - float(found["spoken_at"]) <= REPLY_S:
                continue
            if passed(found, now):
                left = after_words(own_words(found), moment_of(found), now, found.get("repeats"), self.path)
                close(found, PASSED, PASSED_WHY, now, self.path, **left)
            elif day_over(found, now) and not checkins.creatine_reminder(found.get("text")):
                close(found, PASSED, "its day was over", now, self.path)
            else:
                continue
            logger.info("reminder %s settled: its moment has passed", found.get("reminder"))

    def speak(self, found, now, look=None):
        from . import personas

        if passed(found, now) or not self.settle([found], now):
            return False
        said = say(delivered(found, words(found, now), now, look or (lambda: self.moment(now))), found["client_id"])
        if not said.get("ok"):
            note(found["client_id"], self.path, why=f"the ears refused: {said.get('why')}")
            logger.info("reminder %s not said yet: %s", found.get("reminder"), said.get("why"))
            return False
        note(found["client_id"], self.path, state="spoken", spoken_at=now, why=None)
        personas.spoke(personas.DIABLO)
        logger.info("reminder %s said at the desk", found.get("reminder"))
        return True


def awaiting_reply(now=None, path=None, text=""):
    """The question of the reminder said last, while its reply window is open and it is still pending. None
    when he was asked something since, or when text is a bare yes or ok and any other question is open."""
    from . import questions

    now = time.time() if now is None else now
    spoken = [f for f in load(path)["entries"].values()
              if f.get("spoken_at") and not f.get("answer") and now - float(f["spoken_at"]) <= REPLY_S]
    for found in sorted(spoken, key=lambda f: float(f["spoken_at"]), reverse=True):
        asked = questions.get(found.get("question") or "", now)
        if asked is not None and asked.get("state") == "pending":
            others = [q for q in questions.live(now=now) if (q.get("action") or {}).get("kind") != KIND
                      and not str(q.get("conv") or "").startswith("web-")]
            if any(questions.stamp(q) > float(found["spoken_at"]) for q in others) or (others and vague(text)):
                return None
            return asked
    return None


def plain(text):
    low = proactive.WAKE_RE.sub("", " ".join(str(text or "").replace("’", "'").lower().split()), count=1)
    return WORD_RE.findall(low)


def _amount(raw):
    raw = raw.strip().replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        pass
    words = raw.replace("-", " ").split()
    if len(words) == 2 and words[0] in TENS and words[1] in NUMBERS:
        return NUMBERS[words[0]] + NUMBERS[words[1]]
    for word in reversed(words):
        if word in NUMBERS:
            return NUMBERS[word]
    return None


def snooze_minutes(text):
    """The time named in a reply ("in ten minutes", "half an hour", "2 hours") in whole minutes, or None."""
    low = " ".join(str(text or "").lower().split())
    if re.search(r"\bago\b", low):
        return None
    if HOUR_HALF_RE.search(low):
        return 90
    if HALF_HOUR_RE.search(low):
        return 30
    if QUARTER_RE.search(low):
        return 15
    found = DURATION_RE.search(low)
    if not found:
        return None
    amount = _amount(found.group(1))
    if amount is None or amount <= 0:
        return None
    minutes = amount * 60 if found.group(2).startswith("h") else amount
    return int(max(1, min(SNOOZE_MAX_MIN, round(minutes))))


def reply_choice(text):
    """A spoken or typed answer to a reminder: (option index, minutes or None), or (None, None). Every word
    has to belong to the answer, so a line with a subject of its own ("stop the music", "remind me to
    call in two hours") is the brain's."""
    words = plain(text)
    if not words or len(words) > SNOOZE_REPLY_WORDS:
        return None, None
    minutes = snooze_minutes(text)
    if minutes is not None:
        low = " ".join(str(text).replace("’", "'").lower().split())
        rest = plain(SPAN_RE.sub(" ", low))
        if all(w in SNOOZE_FILL for w in rest) or (NO_OPEN.intersection(words[:3]) and AGAIN_RE.search(low)):
            return SNOOZE, minutes
        return None, None
    if len(words) > REPLY_WORDS:
        return None, None
    if str(text).strip().endswith("?") and not {"remind", "snooze"}.intersection(words):
        return None, None
    if all(w in SNOOZE_FILL for w in words) and (NOT_YET in set(zip(words, words[1:])) or SNOOZE_WORDS.intersection(words)):
        return SNOOZE, None
    if DONE_WORDS.intersection(words) and all(w in DONE_FILL for w in words):
        return DONE, None
    if DISMISS_WORDS.intersection(words) and all(w in DISMISS_FILL for w in words):
        return DISMISS, None
    return None, None


def vague(text):
    """A bare yes or ok, which fits any open question as well as a reminder."""
    words = plain(text)
    return bool(words) and all(w in VAGUE for w in words)


def minutes_words(minutes):
    minutes = int(minutes)
    if minutes % 60 == 0 and minutes >= 60:
        hours = minutes // 60
        return "an hour" if hours == 1 else f"{hours} hours"
    if minutes == 30:
        return "half an hour"
    if minutes == 90:
        return "an hour and a half"
    return "a minute" if minutes == 1 else f"{minutes} minutes"


def set_again(text, minutes, home_only=False):
    """A new reminder through the remind CLI. (id or None, the CLI's line)."""
    from .modules import reminders

    said = reminders.call("add_reminder", {"text": text, "due": f"+{int(minutes)}m", **({"home_only": True} if home_only else {})})
    if said.startswith("not set"):
        return None, said
    found = re.search(r"#(\d+)", said)
    return (int(found.group(1)) if found else None), said


def answer(question, now=None, path=None, again=None):
    """A pick or words on a reminder's card. The line to say back. Raises questions.Problem for words that
    are no answer and for a snooze that could not be stored, which puts the card back (deliver.answer_action)."""
    from . import questions

    now = time.time() if now is None else now
    action = question.get("action") or {}
    found = entry(action.get("client_id"), path)
    given = question.get("answer") or {}
    picked = (given.get("choices") or [None])[0]
    minutes = snooze_minutes(given.get("text"))
    if picked is None and given.get("text"):
        picked, spoken = reply_choice(given["text"])
        minutes = minutes or spoken
    if found is None:
        raise questions.Problem(410, "that reminder is gone")
    if picked is None:
        raise questions.Problem(422, LINES["nothing"])
    fields = {"answered_at": now}
    if picked == DONE:
        line, fields["answer"] = LINES["done"], "done"
        settle_creatine(found["text"], now, float(found.get("at") or now))
    elif picked == SNOOZE:
        minutes = int(minutes or SNOOZE_DEFAULT_MIN)
        words_then = moments.now_words(found["text"], moment_of(found), now + minutes * 60, ZONE, anew=True)
        made, said = (again or set_again)(words_then, minutes, **({"home_only": True} if home_only(found) else {}))
        if made is None and said.startswith("not set"):
            logger.warning("reminder %s could not be snoozed: %s", found.get("reminder"), said)
            raise questions.Problem(503, LINES["snooze_failed"].format(why=said.removeprefix("not set: ")))
        line = LINES["snoozed"].format(when=minutes_words(minutes))
        fields.update(answer="snoozed", snoozed_min=minutes, snoozed_to=made)
    else:
        line, fields["answer"] = LINES["dismissed"], "dismissed"
    if found.get("state") == "waiting":
        fields.update(state="settled", why="answered before it was said")
    note(found["client_id"], path, **fields)
    if found.get("shown_at"):
        drop_card(found)
    logger.info("reminder %s answered: %s", found.get("reminder"), fields["answer"])
    return line


def settle_creatine(text, now, due):
    """Done on a reminder to take creatine counts as the yes of the day it came due for the creatine
    check-in. One that only names it ("order more creatine") says nothing about that."""
    from . import checkins

    if TAKE_CREATINE_RE.search(str(text or "")):
        try:
            checkins.creatine_tick("reminder", now, due=due)
        except Exception:
            logger.exception("could not log the creatine reminder's done")


def local_time(at):
    return dt.datetime.fromtimestamp(float(at), ZONE).strftime("%H:%M")


def outcome(found):
    """One entry in words for list_reminders: what was said, shown, pushed and answered."""
    parts = []
    if found.get("spoken_at"):
        parts.append(f"spoken at the desk {local_time(found['spoken_at'])}")
    elif found.get("state") == "waiting":
        parts.append("waiting to be said" + (f": {found['why']}" if found.get("why") else ""))
    else:
        parts.append("not spoken" + (f": {found['why']}" if found.get("why") else ""))
    if found.get("shown_at"):
        parts.append(f"shown on the desktop {local_time(found['shown_at'])}")
    pushed = found.get("pushed") or {}
    if pushed:
        words = {"shown": "pushed to the phone", "queued": "phone out of reach, still pinging it", "failed": "phone ping failed",
                 "sending": "phone ping sending", "unsure": "phone ping cut off by a restart"}
        parts.append(words.get(pushed.get("state"), "phone ping " + str(pushed.get("state")))
                     + (f" ({pushed['detail']})" if pushed.get("detail") and pushed.get("state") != "shown" else ""))
    else:
        parts.append("not pushed to the phone")
    if found.get("answer"):
        answered = found["answer"]
        if answered == "snoozed":
            answered = f"snoozed {found.get('snoozed_min')} min" + (f" to #{found['snoozed_to']}" if found.get("snoozed_to") else "")
        elif answered == "up":
            answered = "cleared, he was already up"
        elif answered == PASSED:
            follow = found.get("follow") or {}
            answered = "closed, its moment had passed" + (f", asked after it {local_time(follow['asked_at'])}" if follow.get("asked_at") else "")
        parts.append(answered)
    return ", ".join(parts)


def outcomes(path=None):
    """The newest entry's outcome per reminder id."""
    out = {}
    for found in sorted(load(path)["entries"].values(), key=lambda f: float(f.get("at") or 0)):
        if found.get("reminder") is not None:
            out[int(found["reminder"])] = outcome(found)
    return out


def annotate(message, path=None):
    """The remind CLI's list with each reminder's last outcome added after its status."""
    found = outcomes(path)
    if not found:
        return message
    lines = []
    for line in str(message or "").splitlines():
        head = re.match(r"^#(\d+) ", line)
        if head and int(head.group(1)) in found and ": " in line:
            status, text = line.split(": ", 1)
            line = f"{status} ({found[int(head.group(1))]}): {text}"
        lines.append(line)
    return "\n".join(lines)


def status():
    return _loop.last


_loop = Loop()


_pushes = set()


async def notice(told):
    """What the hub asks before it tells him something (hub/notices.py). A reminder may be held while he sleeps,
    be done already, wait until he is home or be past its moment. One that goes out gets its card and pings the phone."""
    from . import checkins, parts

    if told.kind != "reminder":
        return None
    ours = parse_client(told.client_id)
    first = bool(ours) and not told.passed and entry(told.client_id) is None
    if first and not told.mirror and not told.again:
        for hook in parts.hooks("reminder"):
            answer = await hook(told)
            if answer is not None:
                return answer
    if checkins.creatine_reminder(told.text) and await asyncio.to_thread(checkins.creatine_done):
        logger.info("a creatine reminder stayed quiet: he took it today")
        return {"skipped": checkins.TAKEN_WHY}
    if not ours:
        return None
    if told.home_only and first:
        from . import athome

        found = await asyncio.to_thread(athome.look)
        changed = await asyncio.to_thread(called_off, told.client_id)
        if changed == "cancelled" or (found["state"] != athome.HOME and changed != "anywhere"):
            return {"held": True, "why": found["why"], "retry_s": athome.RETRY_S.get(found["state"], athome.RETRY_S[athome.UNKNOWN])}
    due = await asyncio.to_thread(arrive, told.client_id, told.text, at_home=told.home_only, late=told.passed)
    if skipped(due):
        return {"skipped": due["why"]}
    if due:
        told.text = as_now(due, told.text)
        block = await asyncio.to_thread(question_block, due)
        if block:
            told.objects.append(block)
    if due is not None and not told.mirror:
        told.then.append(lambda: _ping_soon(told.client_id))
    return None


def _ping_soon(client_id):
    from .modules import phone

    pushing = asyncio.create_task(push(client_id, phone.send))
    _pushes.add(pushing)
    pushing.add_done_callback(_pushes.discard)


async def run():
    """What the hub starts: the desk look and the phone's second tries side by side, so a ping that waits
    on the phone never holds up a line."""
    from .modules import phone

    await asyncio.gather(
        every_tick(lambda: asyncio.to_thread(_loop.tick), "due reminder look failed"),
        every_tick(lambda: ping_again(phone.send), "could not ping the phone again"))


async def every_tick(look, failed):
    while True:
        try:
            await look()
        except Exception:
            logger.exception(failed)
        await asyncio.sleep(TICK_S)
