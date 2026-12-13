"""Spoken check-ins: Diablo and Milim speak up at his desk on their own, one short line at a time.

Marcus asked on 2026-12-09: "I'd love for you to audibly ask me things from now on. Have you eaten
today, this thing on GitHub happened, something in T3 needs your input. Make yourself useful
without me having to call for you."

Four kinds, each a switch under On his own (checkins.meal, checkins.github, checkins.t3, checkins.creatine):

    meal    Milim asks whether he has eaten once he is past his usual time without a real meal
            (meal_from): checkins.meal_grace_min minutes after the middle of when he ate on the last
            weeks' days (meals.usual), or after checkins.meal_usual while the log is too short to tell,
            and never within checkins.meal_gap_h hours of a real meal. Snacks and drinks never count as
            one; she may name them. Then at most every checkins.meal_again_min minutes and
            checkins.meal_daily_cap times a meal day (it rolls at 04:00, as the meal log does). A yes or
            no answers the card; anything longer ("I had a sandwich") goes to the brain, which logs it
            with meal_log.
    github  Diablo tells him about a failed CI run on the default branch of one of his own repos, an
            issue a stranger opened on one, or a person asking for his review. Pull request mail and
            his own activity never count, and neither does a failed run in Diablo's own repo, which is
            always fixed by a thread the self-test starts (hub/selftest.py). GitHub is read every checkins.github_poll_min minutes.
    t3      A watched T3 thread waits on his answer (hub/watch.py calls t3_waiting). Diablo says so even
            over a video, with the sound ducked, and offers to read it out. "Tell me" reads the question
            and its options; "option one" answers it in T3 with t3_pending_request.
    creatine
            Diablo asks once a day whether he took his creatine, checkins.creatine_buffer_min minutes after
            the desktop's ears first report on that day (days start at 04:00 in Copenhagen, like the meal
            log's, so a late night counts for the day before). A no sets one real reminder
            checkins.creatine_remind_min minutes on, or as many minutes as he names ("not yet, remind me in
            ten minutes"), which hub/duereminders.py says at the desk like any reminder he set himself.
            Every answer is appended to CREATINE_LOG. The day has one tick (creatine_done): a yes to the
            card, done on a reminder to take it, creatine in anything logged today, a line where Marcus says
            he took it, or a yes to a creatine question from either persona (creatine_evidence). The loop
            looks for it every minute, and the ask, its reminder, meal_status and a due creatine reminder
            (POST /v1/notify and hub/duereminders.py) all read it.

Every line passes one gate (blockers): the switch is on, he is at the desk with the screen unlocked
and the ears asleep, no turn runs, no question waits on him, no guests, no call, not dictating. Meal
and GitHub lines also need a recent touch of the desk and no fullscreen window, never come at night
(proactive.night), and wait proactive.after_turn_min minutes after the last turn of any conversation
with either persona. A meal line also waits while food came up in the last checkins.meal_talk_min
minutes: the words, or a meal or health tool in a reply (proactive.talk), so Milim never asks
whether he ate right after they talked about it. A T3 line may come over a fullscreen video, and at
night only while he is plainly working. Two check-ins are never closer than GAP_S apart.

The lines go through the ears like the music offer (voice/quiet.py say or tell), in the persona's own
voice: meals as Milim, the rest as Diablo. The cards are questions in proactive.CONV with an action of
kind proactive and a checkin field, so the chat path answers a short spoken reply with no brain turn
(hub/server.py proactive_turn) and hub/deliver.py runs a tap.
"""

import asyncio
import datetime as dt
import json
import logging
import os
import random
import re
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from . import personas, proactive, settings

logger = logging.getLogger(__name__)

KINDS = ("meal", "github", "t3", "creatine")
TALK_TOPIC = {"meal": "meal", "creatine": "creatine"}
PERSONA = {"meal": personas.MILIM, "github": personas.DIABLO, "t3": personas.DIABLO, "creatine": personas.DIABLO}
STATE = Path(os.environ.get("DIABLO_CHECKINS_STATE") or Path.home() / ".local" / "state" / "diablo" / "checkins.json")
CREATINE_LOG = Path(os.environ.get("DIABLO_CREATINE_LOG") or Path.home() / ".local" / "state" / "diablo" / "creatine.jsonl")
COPENHAGEN = ZoneInfo("Europe/Copenhagen")

TICK_S = 15
PROBE_S = 60
GAP_S = 120
OFFER_TTL_S = 600
EARS_FRESH_S = 60
EARS_AWAY = ("off", "untrained")
NIGHT_ACTIVE_S = 120
GITHUB_TTL_S = 3 * 3600
T3_TTL_S = 36 * 3600
SEEN_KEPT = 500
CI_FRESH_S = 6 * 3600
REPOS_PUSHED_S = 24 * 3600
REPOS_MAX = 8
TITLE_CHARS = 90
FAILED = ("failure", "timed_out", "startup_failure")
GITHUB_API = "https://api.github.com"
GITHUB_TIMEOUT_S = 15
RETRY_S = 120

LINES = {
    "meal": ("Just checking in, your last real meal was {since} ago, have you eaten yet?",
             "Quick check, it has been {since} since your last real meal, have you eaten yet?",
             "Hey, your last real meal was {since} ago, have you grabbed a proper meal yet?"),
    "meal_first": ("Quick check, have you had a proper meal yet today?",
                   "Hey, just checking in, have you grabbed a real meal today?"),
    "meal_light": ("Besides the {light}, your last real meal was {since} ago, have you had a proper meal yet?",
                   "I only see the {light} since your last real meal {since} ago, have you had a full meal yet?",
                   "Hey, other than the {light}, your last real meal was {since} ago, have you eaten a proper meal yet?"),
    "meal_yes": "Glad to hear it, what did you have?",
    "meal_no": "Go grab some food soon, even something small.",
    "review": "{who} requested your review on {repo}, {title}.",
    "issue": "{who} opened an issue on {repo}, {title}.",
    "ci": "{workflow} failed on {branch} in {repo}.",
    "t3": ("{title} in T3 waits on you, sir; will you look yourself, or shall I read it out?",
           "Pardon me, {title} in T3 needs your answer; will you look yourself, or shall I read it here?"),
    "t3_look": "Very well, I will leave it for you in T3.",
    "t3_gone": "That one is already settled.",
    "t3_approval": "It needs an approval, which only works in T3.",
    "t3_multi": "It takes more than one pick, which only works in T3.",
    "t3_many": "It has too many options to read out, so it is waiting in T3.",
    "t3_unread": "I could not read the question, so it is waiting in T3.",
    "t3_asks": "It asks: {question}",
    "t3_option": "Option {number}, {label}",
    "t3_recommended": "{option}, recommended",
    "t3_which": "Which shall it be?",
    "t3_done": "All settled; I answered {labels}.",
    "t3_failed": "My apologies, that did not go through; it is still waiting in T3.",
    "creatine": "Sir, did you remember to take your creatine today?",
    "creatine_again": "A reminder, as promised: your creatine. Have you taken it now?",
    "creatine_yes": "Very good.",
    "creatine_no": "Then I shall remind you in {when}.",
    "creatine_no_again": "Very well, I will leave it with you.",
    "creatine_reminder": "Time to take your creatine.",
}
HEADERS = {"meal": "Meals", "t3": "T3", "creatine": "Creatine"}
LABELS = {"meal": ("Yes, I ate", "Not yet"), "t3": ("Read it out", "I will look"), "creatine": ("Yes, I took it", "Not yet")}
NUMBERS = ("one", "two", "three", "four", "five", "six")

WORD_RE = re.compile(r"[a-z0-9æøå']+")
REPLY_WORDS = 10
LIGHT_CHARS = 40
LONG_AGO_S = 36 * 3600
YES_LOGGED_S = 180
NIGHT_LEAD_S = 1800
LOOK_WORDS = {"look", "myself", "later", "leave", "skip", "mine", "own"}
READ_WORDS = {"tell", "read", "here", "out", "aloud", "loud"}
YES_WORDS = {"yes", "yeah", "yep", "yup", "sure", "please", "ok", "okay", "go", "ahead", "alright", "ja"}
NO_WORDS = {"no", "nope", "nah", "nej"}
PICKS = {"one": 0, "first": 0, "1": 0, "two": 1, "second": 1, "2": 1, "three": 2, "third": 2, "3": 2,
         "four": 3, "fourth": 3, "4": 3, "five": 4, "fifth": 4, "5": 4, "six": 5, "sixth": 5, "6": 5}


def _number(key, low=0.0):
    try:
        return max(low, float(settings.get(key) or settings.DEFAULTS[key]))
    except (TypeError, ValueError):
        return float(settings.DEFAULTS[key])


def config():
    """The checkins.* settings, with the desk's activity window and the night from proactive.*."""
    return {
        "meal": proactive.on(settings.get("checkins.meal")),
        "github": proactive.on(settings.get("checkins.github")),
        "t3": proactive.on(settings.get("checkins.t3")),
        "creatine": proactive.on(settings.get("checkins.creatine")),
        "creatine_buffer_min": _number("checkins.creatine_buffer_min"),
        "creatine_remind_min": _number("checkins.creatine_remind_min", 1.0),
        "meal_usual": str(settings.get("checkins.meal_usual") or ""),
        "meal_grace_min": _number("checkins.meal_grace_min"),
        "meal_gap_h": _number("checkins.meal_gap_h", 1.0),
        "meal_again_min": _number("checkins.meal_again_min", 10.0),
        "meal_daily_cap": int(_number("checkins.meal_daily_cap", 1.0)),
        "github_poll_min": _number("checkins.github_poll_min", 1.0),
        "meal_talk_min": _number("checkins.meal_talk_min"),
        "after_turn_min": _number("proactive.after_turn_min"),
        "active_min": _number("proactive.active_min", 1.0),
        "night": str(settings.get("proactive.night") or ""),
    }


def view():
    cfg = config()
    return {kind: cfg[kind] for kind in KINDS}


def change(values):
    for kind in KINDS:
        if isinstance((values or {}).get(kind), bool):
            settings.set_setting(f"checkins.{kind}", "on" if values[kind] else "off")
    return view()


def blockers(kind, ctx, cfg, now, moment=None):
    """Every reason this kind may not speak right now, in words; empty when the moment is clear.

    ctx holds what the hub knows: guests, ears (state), ears_age, screen, busy, waiting, talk (what
    proactive.talk found in the recent conversation), and desk, the probe snapshot with idle_s (seconds
    since the pointer or focused window last moved, None until a move is seen), call, dictating and
    fullscreen. A T3 wait is urgent, so only the meal and GitHub lines hold back after a turn."""
    out = []
    if not cfg.get(kind):
        out.append(f"{kind} check-ins are off")
    if ctx.get("guests"):
        out.append("guests are over")
    ears, age = ctx.get("ears"), ctx.get("ears_age")
    if age is None or age > EARS_FRESH_S:
        out.append("the ears are not reporting")
    elif not ears or ears in EARS_AWAY:
        out.append(f"the ears are {ears or 'not reporting'}")
    elif ears != "asleep":
        out.append(f"the ears are {ears}")
    if ctx.get("screen") != "unlocked":
        out.append(f"the screen is {ctx.get('screen') or 'unknown'}")
    if ctx.get("busy"):
        out.append("a turn is running")
    if ctx.get("waiting"):
        out.append("a question already waits on him")
    desk = ctx.get("desk") or {}
    if "call" not in desk:
        out.append("the desk could not be read")
    if desk.get("call"):
        out.append(f"he is in a call ({desk['call']})")
    if desk.get("dictating"):
        out.append("he is dictating")
    idle = desk.get("idle_s")
    working = idle is not None and idle <= cfg["active_min"] * 60
    if kind != "t3":
        if desk.get("fullscreen"):
            out.append("a window is fullscreen")
        if not working:
            out.append("he has not touched the desk lately")
    if proactive.at_night(cfg["night"], moment or dt.datetime.fromtimestamp(now)):
        if kind != "t3" or idle is None or idle > NIGHT_ACTIVE_S:
            out.append("it is night")
    if kind != "t3":
        out += proactive.talk_blockers(ctx.get("talk"), cfg.get("after_turn_min", 0), TALK_TOPIC.get(kind))
    return out


def meal_day(now):
    from .modules import meals

    return dt.datetime.fromtimestamp(meals.day_start(now)).date().isoformat()


def usual_minutes(cfg, now):
    """When he usually eats, in minutes after the meal day's start: from the log, else checkins.meal_usual."""
    from .modules import meals

    found = meals.usual(now)
    if found is not None:
        return found
    for spec in (cfg.get("meal_usual"), settings.DEFAULTS["checkins.meal_usual"]):
        try:
            clock = dt.datetime.strptime(str(spec).strip(), "%H:%M")
        except ValueError:
            continue
        return (clock.hour * 60 + clock.minute - meals.DAY_ROLL_H * 60) % 1440


def meal_from(last_meal, cfg, now):
    """The moment from which an ask about food makes sense: past his usual time on the first meal day
    whose usual time comes meal_gap_h hours or more after his last real meal. Nobody asks in the night, so a
    moment that falls in it moves back to his usual time, and at the latest to half an hour before it begins."""
    from .modules import meals

    usual = dt.timedelta(minutes=usual_minutes(cfg, now))
    grace = dt.timedelta(minutes=cfg["meal_grace_min"])
    start = dt.datetime.fromtimestamp(meals.day_start(now))
    while True:
        slot = start + usual + grace
        if proactive.at_night(cfg["night"], slot):
            night = dt.datetime.combine(start.date(), dt.datetime.strptime(cfg["night"].split("-")[0].strip(), "%H:%M").time())
            if start < night <= slot:
                slot = min(start + usual, night - dt.timedelta(seconds=NIGHT_LEAD_S))
        if last_meal is None or slot.timestamp() - last_meal >= cfg["meal_gap_h"] * 3600:
            return slot.timestamp()
        start += dt.timedelta(days=1)


def meal_last(record, now):
    """When he last had a real meal: the newest one logged, or a bare yes to Milim when that is later."""
    from .modules import meals

    latest = meals.last(now)
    return max(filter(None, (latest and latest["ts"], said_yes(record))), default=None)


def said_yes(record):
    """When he last told Milim he had eaten, or None once what he logged right after was no real meal."""
    from . import db
    from .modules import meals

    at = float((record or {}).get("ate_at") or 0)
    if not at:
        return None
    told = [meals.shape(row) for row in db.meals(since=at - meals.MAX_AGO_MIN * 60, until=at + YES_LOGGED_S)
            if at <= float(row["created"] or 0) <= at + YES_LOGGED_S and not meals.imported(row)]
    return None if told and all(m["kind"] != meals.MEAL for m in told) else at


def meal_due(last_meal, record, cfg, now):
    """Why Milim does not ask about food now, or None when she should. last_meal is when he last had a real
    meal or None (meal_last), record the meal check-in's stored state."""
    record = record or {}
    if record.get("question"):
        return "an ask is still open"
    begins = meal_from(last_meal, cfg, now)
    if now < begins:
        return f"no ask before {dt.datetime.fromtimestamp(begins):%a %H:%M}"
    asked = float(record.get("asked_at") or 0)
    if asked and now - asked < cfg["meal_again_min"] * 60:
        return "asked a short while ago"
    if record.get("day") == meal_day(now) and int(record.get("count") or 0) >= cfg["meal_daily_cap"]:
        return "today's asks are used up"
    return None


def creatine_day(now):
    """The day a moment belongs to for the creatine tick: Copenhagen's date, with the day starting when the
    meal log's does, so 01:30 still counts for the day before."""
    from .modules.meals import DAY_ROLL_H

    return (dt.datetime.fromtimestamp(now, COPENHAGEN) - dt.timedelta(hours=DAY_ROLL_H)).date().isoformat()


def creatine_day_start(now):
    from .modules.meals import DAY_ROLL_H

    day = dt.date.fromisoformat(creatine_day(now))
    return dt.datetime.combine(day, dt.time(DAY_ROLL_H), COPENHAGEN).timestamp()


def creatine_named(text):
    return bool(CREATINE_RE.search(str(text or "")))


def clauses(text):
    return [part for part in CLAUSE_RE.findall(str(text or "")) if part.strip()]


def denied(clause):
    low = clause.lower()
    return bool(NEGATIVE_RE.search(low))


def asks_himself(clause):
    words = plain(clause)
    return "?" in clause or (len(words) > 1 and words[0] in CREATINE_ASKS and words[1] in ("i", "you", "we"))


def creatine_taken(text):
    """Whether a line of his says he took creatine: a clause where a word of taking goes with creatine
    ("took my creatine", "matcha with creatine", "creatine is done"), and that clause is no question,
    no no and no plan."""
    for clause in clauses(text):
        if not creatine_named(clause) or asks_himself(clause) or denied(clause):
            continue
        if TOOK_RE.search(clause.lower()):
            return True
    return False


def creatine_asked(text):
    """Whether a persona's line asks if he took creatine, not just anything about creatine."""
    return any("?" in clause and creatine_named(clause) and TAKE_RE.search(clause.lower()) for clause in clauses(text))


def creatine_yes(text):
    """A reply that says yes to a creatine question: a short yes (creatine_choice) or a line that opens
    with a yes and has no no in it ("Yes, with my matcha")."""
    if creatine_choice(text) == 0:
        return True
    words = plain(text)
    if not words or denied(str(text)):
        return False
    return words[0] in CREATINE_YES_OPEN or tuple(words[:2]) in CREATINE_I_DID


def meal_has_creatine(meal):
    found = " ".join([str(meal.get("text") or ""), str(meal.get("what") or ""), json.dumps(meal.get("items") or [])])
    return creatine_named(found) and not MEAL_WITHOUT_RE.search(found)


def creatine_evidence(now, messages=None, meals_today=None):
    """How he already let either persona know he took creatine today, or None: "meal" when a meal logged
    since the day started names it, "said" when a line of his says so or answers yes to a creatine
    question the same persona asked. Lines no person wrote (a scheduled task, a T3 event, a check-in
    card) do not count."""
    from . import db
    from .modules import meals

    start = creatine_day_start(now)
    if meals_today is None:
        meals_today = [meals.shape(row) for row in db.meals(since=start, until=now)]
    if any(meal_has_creatine(meal) for meal in meals_today):
        return "meal"
    if messages is None:
        messages = db.messages_since(start, limit=CREATINE_SCAN)
    asked = {}
    for message in messages:
        if message.get("ts") is not None and message["ts"] > now or not proactive.is_turn(message):
            continue
        who = personas.of((message.get("meta") or {}).get("persona"))
        text = message.get("text")
        if message.get("role") == "user":
            if creatine_taken(text) or (asked.get(who) and creatine_yes(text)):
                return "said"
            asked[who] = False
        elif message.get("role") == "assistant":
            asked[who] = creatine_asked(text)
    return None


def creatine_done(now=None, path=None, keep=True):
    """How today's creatine got its tick ("card", "reminder", "meal" or "said"), or None while he has not taken it as
    far as either voice knows. Evidence found here is kept, so the day is settled for both voices, and a
    tick from the meal log goes again when the entry was taken off or corrected. keep off only reads: the
    house tools run in a process of their own, and the state and the cards belong to the hub's."""
    now = time.time() if now is None else now
    day = creatine_day(now)
    record = load(path).get("creatine") or {}
    ticked = record.get("taken") if record.get("day") == day else None
    if ticked and ticked != "meal":
        return ticked
    source = creatine_evidence(now)
    if not keep or ticked and source:
        return source
    if ticked:
        creatine_untick(now, path)
    elif source and (record.get("day") == day or not record.get("question")):
        creatine_tick(source, now, path)
    return source


def creatine_tick(source, now, path=None, due=None):
    """Marks the day as taken, once, and takes back an ask still on the screen. due is when the reminder he
    answered came due: the yes counts for that day, and one for a day already behind is only logged."""
    from . import questions

    day = creatine_day(now if due is None else due)
    out = {}

    def took(state):
        record = dict(state["creatine"])
        if str(record.get("day") or "") > day:
            out.update(day=day, reminder=True, question=None)
            return
        if record.get("day") != day:
            record = {"day": day}
        elif record.get("taken"):
            return
        record.pop("remind_at", None)
        out.update(day=record["day"], reminder=bool(record.get("reminded")), question=record.pop("question", None))
        record["taken"] = source
        state["creatine"] = record

    update(took, path)
    if not out:
        return
    if out["question"]:
        questions.cancel(question_id=out["question"], now=now)
    creatine_note({"day": out["day"], "at": now, "answer": "yes", "source": source, "reminder": out["reminder"]})
    logger.info("creatine settled by %s", source)


def creatine_untick(now, path=None):
    """The entry that ticked the day was wrong, so the day is open again."""
    out = {}

    def opened(state):
        record = dict(state["creatine"])
        if record.get("day") == creatine_day(now) and record.get("taken") == "meal":
            record.pop("taken")
            state["creatine"] = record
            out.update(day=record["day"], reminder=bool(record.get("reminded")))

    update(opened, path)
    if out:
        creatine_note({"day": out["day"], "at": now, "answer": "withdrawn", "source": "meal", "reminder": out["reminder"]})


def creatine_reminder(text):
    """Whether a due reminder asks for nothing but taking his creatine, under the words the reminder service
    puts around it. Anything more in it, such as buying some or a second errand, makes it one he still needs."""
    said = str(text or "").replace("’", "'").split("\n\n")
    body = said[1] if len(said) > 1 and said[0].startswith(REMINDER_LATE) else said[0]
    body = REMINDER_OPENING_RE.sub("", body, count=1)
    words = WORD_RE.findall(body.lower())
    return creatine_named(body) and "?" not in body and all(word in CREATINE_REMINDER_WORDS or word.isdigit() for word in words)


def creatine_seen(record, up, now):
    """The creatine record after one look at the desktop. The first look on a new day that finds the
    ears reporting starts that day's record, timed from then; until then the old day's record stays, and
    so does one whose card is still open, so an answer after 04:00 counts for the day it was asked on."""
    record = dict(record or {})
    day = creatine_day(now)
    if record.get("day") != day and up and not record.get("question"):
        record = {"day": day, "up_at": now}
    elif record.get("day") == day and up and not record.get("up_at"):
        record["up_at"] = now
    return record


def creatine_due(record, cfg, now):
    """Why Diablo does not ask about creatine now, or None when he should."""
    record = record or {}
    if record.get("day") != creatine_day(now):
        return "the desktop has not come up today"
    if record.get("taken"):
        return TAKEN_WHY
    if record.get("question"):
        return "an ask is still open"
    if not record.get("up_at"):
        return "the desktop has not come up today"
    remind = float(record.get("remind_at") or 0)
    if remind:
        return None if now >= remind else "the reminder is not due yet"
    if record.get("asked_at"):
        return "asked today already"
    since = now - float(record.get("up_at") or now)
    if since < cfg["creatine_buffer_min"] * 60:
        return f"the desktop came up {round(since)} s ago"
    return None


def creatine_note(entry):
    path = Path(CREATINE_LOG)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as out:
            out.write(json.dumps(entry) + "\n")
    except OSError:
        logger.exception("could not log the creatine answer")


def creatine_log(days=30, now=None):
    """The logged creatine answers of the last days, oldest first. A line that cannot be read is skipped."""
    now = time.time() if now is None else now
    try:
        lines = Path(CREATINE_LOG).read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            entry = json.loads(line)
            recent = now - float(entry.get("at") or 0) <= days * 86400
        except (ValueError, TypeError, AttributeError):
            continue
        if recent:
            out.append(entry)
    return out


def since_words(seconds):
    hours = seconds / 3600
    if hours < 1.5:
        return "about an hour"
    if hours < 24:
        return f"about {NUMBER_WORDS.get(round(hours), str(round(hours)))} hours"
    return "more than a day"


NUMBER_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
                11: "eleven", 12: "twelve"}


def light_names(names):
    """The snacks and drinks since his last meal as they go inside a sentence ("salted peanuts and iced
    latte"), or None when there are none, more than two, or they are too long to say."""
    names = list(dict.fromkeys(name if name[1:2].isupper() else name[:1].lower() + name[1:] for name in names or ()))
    said = " and ".join(names)
    return said if 0 < len(names) <= 2 and len(said) <= LIGHT_CHARS else None


def meal_line(last_meal, now, rng=random, light=()):
    """Milim's line: how long since his last real meal, naming the snacks and drinks since then when they
    are few."""
    if last_meal is None or now - last_meal >= LONG_AGO_S:
        return rng.choice(LINES["meal_first"])
    light = light_names(light)
    line = rng.choice(LINES["meal_light" if light else "meal"])
    return line.format(since=since_words(now - last_meal), light=light)


def short(text, limit=TITLE_CHARS):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "..."


def is_bot(user):
    user = user or {}
    return user.get("type") == "Bot" or str(user.get("login") or "").endswith("[bot]")


def repo_name(full):
    return str(full or "").rsplit("/", 1)[-1]


def repo_of_url(url):
    parts = str(url or "").split("/repos/", 1)[-1].split("/")
    return parts[1] if len(parts) > 1 else ""


def own_ci(event):
    """A queued line about a failed run in Diablo's own repo, which the self-test has fixed
    instead of telling him. It goes by the line, since one queued by an older hub carries nothing else that names the repo."""
    from . import autoship

    return (str(event.get("key") or "").startswith("ci:")
            and str(event.get("line") or "").endswith(f" in {repo_name(autoship.REPO)}."))


def github_events(me, get, now, own=()):
    """What on GitHub is worth a line right now, as {"key", "line"}: review requests from a person,
    issues a stranger opened on his repos, and the newest run of a workflow on a repo's default branch
    when it failed, except in Diablo's own repo. get(path, params) returns the decoded JSON or raises.
    Pull requests otherwise, bots and his own doing never count."""
    from . import autoship

    mine = {me.lower(), *(login.lower() for login in own)}
    out = []
    found = get("/search/issues", {"q": f"is:pr is:open archived:false review-requested:{me}", "per_page": 20})
    for item in (found or {}).get("items") or []:
        user = item.get("user") or {}
        if is_bot(user) or str(user.get("login") or "").lower() in mine:
            continue
        out.append({"key": f"review:{item.get('html_url')}", "line": LINES["review"].format(
            who=user.get("login") or "someone", repo=repo_of_url(item.get("repository_url")), title=short(item.get("title")))})
    since = dt.datetime.fromtimestamp(now - 2 * 86400, dt.timezone.utc).strftime("%Y-%m-%d")
    found = get("/search/issues", {"q": f"is:issue user:{me} -author:{me} created:>={since}", "per_page": 20})
    for item in (found or {}).get("items") or []:
        user = item.get("user") or {}
        if is_bot(user) or str(user.get("login") or "").lower() in mine:
            continue
        out.append({"key": f"issue:{item.get('html_url')}", "line": LINES["issue"].format(
            who=user.get("login") or "someone", repo=repo_of_url(item.get("repository_url")), title=short(item.get("title")))})
    repos = get("/user/repos", {"affiliation": "owner", "sort": "pushed", "per_page": 20}) or []
    recent = [repo for repo in repos if isinstance(repo, dict) and not repo.get("fork") and not repo.get("archived")
              and now - watch_time(repo.get("pushed_at")) <= REPOS_PUSHED_S][:REPOS_MAX]
    for repo in recent:
        if repo["full_name"].lower() == autoship.REPO.lower():
            continue
        branch = repo.get("default_branch") or "main"
        runs = (get(f"/repos/{repo['full_name']}/actions/runs", {"branch": branch, "per_page": 20}) or {}).get("workflow_runs") or []
        newest = {}
        for run in runs:
            if run.get("status") == "completed" and run.get("workflow_id") not in newest:
                newest[run.get("workflow_id")] = run
        for run in newest.values():
            if run.get("conclusion") in FAILED and now - watch_time(run.get("updated_at")) <= CI_FRESH_S:
                out.append({"key": f"ci:{run.get('id')}", "line": LINES["ci"].format(
                    workflow=short(run.get("name") or "CI", 40), branch=branch, repo=repo_name(repo["full_name"]))})
    return out


def watch_time(value):
    from .watch import parse_time

    return parse_time(value)


def github_get(path, params=None):
    import httpx

    from . import releases

    response = httpx.get(GITHUB_API + path, params=params or {}, headers=releases._headers(), timeout=GITHUB_TIMEOUT_S)
    response.raise_for_status()
    return response.json()


def plain(text):
    low = proactive.WAKE_RE.sub("", " ".join(str(text or "").replace("’", "'").lower().split()), count=1)
    return WORD_RE.findall(personas.strip_name(low).lower())


def t3_choice(text):
    """0 to have the question read out, 1 when he will look himself, None for anything else."""
    words = plain(text)
    if not words or len(words) > REPLY_WORDS:
        return None
    if LOOK_WORDS.intersection(words) and not READ_WORDS.intersection(words):
        return 1
    if READ_WORDS.intersection(words) or YES_WORDS.intersection(words):
        return 0
    if NO_WORDS.intersection(words):
        return 1
    return None


def pick_choice(text, labels, recommended=None):
    """The option he picked by voice ("option one", "the second", "the recommended one", or its label),
    or None."""
    words = plain(text)
    if not words or len(words) > REPLY_WORDS:
        return None
    numbered = [PICKS[word] for word in words if word in PICKS and word != "one"]
    if numbered:
        return numbered[0] if numbered[0] < len(labels) else None
    if "last" in words and labels:
        return len(labels) - 1
    if ("recommended" in words or "recommend" in words) and recommended is not None:
        return recommended
    said = f" {' '.join(words)} "
    hits = [i for i, label in enumerate(labels) if WORD_RE.findall(label.lower())
            and f" {' '.join(WORD_RE.findall(label.lower()))} " in said]
    if len(hits) == 1:
        return hits[0]
    return 0 if "one" in words and labels else None


MEAL_YES = {"yes", "yeah", "yep", "yup", "ja", "i", "have", "did", "already", "eaten", "ate", "just", "had", "something"}
MEAL_YES_KEYS = {"yes", "yeah", "yep", "yup", "ja", "have", "did", "already", "eaten", "ate"}
MEAL_NO = {"no", "nope", "nah", "not", "yet", "i", "haven't", "havent", "have", "nothing", "really", "nej", "ikke", "endnu",
           "thanks", "eaten", "eat", "had", "anything", "today"}
MEAL_NO_KEYS = {"no", "nope", "nah", "not", "haven't", "havent", "nothing", "nej", "ikke"}


def meal_choice(text):
    """0 for a bare yes, 1 for a bare no, None for anything that names food, which the brain logs."""
    words = plain(text)
    if not words or len(words) > 6:
        return None
    if MEAL_NO_KEYS.intersection(words) and all(w in MEAL_NO for w in words):
        return 1
    if MEAL_YES_KEYS.intersection(words) and all(w in MEAL_YES for w in words):
        return 0
    return None


CREATINE_YES_KEYS = {"yes", "yeah", "yep", "yup", "ja", "sure", "took", "taken", "done", "already"}
CREATINE_NO_KEYS = {"no", "nope", "nah", "not", "haven't", "havent", "didn't", "didnt", "forgot", "nej", "ikke"}
CREATINE_WORDS = CREATINE_YES_KEYS | CREATINE_NO_KEYS | {
    "i", "i've", "ive", "i'll", "it", "my", "creatine", "just", "this", "morning", "earlier", "today", "of", "course",
    "sir", "thanks", "thank", "you", "have", "did", "will", "take", "now", "yet", "to", "do", "oops", "soon", "later",
    "so", "the", "go", "ago", "a", "while", "endnu", "and", "okay", "ok"}
CREATINE_I_DID = (("i", "did"), ("i", "have"), ("i", "do"))
CREATINE_RE = re.compile(r"\b(?:creatine|kreatin)\b", re.IGNORECASE)
CREATINE_WORD = r"(?:creatine|kreatin)"
TOOK_VERBS = r"(?:took|taken|had|drank|drunk|mixed|tog|taget|drak|drukket)"
GAP = r"(?:\s+(?!(?:about|question|questions|reading|read|info|on|regarding|for|no|any|enough|without)\b)[\w'-]+){0,4}?"
TOOK_RE = re.compile(
    rf"\b{TOOK_VERBS}\b{GAP}\s+{CREATINE_WORD}\b"
    rf"|\bdid\s+(?:my|the|today's)\s+{CREATINE_WORD}\b"
    rf"|\b{CREATINE_WORD}\b(?:\s+\w+){{0,2}}?\s+(?:taken|done|er\s+taget)\b")
TAKE_RE = re.compile(r"\b(?:take|taken|took|had|have|remember|tage|taget)\b")
NEGATIVE_RE = re.compile(
    r"\b(?:no|not|nope|nah|never|forgot|forget|forgotten|need|needs|should|remind|later|tomorrow|will|gonna|"
    r"want|wanna|buy|bought|order|ordered|ordering|nej|ikke|glemt|glemte|skal)\b|n't\b|'ll\b|\bgoing\s+to\b|"
    r"\b(?:out|ran|run|running)\s+(?:of|out)\b")
MEAL_WITHOUT_RE = re.compile(r"\b(?:no|without|uden|minus|skip(?:ped)?)\s+(?:\w+\s+)?(?:creatine|kreatin)\b|"
                             r"(?:creatine|kreatin)[\s-]*free\b", re.IGNORECASE)
CLAUSE_RE = re.compile(r"[^.,;!?]*(?:[.,;!?]+|$)")
CREATINE_ASKS = {"did", "have", "has", "do", "does", "should", "can", "could", "is", "was", "har"}
CREATINE_YES_OPEN = {"yes", "yeah", "yep", "yup", "ja", "sure", "already", "took", "taken", "absolutely", "definitely"}
CREATINE_SCAN = 5000
CREATINE_REMINDER_WORDS = {
    "creatine", "kreatin", "take", "taking", "taken", "took", "have", "your", "my", "the", "a", "of", "dose", "daily",
    "it", "it's", "is", "time", "for", "to", "today", "today's", "now", "and", "don't", "dont", "not", "do", "forget",
    "remember", "with", "water", "sir", "please", "g", "gram", "grams", "you", "tag", "dit", "din"}
REMINDER_LATE = "My apologies, this reminder arrives late."
REMINDER_OPENING_RE = re.compile(
    r"^(?:Pardon the interruption\. You asked me to remind you:|The hour you named has arrived\.|"
    r"As you requested, a gentle reminder:|A word, as promised\.)\s*")
TAKEN_WHY = "he already told us he took it today"


def creatine_choice(text):
    """0 for a short yes, 1 for a short no, None for anything else, which goes to the brain. A question
    back ("have I?") is never an answer, and a bare "did" or "have" only counts after an I."""
    if str(text or "").strip().endswith("?"):
        return None
    words = plain(text)
    if not words or len(words) > 10 or not all(w in CREATINE_WORDS for w in words):
        return None
    if CREATINE_NO_KEYS.intersection(words):
        return 1
    if CREATINE_YES_KEYS.intersection(words) or tuple(words[:2]) in CREATINE_I_DID:
        return 0
    return None


def reply_choice(question, text):
    """A short spoken or typed answer to one of these cards, as an option index, or None."""
    action = question.get("action") or {}
    kind = action.get("checkin")
    if kind == "meal":
        return meal_choice(text)
    if kind == "creatine":
        picked = creatine_choice(text)
        if picked is None:
            picked = creatine_snooze(question, text)
        return picked
    if kind == "t3":
        return t3_choice(text)
    if kind == "t3_pick":
        labels = [o.get("label") or "" for o in question.get("options") or []]
        return pick_choice(text, labels, action.get("recommended"))
    return None


_snoozes = {}


def creatine_snooze(question, text):
    """A no that names when to ask again ("not yet, remind me in ten minutes"): 1, with the minutes kept
    for creatine_answer. None for anything else, a line that opens with a yes among them."""
    from . import duereminders

    picked, minutes = duereminders.reply_choice(text)
    if picked != duereminders.SNOOZE or minutes is None or CREATINE_YES_OPEN.intersection(plain(text)[:1]):
        return None
    _snoozes[(question or {}).get("id")] = minutes
    return 1


def persona_of(question):
    kind = ((question or {}).get("action") or {}).get("checkin")
    return PERSONA.get("t3" if kind == "t3_pick" else kind, personas.DIABLO)


def load(path=None):
    try:
        found = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def save(state, path=None):
    path = Path(path or STATE)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)
    except OSError:
        logger.exception("could not keep the check-in state")


_lock = threading.Lock()


def update(change_state, path=None):
    with _lock:
        state = load(path)
        for key in ("meal", "github", "t3", "creatine"):
            state.setdefault(key, {})
        state["github"].setdefault("queue", [])
        state["github"].setdefault("seen", [])
        state["t3"].setdefault("queue", [])
        change_state(state)
        save(state, path)
        return state


def meal_asked_at(path=None):
    """When Milim last asked about food, so the desktop's meal card waits after her."""
    return float((load(path).get("meal") or {}).get("asked_at") or 0) or None


def meal_said_at(path=None):
    """When he last told Milim he had eaten without saying what, which counts as a meal for both askers."""
    return said_yes(load(path).get("meal"))


def meal_ask_from(now=None, path=None):
    """The moment from which the desktop's meal card may ask, the same one Milim waits for."""
    now = time.time() if now is None else now
    return meal_from(meal_last(load(path).get("meal"), now), config(), now)


def t3_waiting(watch, now=None, path=None):
    """A watched thread waits on his answer: queue a line about it, once per wait."""
    now = time.time() if now is None else now

    def queued(state):
        queue = [item for item in state["t3"]["queue"] if item.get("thread_id") != watch["thread_id"]]
        queue.append({"thread_id": watch["thread_id"], "env": watch.get("env") or "", "title": short(watch.get("title") or "A thread", 60),
                      "at": now})
        state["t3"]["queue"] = queue

    update(queued, path)


def still_waiting(thread_id):
    from . import db

    return any(w["thread_id"] == thread_id and w["state"] == "asking" for w in db.open_watches())


def say(line, persona, ask):
    return proactive.desk_call(["say" if ask else "tell", line], persona=persona)


def offer(kind, line, question, action, now):
    """Asks with a card and the ears. The question, or None when the ears could not say it."""
    from . import deliver, questions

    asked = questions.ask(proactive.CONV, {
        "header": HEADERS[kind], "question": question, "allow_text": False, "harmless": True,
        "options": [{"label": label} for label in LABELS[kind]], "recommended": None,
    }, now=now, ttl_s=OFFER_TTL_S, action=dict(action, kind=proactive.KIND, checkin=kind), origin="checkin")
    said = say(line, PERSONA[kind], True)
    if not said.get("ok"):
        questions.cancel(question_id=asked["id"])
        logger.info("check-in %s not said: %s", kind, said.get("why"))
        return None
    deliver.store(line, proactive.KIND, [questions.public(asked)], meta={"pushed": False, "persona": PERSONA[kind]})
    personas.spoke(PERSONA[kind])
    logger.info("check-in %s said", kind)
    return asked


def settle(record, question, now):
    """The meal record once its open card is known: closed when answered, expired or withdrawn."""
    record = dict(record or {})
    if record.get("question") and (question or {}).get("state") != "pending":
        record.pop("question", None)
    return record


class Loop:
    def __init__(self, path=None, get=None, rng=None):
        self.path = path
        self.get = get or github_get
        self.rng = rng or random.Random()
        self.desk = proactive.Desk()
        self.probed_at = 0.0
        self.snapshot = {}
        self.me = None
        self.last = {}
        self.failed = {}
        self.creatine_looked = 0.0

    def poll_github(self, cfg, now):
        """Reads GitHub when a look is due, outside the state lock, and queues what is new."""
        if now - float((load(self.path).get("github") or {}).get("polled_at") or 0) < cfg["github_poll_min"] * 60:
            return
        events = None
        try:
            if not self.me:
                self.me = str((self.get("/user", None) or {}).get("login") or "")
            if self.me:
                own = [x.strip() for x in str(settings.get("checkins.github_self") or "").split(",") if x.strip()]
                events = github_events(self.me, self.get, now, own)
        except Exception as error:
            logger.info("check-in: GitHub not readable: %s", error)

        def merged(state):
            state["github"]["polled_at"] = now
            if events is not None:
                self.merge_github(state["github"], events, now)

        update(merged, self.path)

    @staticmethod
    def merge_github(record, events, now):
        seen = set(record["seen"])
        fresh = [event for event in events if event["key"] not in seen]
        if record.get("seeded"):
            record["queue"] += [dict(event, at=now) for event in fresh]
        record["seeded"] = True
        record["seen"] = (record["seen"] + [event["key"] for event in fresh])[-SEEN_KEPT:]

    def candidates(self, state, cfg, now):
        """What could be said now, most pressing first: (kind, item)."""
        from . import questions
        from .modules import meals

        state["t3"]["queue"] = [i for i in state["t3"]["queue"] if now - i["at"] <= T3_TTL_S]
        state["github"]["queue"] = [i for i in state["github"]["queue"] if now - i["at"] <= GITHUB_TTL_S and not own_ci(i)]
        meal = state["meal"]
        if meal.get("question"):
            state["meal"] = meal = settle(meal, questions.get(meal["question"]), now)
        out = []
        if cfg["t3"]:
            out += [("t3", item) for item in state["t3"]["queue"]]
        else:
            state["t3"]["queue"] = []
        if cfg["github"]:
            out += [("github", item) for item in state["github"]["queue"]]
        else:
            state["github"]["queue"] = []
        if cfg["creatine"]:
            item = self.creatine_candidate(state, cfg, now)
            if item is not None:
                out.append(("creatine", item))
        if cfg["meal"]:
            last = meal_last(meal, now)
            reason = meal_due(last, meal, cfg, now)
            if reason is None:
                small = [m for m in meals.small_since(meals.last(now), now) if last is None or m["ts"] > last]
                out.append(("meal", {"last": last, "light": [m["what"] for m in reversed(small)]}))
            else:
                self.last["meal"] = reason
        return out

    def creatine_candidate(self, state, cfg, now):
        """Marks the day's first sight of the desktop and settles an ask left unanswered; the item to say
        when the ask is due, or None."""
        from . import questions, selfrestart

        record = dict(state["creatine"])
        if record.get("question"):
            found = questions.get(record["question"])
            gone = (found or {}).get("state")
            if gone != "pending":
                record.pop("question", None)
                if gone != "answered":
                    creatine_note({"day": record.get("day"), "at": now,
                                   "answer": "withdrawn" if gone == "cancelled" else "unanswered",
                                   "reminder": bool(record.get("reminded"))})
                    record.pop("remind_at", None)
        ears = selfrestart.ears_view()
        record = creatine_seen(record, ears["age"] is not None and ears["age"] <= EARS_FRESH_S, now)
        state["creatine"] = record
        reason = creatine_due(record, cfg, now)
        if reason is not None:
            self.last["creatine"] = reason
            return None
        return {"reminder": bool(record.get("remind_at"))}

    def context(self, now, need_probe, cfg=None):
        from . import brains, character, lockguard, selfrestart

        ears = selfrestart.ears_view()
        ctx = {"guests": character.guests(), "ears": ears["state"], "ears_age": ears["age"],
               "busy": brains.any_busy(), "waiting": proactive.waiting_on_him()}
        cheap = blockers("t3", dict(ctx, screen="unlocked", desk={"call": None, "idle_s": 0}), {"t3": True, "active_min": 1e9, "night": ""}, now)
        if cheap:
            return dict(ctx, screen=None, desk={}), cheap
        ctx["screen"] = lockguard.screen()
        cfg = cfg or config()
        ctx["talk"] = proactive.talk(now, max(cfg["after_turn_min"], cfg["meal_talk_min"]) * 60, tuple(TALK_TOPIC.values()))
        if need_probe or now - self.probed_at >= PROBE_S:
            self.snapshot = self.desk.observe(proactive.desk_call(["probe"]), now, gap_s=3 * PROBE_S)
            self.probed_at = now
        ctx["desk"] = self.snapshot
        return ctx, []

    def tick(self, now=None):
        """Synchronous, in a worker thread: one look, and at most one line. The kind said, or None."""
        now = time.time() if now is None else now
        cfg = config()
        self.last = {"at": now}
        work = {}

        if cfg["github"]:
            self.poll_github(cfg, now)

        def gather(state):
            work["items"] = self.candidates(state, cfg, now)
            work["said_at"] = float(state.get("said_at") or 0)

        if cfg["creatine"] and not 0 <= now - self.creatine_looked < PROBE_S:
            self.creatine_looked = now
            creatine_done(now, self.path)
        update(gather, self.path)
        items = work["items"]
        if not items:
            return None
        if now - work["said_at"] < GAP_S:
            self.last["why"] = ["a check-in was said a moment ago"]
            return None
        ctx, held = self.context(now, any(kind == "t3" for kind, _ in items), cfg)
        if held:
            self.last["why"] = held
            return None
        for kind, item in items:
            why = blockers(kind, ctx, cfg, now)
            if not why and now - self.failed.get(kind, 0) < RETRY_S:
                why = ["the ears refused it a moment ago"]
            if why:
                self.last.setdefault("held", {})[kind] = why
                continue
            if self.speak(kind, item, now):
                return kind
        return None

    def speak(self, kind, item, now):
        if kind == "t3":
            return self.speak_t3(item, now)
        if kind == "github":
            return self.speak_github(item, now)
        if kind == "creatine":
            return self.speak_creatine(item, now)
        return self.speak_meal(item, now)

    def speak_creatine(self, item, now):
        if creatine_done(now, self.path):
            self.last["creatine"] = TAKEN_WHY
            return False
        reminder = item.get("reminder")
        line = LINES["creatine_again" if reminder else "creatine"]
        asked = offer("creatine", line, "Did you take your creatine today?", {"decisions": ["yes", "no"]}, now)
        if asked is None:
            self.failed["creatine"] = now
            return False

        def asked_creatine(state):
            record = dict(state["creatine"])
            record.pop("remind_at", None)
            record.update(asked_at=now, question=asked["id"], reminded=bool(reminder or record.get("reminded")))
            state["creatine"] = record

        self.done(asked_creatine, now)
        return True

    def done(self, change_state, now):
        def wrapped(state):
            change_state(state)
            state["said_at"] = now

        update(wrapped, self.path)

    def speak_meal(self, item, now):
        line = meal_line(item.get("last"), now, self.rng, item.get("light"))
        asked = offer("meal", line, "Have you eaten?", {"decisions": ["yes", "no"]}, now)
        if asked is None:
            self.failed["meal"] = now
            return False
        day = meal_day(now)

        def asked_meal(state):
            record = dict(state["meal"])
            record["count"] = (int(record.get("count") or 0) if record.get("day") == day else 0) + 1
            record.update(day=day, asked_at=now, question=asked["id"])
            state["meal"] = record

        self.done(asked_meal, now)
        return True

    def speak_github(self, item, now):
        from . import deliver

        said = say(item["line"], personas.DIABLO, False)
        drop = said.get("ok") or not str(said.get("why") or "").startswith("busy")

        def dropped(state):
            state["github"]["queue"] = [i for i in state["github"]["queue"] if i.get("key") != item["key"]]

        if not said.get("ok"):
            self.failed["github"] = now
            logger.info("check-in github not said: %s", said.get("why"))
            if drop:
                update(dropped, self.path)
            return False
        deliver.store(item["line"], "github", meta={"pushed": False, "persona": personas.DIABLO})
        personas.spoke(personas.DIABLO)
        self.done(dropped, now)
        return True

    def speak_t3(self, item, now):
        def dropped(state):
            state["t3"]["queue"] = [i for i in state["t3"]["queue"] if i.get("thread_id") != item["thread_id"]]

        if not still_waiting(item["thread_id"]):
            update(dropped, self.path)
            return False
        line = self.rng.choice(LINES["t3"]).format(title=item["title"])
        asked = offer("t3", line, f"{item['title']} waits on you. Read it out here?",
                      {"env": item["env"], "thread_id": item["thread_id"], "title": item["title"],
                       "decisions": ["read", "look"]}, now)
        if asked is None:
            self.failed["t3"] = now
            return False
        self.done(dropped, now)
        return True


def read_request(env, thread_id):
    """The first pending question request of a thread: (request id, questions), or (None, reason)."""
    from . import t3link, tasks

    listed = t3link.call_tool(env, "t3_pending_request", {"action": "list", "threadId": thread_id}, 15)
    ids = [str(i) for i in (listed or {}).get("requestIds") or []] if isinstance(listed, dict) else []
    if not ids:
        return None, "approval" if still_waiting(thread_id) else "gone"
    body = t3link.call_tool(env, "t3_pending_request", {"action": "read", "threadId": thread_id, "requestId": ids[0]}, 15)
    if isinstance(body, dict) and isinstance(body.get("request"), dict):
        body = body["request"]
    raw = (body or {}).get("questions") if isinstance(body, dict) else None
    out = []
    for question in raw if isinstance(raw, list) else []:
        if not isinstance(question, dict):
            continue
        clean = tasks.clean_ask(dict(question, options=[]))
        options = [o if isinstance(o, dict) else {"label": o} for o in question.get("options") or []]
        raw = [str(o.get("label") or "") for o in options if str(o.get("label") or "").strip()]
        if not clean or not raw:
            return None, "unread"
        if question.get("multiSelect") is True or question.get("multi") is True:
            return None, "multi"
        if len(raw) > len(NUMBERS):
            return None, "many"
        marked = [i for i, label in enumerate(raw) if tasks.RECOMMENDED.search(label)]
        out.append({"id": str(question.get("id") or question.get("question") or ""), "question": clean["question"],
                    "header": clean["header"], "raw": raw,
                    "labels": [short(tasks.RECOMMENDED.sub("", label), 60) for label in raw],
                    "recommended": marked[0] if marked else None})
    return (ids[0], out) if out else (None, "unread")


def read_out(question):
    options = []
    for index, label in enumerate(question["labels"]):
        number = NUMBERS[index] if index < len(NUMBERS) else str(index + 1)
        option = LINES["t3_option"].format(number=number, label=label)
        options.append(LINES["t3_recommended"].format(option=option) if index == question.get("recommended") else option)
    asks = LINES["t3_asks"].format(question=question["question"].rstrip())
    if not asks.endswith((".", "?", "!")):
        asks += "."
    return " ".join([asks] + [o + "." for o in options] + [LINES["t3_which"]])


def pick_block(action, index):
    """The card for question number index of the request, and the line that reads it out."""
    from . import questions

    question = action["questions"][index]
    asked = questions.ask(proactive.CONV, {
        "header": question.get("header") or HEADERS["t3"], "question": question["question"], "allow_text": False,
        "options": [{"label": label} for label in question["labels"]], "recommended": question.get("recommended"),
    }, ttl_s=OFFER_TTL_S, action=dict(action, kind=proactive.KIND, checkin="t3_pick", index=index,
                                      recommended=question.get("recommended")), origin="checkin")
    return read_out(question), questions.public(asked)


def respond(env, thread_id, request_id, answers):
    from . import t3link

    try:
        t3link.call_tool(env, "t3_pending_request", {"action": "respond", "threadId": thread_id, "requestId": request_id,
                                                      "answers": answers}, 30)
    except Exception as error:
        logger.warning("check-in: answering %s on %s failed: %s", thread_id, env, error)
        return False
    return True


def answer(question, now=None, path=None):
    """A yes or no, or a pick, on one of these cards. The line to say back, or (line, question block)."""
    now = time.time() if now is None else now
    action = question.get("action") or {}
    kind = action.get("checkin")
    picked = ((question.get("answer") or {}).get("choices") or [None])[0]
    if picked is None:
        return "That did nothing."
    if kind == "meal":
        def closed(state):
            state["meal"].pop("question", None)
            if picked == 0:
                state["meal"]["ate_at"] = now

        update(closed, path)
        return LINES["meal_yes"] if picked == 0 else LINES["meal_no"]
    if kind == "creatine":
        return creatine_answer(picked, now, path, minutes=_snoozes.pop(question.get("id"), None))
    if kind == "t3":
        if picked != 0:
            return LINES["t3_look"]
        try:
            request_id, found = read_request(action["env"], action["thread_id"])
        except Exception as error:
            logger.info("check-in: request of %s not readable: %s", action.get("thread_id"), error)
            return LINES["t3_unread"]
        if request_id is None:
            return LINES["t3_" + found] if f"t3_{found}" in LINES else LINES["t3_unread"]
        base = {"env": action["env"], "thread_id": action["thread_id"], "title": action.get("title") or "",
                "request_id": request_id, "questions": found, "answers": {}}
        return pick_block(base, 0)
    if kind == "t3_pick":
        index = int(action.get("index") or 0)
        current = action["questions"][index]
        answers = dict(action.get("answers") or {})
        answers[current["id"]] = (current.get("raw") or current["labels"])[picked]
        if index + 1 < len(action["questions"]):
            return pick_block(dict(action, answers=answers), index + 1)
        if not respond(action["env"], action["thread_id"], action["request_id"], answers):
            return LINES["t3_failed"]
        spoken = [question["labels"][(question.get("raw") or question["labels"]).index(answers[question["id"]])]
                  for question in action["questions"]]
        return LINES["t3_done"].format(labels=", ".join(spoken))
    return "That did nothing."


def creatine_answer(picked, now, path=None, minutes=None, again=None):
    """Logs a yes or no to the creatine card and the line to say back. A first no sets one real reminder
    through the remind CLI (hub/duereminders.py says it at the desk and pings the phone), checkins.
    creatine_remind_min minutes on or the minutes he named; only when that fails does the check-in ask
    again itself."""
    from . import duereminders

    cfg = config()
    minutes = minutes or cfg["creatine_remind_min"]
    reminded = bool((load(path).get("creatine") or {}).get("reminded"))
    made, said = None, ""
    if picked == 1 and not reminded:
        made, said = (again or duereminders.set_again)(LINES["creatine_reminder"], minutes)
        if made is None and said.startswith("not set"):
            logger.warning("creatine: the reminder was not set (%s); asking again myself", said)
    out = {}

    def closed(state):
        record = dict(state["creatine"])
        record.pop("question", None)
        out["reminder"] = bool(record.get("reminded"))
        if picked == 1 and not out["reminder"]:
            if made is None and said.startswith("not set"):
                record["remind_at"] = now + minutes * 60
            else:
                record["reminded"] = True
                record["reminder_id"] = made
        record["answer"] = "yes" if picked == 0 else "no"
        if picked == 0:
            record["taken"] = "card"
        state["creatine"] = record
        out["day"] = record.get("day") or creatine_day(now)

    update(closed, path)
    creatine_note({"day": out["day"], "at": now, "answer": "yes" if picked == 0 else "no", "reminder": out["reminder"]})
    if picked == 0:
        return LINES["creatine_yes"]
    if out["reminder"]:
        return LINES["creatine_no_again"]
    return LINES["creatine_no"].format(when=minutes_words(minutes))


def minutes_words(minutes):
    minutes = round(minutes)
    if minutes == 30:
        return "half an hour"
    if minutes == 60:
        return "an hour"
    return f"{minutes} minutes" if minutes != 1 else "a minute"


_loop = Loop()


def status():
    return _loop.last


async def run():
    """The loop the hub starts: one look every TICK_S seconds, never two at once."""
    while True:
        try:
            await asyncio.to_thread(_loop.tick)
        except Exception:
            logger.exception("check-in look failed")
        await asyncio.sleep(TICK_S)
