"""Spoken check-ins: Diablo and Milim speak up at his desk on their own, one short line at a time.

The owner asked on 2026-12-09: "I'd love for you to audibly ask me things from now on. Have you eaten
today, this thing on GitHub happened, something in T3 needs your input. Make yourself useful
without me having to call for you."

Six kinds, each a switch under On his own (checkins.meal, checkins.github, checkins.github_builds, checkins.t3,
checkins.creatine, checkins.practice), all on but github_builds:

    meal    Milim asks whether he has eaten from the moment meal_from gives, the earliest of three:
            the schedule, checkins.meal_grace_min minutes after the middle of when he ate on the last
            weeks' days (meals.usual), or after checkins.meal_usual while the log is too short to tell,
            and never within checkins.meal_gap_h hours of a real meal; a long time without one,
            checkins.meal_long_h hours after his last real meal and checkins.meal_wake_h hours after he got
            up; and on a day he was up by checkins.meal_two_by, a second meal, checkins.meal_second_h hours
            after the first. So a recent meal keeps her on the schedule and a long gap brings her forward.
            When he got up (woke_at) is the end of the longest sleep his phone reported that day, else his
            first touch of the desk, message or start of the ears after a rest of checkins.meal_rest_h hours,
            else checkins.meal_wake is assumed. She never asks within checkins.meal_settle_h hours of it.
            Snacks and drinks never count as a meal; she may name them. Then at most every
            checkins.meal_again_min minutes and checkins.meal_daily_cap times a meal day, once more when a
            second meal is due (it rolls at 04:00, as the meal log does). A yes or no answers the card;
            anything longer ("I had a sandwich") goes to the brain, which logs it with meal_log. meal_status
            gives the brains the same moment (meal_ask_line), so neither voice asks before it in a chat.
    github  Diablo tells him about an issue a stranger opened on one of his own repos, or a person asking
            for his review. Pull request mail and his own activity never count. GitHub is read every
            checkins.github_poll_min minutes.
    github_builds
            Diablo tells him about a failed CI run on the default branch of one of his own repos. Off, no
            failed run reaches him: not here, not from GitHub's mail (hub/parts/mail/mailwords.py) and not
            from the self-test, and a line already queued is dropped. A run is still told as something that
            happened, for work he asked for that waits on it (hub/happened.py). A failed run in Diablo's own
            repo is never told here: a thread the self-test starts always fixes it (hub/parts/selftest/selftest.py).
    t3      A watched T3 thread waits on his answer, or the hub needs his word on one (hub/parts/desktop/waiting.py).
            Diablo asks it outright, options and all, even over a video with the sound ducked; "option one"
            answers it in T3 with t3_pending_request.
    creatine
            Diablo asks once a day whether he took his creatine, checkins.creatine_buffer_min minutes after
            the desktop's ears first report on that day (days start at 04:00 his time, like the meal
            log's, so a late night counts for the day before). A no sets one real reminder
            checkins.creatine_remind_min minutes on, or as many minutes as he names ("not yet, remind me in
            ten minutes"), which hub/parts/reminders/duereminders.py says at the desk like any reminder he set himself.
            Every answer is appended to CREATINE_LOG. The day has one tick (creatine_done): a yes to the
            card, done on a reminder to take it, creatine in anything logged today, a line where the owner says
            he took it, or a yes to a creatine question from either persona (creatine_evidence). The loop
            looks for it every minute, and the ask, its reminder, meal_status and a due creatine reminder
            (POST /v1/notify and hub/parts/reminders/duereminders.py) all read it.
    practice
            Diablo asks whether he has done his Japanese, a must of every day like the creatine, with the same
            day and the same real reminder after a no. The tick is practice's own
            (hub/parts/practice/daily.py): a finished session, or his word for it. His own reminders ask first, so
            the check-in waits until checkins.practice_from, and it does not ask while a session is open. Unlike the
            creatine it is never left at one no: until the day is ticked it asks again checkins.practice_again_min
            minutes after the reminder came, or after a card he left unanswered.

The same loop and gate ask the rest of what waits on him, his open questions and the task cards in
waiting, under a switch of their own (asks.desk, kind asks). hub/parts/desktop/waiting.py says which and when.

Every line passes one gate (blockers): the switch is on, he is at the desk with the screen unlocked
and the ears asleep, no turn runs, no question waits on him, no guests, no call, not dictating. Meal
and GitHub lines also need a recent touch of the desk and no fullscreen window, never come at night
(proactive.night), and wait proactive.after_turn_min minutes after the last turn of any conversation
with either persona. A meal line also waits while food came up in the last checkins.meal_talk_min
minutes: the words, or a meal or health tool in a reply (proactive.talk), so Milim never asks
whether he ate right after they talked about it. A thing that waits on him may come over a fullscreen
video, and at night only while he is plainly working. Two check-ins are never closer than GAP_S apart;
after something that waited on him the next line may follow ASK_GAP_S later, once he has answered.

The lines go through the ears like the music offer (voice/quiet.py say or tell), in the persona's own
voice: meals as Milim, the rest as Diablo. The cards are questions in deskcards.CONV with an action of
kind proactive and a checkin field, so the chat path answers a short spoken reply with no brain turn
(hub/parts/desktop/said.py offered) and hub/deliver.py runs a tap.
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

from ... import athome, clock, deskbox, gatekeeper, happened, localenv, loops, origin as origins, owner, parts, personas, settings, snooze
from . import choices, proactive, t3ask, waiting
from .deskcards import CONV, KIND, OFFER_TTL_S, TOKEN_RE, pick_choice, plain, reply_choice as yes_or_no, short

logger = logging.getLogger(__name__)

KINDS = ("meal", "github", "github_builds", "t3", "creatine", "practice")
TALK_TOPIC = {"meal": "meal", "creatine": "creatine"}
PERSONA = {"meal": personas.MILIM, "github": personas.DIABLO, "github_builds": personas.DIABLO, "t3": personas.DIABLO, "creatine": personas.DIABLO, "practice": personas.DIABLO}
STATE = Path(os.environ.get("DIABLO_CHECKINS_STATE") or Path.home() / ".local" / "state" / "diablo" / "checkins.json")
CREATINE_LOG = Path(os.environ.get("DIABLO_CREATINE_LOG") or Path.home() / ".local" / "state" / "diablo" / "creatine.jsonl")
ZONE = owner.zone()

TICK_S = 15
PROBE_S = 60
GAP_S = 120
ASK_GAP_S = 10
EARS_FRESH_S = 60
EARS_AWAY = ("off", "untrained")
NIGHT_ACTIVE_S = 120
GITHUB_TTL_S = 3 * 3600
SEEN_KEPT = 500
CI_FRESH_S = 6 * 3600
REPOS_PUSHED_S = 24 * 3600
REPOS_MAX = 8
FAILED = ("failure", "timed_out", "startup_failure")
GITHUB_API = "https://api.github.com"
GITHUB_TIMEOUT_S = 15
GITHUB_SWITCHES = ("github", "github_builds")
GITHUB_KINDS = ("github.build", "github.review", "github.issue")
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
    "t3_done": "All settled; I answered {labels}.",
    "t3_failed": "My apologies, that did not go through; it is still waiting in T3.",
    "creatine": "Sir, did you remember to take your creatine today?",
    "creatine_again": "A reminder, as promised: your creatine. Have you taken it now?",
    "creatine_yes": "Very good.",
    "creatine_no": "Then I shall remind you in {when}.",
    "creatine_no_again": "Very well, I will leave it with you.",
    "creatine_reminder": "Time to take your creatine.",
    "practice": "Have you done your Japanese practice today, sir?",
    "practice_again": "Back again, sir. Have you done your Japanese practice yet?",
    "practice_yes": "Very good, sir.",
    "practice_no": "Very well. I will remind you in {when}.",
    "practice_reminder": "Time for Japanese practice, sir.",
}
HEADERS = {"meal": "Meals", "creatine": "Creatine", "practice": "Japanese"}
LABELS = {"meal": ("Yes, I ate", "No, I haven't eaten"), "creatine": ("Yes, I took my creatine", "No, I haven't taken my creatine"),
          "practice": ("Yes, I practised", "No, I haven't practised yet")}

LIGHT_CHARS = 40
LONG_AGO_S = 36 * 3600
YES_LOGGED_S = 180
NIGHT_LEAD_S = 1800
SECOND_EARLY_S = 3600
SITTING_S = 5400
SLEEP_JOIN_S = 5400
UP_UNSEEN_S = 2 * 3600
EARLY_S = 4 * 3600
UNWATCHED_S = 1800


def _number(key, low=0.0):
    try:
        return max(low, float(settings.get(key) or settings.DEFAULTS[key]))
    except (TypeError, ValueError):
        return float(settings.DEFAULTS[key])


def builds_told():
    """Whether he hears about failed builds at all, for every part that could tell him of one."""
    return settings.is_on(settings.get("checkins.github_builds"))


def config():
    """The checkins.* settings, with the desk's activity window and the night from proactive.*, and whether
    the other things that wait on him are asked (asks)."""
    return {
        waiting.OWN: waiting.enabled(),
        "meal": settings.is_on(settings.get("checkins.meal")),
        "github": settings.is_on(settings.get("checkins.github")),
        "github_builds": builds_told(),
        "t3": settings.is_on(settings.get("checkins.t3")),
        "creatine": settings.is_on(settings.get("checkins.creatine")),
        "creatine_buffer_min": _number("checkins.creatine_buffer_min"),
        "creatine_remind_min": _number("checkins.creatine_remind_min", 1.0),
        "practice": settings.is_on(settings.get("checkins.practice")),
        "practice_from": str(settings.get("checkins.practice_from") or ""),
        "practice_remind_min": _number("checkins.practice_remind_min", 1.0),
        "practice_again_min": _number("checkins.practice_again_min", 10.0),
        "meal_usual": str(settings.get("checkins.meal_usual") or ""),
        "meal_grace_min": _number("checkins.meal_grace_min"),
        "meal_gap_h": _number("checkins.meal_gap_h", 1.0),
        "meal_long_h": _number("checkins.meal_long_h", 1.0),
        "meal_wake": str(settings.get("checkins.meal_wake") or ""),
        "meal_wake_h": _number("checkins.meal_wake_h"),
        "meal_settle_h": _number("checkins.meal_settle_h"),
        "meal_rest_h": _number("checkins.meal_rest_h", 1.0),
        "meal_two_by": str(settings.get("checkins.meal_two_by") or ""),
        "meal_second_h": _number("checkins.meal_second_h", 1.0),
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
    fullscreen. What waits on him is urgent, so only the other lines hold back after a turn."""
    out, urgent = [], kind in waiting.SWITCHES
    if not cfg.get(kind):
        out.append(f"{kind} check-ins are off")
    if ctx.get("guests"):
        out.append("guests are over")
    if ctx.get("streaming"):
        out.append("streamer mode is on")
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
    if not urgent:
        if desk.get("fullscreen"):
            out.append("a window is fullscreen")
        if not working:
            out.append("he has not touched the desk lately")
    if deskbox.at_night(cfg["night"], moment or dt.datetime.fromtimestamp(now)):
        if not urgent or idle is None or idle > NIGHT_ACTIVE_S:
            out.append("it is night")
    if not urgent:
        out += proactive.talk_blockers(ctx.get("talk"), cfg.get("after_turn_min", 0), TALK_TOPIC.get(kind))
    return out


def meal_day(now):

    return dt.datetime.fromtimestamp(clock.day_start(now)).date().isoformat()


def clock_minutes(*specs):
    """The first "HH:MM" that can be read, in minutes after the meal day's start."""

    for spec in specs:
        try:
            read = dt.datetime.strptime(str(spec).strip(), "%H:%M")
        except ValueError:
            continue
        return (read.hour * 60 + read.minute - clock.DAY_ROLL_H * 60) % 1440


def usual_minutes(cfg, now):
    """When he usually eats, in minutes after the meal day's start: from the log, else checkins.meal_usual."""
    meals = parts.other("meals", "meals")
    found = meals.usual(now) if meals else None
    if found is not None:
        return found
    return clock_minutes(cfg.get("meal_usual"), settings.DEFAULTS["checkins.meal_usual"])


def out_of_night(slot, start, cfg, back=None):
    """A moment of the meal day that starts at start, moved out of the night: one in the morning to the
    night's end, one in the evening to half an hour before the night begins, or to back when that is
    earlier."""
    if not deskbox.at_night(cfg["night"], slot):
        return slot
    begin, end = (dt.datetime.strptime(part.strip(), "%H:%M").time() for part in cfg["night"].split("-", 1))
    night = dt.datetime.combine(start.date(), begin)
    if night <= start:
        night += dt.timedelta(days=1)
    if slot < night:
        return dt.datetime.combine(slot.date(), end)
    early = night - dt.timedelta(seconds=NIGHT_LEAD_S)
    return min(back, early) if back else early


def two_meals(cfg, start, woke, ate):
    """Whether the meal day that starts at start has room for two meals: he was up, or had his first one, by
    checkins.meal_two_by."""
    up = min([*filter(None, [woke]), *ate], default=None)
    by = start + dt.timedelta(minutes=clock_minutes(cfg.get("meal_two_by"), settings.DEFAULTS["checkins.meal_two_by"]))
    return up is not None and up <= by.timestamp()


def meal_slots(last_meal, cfg, start, usual, woke=None, ate=()):
    """The moments on the meal day that starts at start from which an ask makes sense: on his schedule, after a
    long time without a meal, and for a second meal. One the night pushes too close to his last meal or to
    when he got up is left out."""
    hour, end = 3600, start + dt.timedelta(days=1)
    fed = last_meal or 0
    settled = woke + cfg["meal_settle_h"] * hour if woke else 0
    rise = woke or (start + dt.timedelta(
        minutes=clock_minutes(cfg.get("meal_wake"), settings.DEFAULTS["checkins.meal_wake"]))).timestamp()
    usually = start + dt.timedelta(minutes=usual)
    planned = max((usually + dt.timedelta(minutes=cfg["meal_grace_min"])).timestamp(), settled)
    hungry = max(rise + cfg["meal_wake_h"] * hour, fed + cfg["meal_long_h"] * hour)
    floor = max(settled, fed + cfg["meal_gap_h"] * hour)
    found = [(planned, floor, usually)]
    if hungry < end.timestamp():
        found.append((hungry, floor, None))
    if len(ate) == 1 and two_meals(cfg, start, woke, ate):
        second = ate[0] + cfg["meal_second_h"] * hour
        if second < end.timestamp():
            found.append((max(second, settled), max(second - SECOND_EARLY_S, settled), None))
    moved = [(out_of_night(dt.datetime.fromtimestamp(slot), start, cfg, back).timestamp(), least) for slot, least, back in found]
    return [slot for slot, least in moved if slot >= least]


def meal_from(last_meal, cfg, now, woke=None, ate=()):
    """The moment from which an ask about food makes sense: the first of meal_slots today, or on the next day
    that has one. woke is when he got up today and ate when he had today's real meals (meal_today)."""

    usual = usual_minutes(cfg, now)
    start = dt.datetime.fromtimestamp(clock.day_start(now))
    while True:
        slots = meal_slots(last_meal, cfg, start, usual, woke, ate)
        if slots:
            return min(slots)
        start += dt.timedelta(days=1)
        woke, ate = None, ()


def slept_until(now, rest_s):
    """When the longest sleep that ended today ended, by the records from his phone, or None. Sleeps a
    short while apart are one night."""
    start = clock.day_start(now)
    nights = []
    found = [row for hook in parts.hooks("health records") for row in hook(["sleep"], since=start - 86400, until=now)]
    for row in sorted(found, key=lambda r: r["start"]):
        if nights and row["start"] - nights[-1][1] <= SLEEP_JOIN_S:
            nights[-1][1] = max(nights[-1][1], row["end"])
        else:
            nights.append([row["start"], row["end"]])
    over = [(end - begin, end) for begin, end in nights if start <= end <= now and end - begin >= rest_s]
    return max(over)[1] if over else None


def note_active(record, at, rest_s):
    """The activity record after a sign of him at a moment. The first one of the day after a long rest is when he
    got up. One in the day's first hours may still be the evening before, so a longer rest after it takes its
    place; later in the day a long time out of the house does not."""

    record = dict(record or {})
    before = float(record.get("at") or 0)
    if at <= before:
        return record
    record["at"] = at
    rest, day = at - before, meal_day(at)
    if before and rest >= rest_s:
        early = float(record.get("up_at") or 0) < clock.day_start(at) + EARLY_S
        if record.get("day") != day or early and rest > float(record.get("rest") or 0):
            record.update(day=day, up_at=at, rest=rest)
    return record


def woke_at(active, cfg, now):
    """When he got up today, or None when nothing tells: his phone's sleep records first, then the first sign of
    him after a long rest (note_active)."""
    slept = slept_until(now, cfg["meal_rest_h"] * 3600)
    if slept is not None:
        return slept
    active = active or {}
    up = float(active.get("up_at") or 0)
    return up if up and up <= now and active.get("day") == meal_day(now) else None


def meal_today(state, cfg, now):
    """Today so far, for meal_from: woke, when he got up, and ate, when he sat down to each real meal since.
    Entries close together are one meal, and a bare yes to Milim counts unless the log says what it was
    (covered). Without a time he got up, a meal in the day's first hours was the evening's."""
    meals = parts.other("meals", "meals")
    woke = woke_at(state.get("active"), cfg, now)
    start = clock.day_start(now)
    since = max(start, woke - UP_UNSEEN_S) if woke else start
    logged = meals.store.meals(since=start, until=now) if meals else []
    real = [m for m in logged if meals.shape(m)["kind"] == meals.MEAL]
    yeses = [at for at in (state.get("meal") or {}).get("yeses") or () if start <= at <= now]
    times = [m["ts"] for m in real]
    times += [at for before, at in zip([start, *yeses], yeses) if not told_after(at) and not covered(at, before, real)]
    ate, newest = [], None
    for at in sorted(at for at in times if at >= since):
        if woke is None and at < start + EARLY_S:
            continue
        if newest is None or at - newest > SITTING_S:
            ate.append(at)
        newest = at
    return {"woke": woke, "ate": ate}


def covered(at, before, rows):
    """Whether a real meal entered after a yes at that moment, by him or from another app, is the one he meant:
    eaten by then and after the yes before it."""
    return any(float(row["created"] or 0) >= at and before < row["ts"] <= at + YES_LOGGED_S for row in rows)


def meal_last(record, now):
    """When he last had a real meal: the newest one logged, or a bare yes to Milim when that is later."""
    meals = parts.other("meals", "meals")
    latest = meals and meals.last(now)
    return max(filter(None, (latest and latest["ts"], said_yes(record))), default=None)


def said_yes(record):
    """When he last told Milim he had eaten, or None once what he logged right after was no real meal."""
    meals = parts.other("meals", "meals")
    at = float((record or {}).get("ate_at") or 0)
    if not at:
        return None
    told = told_after(at)
    return None if told and all(m["kind"] != meals.MEAL for m in told) else at


def told_after(at):
    """What he logged right after a yes at that moment, his answer to what he had."""
    meals = parts.other("meals", "meals")
    if meals is None:
        return []
    return [meals.shape(row) for row in meals.store.meals(since=at - meals.MAX_AGO_MIN * 60, until=at + YES_LOGGED_S)
            if at <= float(row["created"] or 0) <= at + YES_LOGGED_S and not meals.imported(row)]


def meal_due(last_meal, record, cfg, now, woke=None, ate=()):
    """Why Milim does not ask about food now, or None when she should. last_meal is when he last had a real
    meal or None (meal_last), record the meal check-in's stored state, woke and ate his day so far
    (meal_today)."""
    record = record or {}
    if record.get("question"):
        return "an ask is still open"
    begins = meal_from(last_meal, cfg, now, woke, ate)
    if now < begins:
        return f"no ask before {dt.datetime.fromtimestamp(begins):%a %H:%M}"
    asked = float(record.get("asked_at") or 0)
    if asked and now - asked < cfg["meal_again_min"] * 60:
        return "asked a short while ago"
    if asks_spent(record, cfg, now, woke, ate):
        return "today's asks are used up"
    return None


def asks_spent(record, cfg, now, woke=None, ate=()):
    """Whether the day's asks are used up. A second meal gets one more than the cap, so the first cannot use
    them all up."""

    second = len(ate) == 1 and two_meals(cfg, dt.datetime.fromtimestamp(clock.day_start(now)), woke, ate)
    return (record or {}).get("day") == meal_day(now) and int(record.get("count") or 0) >= cfg["meal_daily_cap"] + second


def creatine_day(now):
    """The day a moment belongs to for the creatine tick: his local date, with the day starting when the
    meal log's does, so 01:30 still counts for the day before."""
    
    return (dt.datetime.fromtimestamp(now, ZONE) - dt.timedelta(hours=clock.DAY_ROLL_H)).date().isoformat()


def creatine_day_start(now):
    
    day = dt.date.fromisoformat(creatine_day(now))
    return dt.datetime.combine(day, dt.time(clock.DAY_ROLL_H), ZONE).timestamp()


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
    from ... import db

    meals = parts.other("meals", "meals")
    start = creatine_day_start(now)
    if meals_today is None:
        meals_today = [meals.shape(row) for row in meals.store.meals(since=start, until=now)] if meals else []
    if any(meal_has_creatine(meal) for meal in meals_today):
        return "meal"
    if messages is None:
        messages = db.messages_since(start, limit=CREATINE_SCAN)
    asked = {}
    for message in messages:
        if message.get("ts") is not None and message["ts"] > now or not origins.is_turn(message):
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
    from ... import questions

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
    words = TOKEN_RE.findall(body.lower())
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


def practice_due(record, cfg, now, going=False):
    """Why Diablo does not ask about practice now, or None when he should. There is no last ask: only the tick ends it."""
    record = record or {}
    if record.get("day") != creatine_day(now) or not record.get("up_at"):
        return "the desktop has not come up today"
    if record.get("taken"):
        return PRACTISED_WHY
    if record.get("question"):
        return "an ask is still open"
    if going:
        return "he is practising"
    again = float(record.get("remind_at") or 0)
    if again:
        return None if now >= again else "it is not time to ask again yet"
    begins = clock_minutes(cfg.get("practice_from"), settings.DEFAULTS["checkins.practice_from"])
    return None if now >= creatine_day_start(now) + begins * 60 else "his own reminders come first"


def practice_settled(now, path=None):
    """What ticked today's practice, or None. A tick is noted in the check-in's record and takes back an ask still on the screen."""
    from ... import questions

    daily = parts.other("practice", "daily")
    source = daily and daily.done(now)
    if not source:
        return None
    out = {}

    def ticked(state):
        record = dict(state["practice"])
        if record.get("day") != creatine_day(now) or record.get("taken"):
            return
        out["question"] = record.pop("question", None)
        record.pop("remind_at", None)
        state["practice"] = dict(record, taken=source)

    update(ticked, path)
    if out.get("question"):
        questions.cancel(question_id=out["question"], now=now)
    return source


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


def is_bot(user):
    user = user or {}
    return user.get("type") == "Bot" or str(user.get("login") or "").endswith("[bot]")


def repo_name(full):
    return str(full or "").rsplit("/", 1)[-1]


def repo_of_url(url):
    parts = str(url or "").split("/repos/", 1)[-1].split("/")
    return parts[1] if len(parts) > 1 else ""


def switch_of(event):
    """The switch a queued line about GitHub follows: a failed run has its own."""
    return "github_builds" if str(event.get("key") or "").startswith("ci:") else "github"


def own_ci(event):
    """A queued line about a failed run in Diablo's own repo, which the self-test has fixed
    instead of telling him. It goes by the line, since one queued by an older hub carries nothing else that names the repo."""
    own = repo_name(localenv.own_repo())
    return (bool(own) and switch_of(event) == "github_builds"
            and str(event.get("line") or "").endswith(f" in {own}."))


def github_events(me, get, now, own=()):
    """What on GitHub is worth a line right now, as {"key", "line", "event"}, event being it as something that happened: review requests from a person,
    issues a stranger opened on his repos, and the newest run of a workflow on a repo's default branch
    when it failed, except in Diablo's own repo. A fork's branch can have that name too, and its runs count for nothing. get(path, params) returns the decoded JSON or raises.
    Pull requests otherwise, bots and his own doing never count."""
    own_repo = localenv.own_repo().lower()
    mine = {me.lower(), *(login.lower() for login in own)}
    out = []
    found = get("/search/issues", {"q": f"is:pr is:open archived:false review-requested:{me}", "per_page": 20})
    for item in (found or {}).get("items") or []:
        user = item.get("user") or {}
        if is_bot(user) or str(user.get("login") or "").lower() in mine:
            continue
        out.append({"key": f"review:{item.get('html_url')}", "line": LINES["review"].format(
            who=user.get("login") or "someone", repo=repo_of_url(item.get("repository_url")), title=short(item.get("title"))),
            "event": opened("github.review", item, user)})
    since = dt.datetime.fromtimestamp(now - 2 * 86400, dt.timezone.utc).strftime("%Y-%m-%d")
    found = get("/search/issues", {"q": f"is:issue user:{me} -author:{me} created:>={since}", "per_page": 20})
    for item in (found or {}).get("items") or []:
        user = item.get("user") or {}
        if is_bot(user) or str(user.get("login") or "").lower() in mine:
            continue
        out.append({"key": f"issue:{item.get('html_url')}", "line": LINES["issue"].format(
            who=user.get("login") or "someone", repo=repo_of_url(item.get("repository_url")), title=short(item.get("title"))),
            "event": opened("github.issue", item, user)})
    repos = get("/user/repos", {"affiliation": "owner", "sort": "pushed", "per_page": 20}) or []
    recent = [repo for repo in repos if isinstance(repo, dict) and not repo.get("fork") and not repo.get("archived")
              and now - watch_time(repo.get("pushed_at")) <= REPOS_PUSHED_S][:REPOS_MAX]
    for repo in recent:
        if own_repo and repo["full_name"].lower() == own_repo:
            continue
        branch = repo.get("default_branch") or "main"
        runs = (get(f"/repos/{repo['full_name']}/actions/runs", {"branch": branch, "per_page": 20}) or {}).get("workflow_runs") or []
        newest = {}
        for run in runs:
            of = str((run.get("head_repository") or {}).get("full_name") or "")
            if of.lower() != repo["full_name"].lower():
                continue
            if run.get("status") == "completed" and run.get("workflow_id") not in newest:
                newest[run.get("workflow_id")] = run
        for run in newest.values():
            if run.get("conclusion") in FAILED and now - watch_time(run.get("updated_at")) <= CI_FRESH_S:
                out.append({"key": f"ci:{run.get('id')}", "line": LINES["ci"].format(
                    workflow=short(run.get("name") or "CI", 40), branch=branch, repo=repo_name(repo["full_name"])),
                    "event": happened.Event(
                        "github.build", key=f"ci:{run.get('id')}", title=f"{run.get('name') or 'CI'} failed on {branch} in {repo['full_name']}",
                        text=f"Run: {run.get('html_url')}\nCommit: {run.get('head_sha')}", at=watch_time(run.get("updated_at")),
                        fields={"repo": repo["full_name"], "workflow": run.get("name")}, about=f"{repo['full_name']} {run.get('workflow_id')}")})
    return out


def opened(kind, item, user):
    """A pull request or an issue somebody opened, as something that happened (hub/happened.py). GitHub vouches for who it is from."""
    url, repo = str(item.get("html_url") or ""), str(item.get("repository_url") or "").partition("/repos/")[2]
    return happened.Event(kind, key=url, title=f"{user.get('login') or 'Someone'} in {repo}: {item.get('title')}",
                          text=f"{url}\n\n{str(item.get('body') or '')[:4000]}", at=watch_time(item.get("created_at")) if kind == "github.issue" else 0,
                          fields={"from": user.get("login"), "repo": repo, "title": item.get("title")}, about=url, proven=True)


def watch_time(value):
    return clock.parse(value)


def github_get(path, params=None):
    import httpx

    from ... import releases

    response = httpx.get(GITHUB_API + path, params=params or {}, headers=releases._headers(), timeout=GITHUB_TIMEOUT_S)
    response.raise_for_status()
    return response.json()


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
    r"As you requested, a gentle reminder:|A word, as promised\.|This was due (?:(?:yesterday|on \w+(?: \w+)?) )?at \d\d:\d\d:)\s*")
TAKEN_WHY = "he already told us he took it today"
PRACTISED_WHY = "he has practised today"


PRACTICE_NAMED = re.compile(r"\b(?:practi[cs]ed|practi[cs]e|practi[cs]ing|japanese|session|finished)\b", re.IGNORECASE)
PRACTICE_DONE = {"yes", "yeah", "yep", "yup", "ja", "did", "done", "already", "have"}
PRACTISED = re.compile(r"\b(?:practi[cs]ed|finished)\b", re.IGNORECASE)
PRACTICE_PLAN = {"will", "i'll", "later", "soon", "now", "to"}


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
    if str(kind or "").startswith("t3_") and yes_or_no(text) is not None:
        if waiting.moved_on(question):
            return None
    if kind == "meal":
        return meal_choice(text)
    if kind in ("creatine", "practice"):
        picked = creatine_choice(text) if kind == "creatine" else practice_choice(text)
        if picked is None:
            picked = creatine_snooze(question, text)
        return picked
    if kind in ("t3_held", "t3_look"):
        return waiting.reply_choice(question, text)
    if kind == "t3_pick":
        labels = [o.get("label") or "" for o in question.get("options") or []]
        return pick_choice(text, labels, action.get("recommended"))
    return None


_snoozes = {}


def practice_choice(text):
    """The same for the practice card: a yes is his word that he practised, so only one that is plainly about what is done
    counts, "finished" on its own too, never "sure" or "okay, I will"."""
    line = str(text or "").replace("’", "'")
    low = PRACTICE_NAMED.sub(" ", line)
    words, picked = plain(low), creatine_choice(low)
    if picked == 1 or PRACTICE_PLAN.intersection(words) or line.strip().endswith("?"):
        return picked or None
    if PRACTISED.search(line) and len(words) <= 10 and CREATINE_WORDS.issuperset(words):
        return 0
    return picked if PRACTICE_DONE.intersection(words) else None


def creatine_snooze(question, text):
    """A no that names when to ask again ("not yet, remind me in ten minutes"): 1, with the minutes kept
    for creatine_answer. None for anything else, a line that opens with a yes among them."""

    picked, minutes = snooze.reply_choice(text)
    if picked != snooze.SNOOZE or minutes is None or CREATINE_YES_OPEN.intersection(plain(text)[:1]):
        return None
    _snoozes[(question or {}).get("id")] = minutes
    return 1


def persona_of(question):
    kind = ((question or {}).get("action") or {}).get("checkin")
    return PERSONA.get(kind, personas.DIABLO)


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
        for key in ("meal", "github", "creatine", "practice", "active"):
            state.setdefault(key, {})
        state["github"].setdefault("queue", [])
        state["github"].setdefault("seen", [])
        change_state(state)
        save(state, path)
        return state


def meal_asked_at(path=None):
    """When Milim last asked about food, so the desktop's meal card waits after her."""
    return float((load(path).get("meal") or {}).get("asked_at") or 0) or None


def meal_said_at(path=None):
    """When he last told Milim he had eaten without saying what, which counts as a meal for both askers."""
    return said_yes(load(path).get("meal"))


def meal_asks():
    """What the desktop's meal card needs to wait its turn: when she asked, when he said he ate, when to ask again."""
    return {"asked_at": meal_asked_at(), "ate_at": meal_said_at(), "ask_from": meal_ask_from()}


def meal_ask_from(now=None, path=None):
    """The moment from which the desktop's meal card may ask, the same one Milim waits for: on a later day once
    today's asks are used up."""

    now = time.time() if now is None else now
    state, cfg = load(path), config()
    last, today = meal_last(state.get("meal"), now), meal_today(state, cfg, now)
    if asks_spent(state.get("meal"), cfg, now, **today):
        return meal_from(last, cfg, clock.start_of(clock.day_of(now) + dt.timedelta(days=1)))
    return meal_from(last, cfg, now, **today)


def meal_ask_line(now=None, path=None):
    """The line meal_status gives the brains about asking in a chat: when he got up, and the moment Milim
    waits for too."""
    now = time.time() if now is None else now
    woke = woke_at(load(path).get("active"), config(), now)
    begins = meal_ask_from(now, path)
    up = f"He got up around {dt.datetime.fromtimestamp(woke):%H:%M}. " if woke else ""
    if now >= begins:
        return up + "By his last meal, when he got up and his usual time, he may be asked whether he has eaten."
    return up + ("By his last meal, when he got up and his usual time, do not ask whether he has eaten, or say it has "
                 f"been long, before {dt.datetime.fromtimestamp(begins):%a %H:%M}.")


def say(line, persona, ask, now=None):
    return gatekeeper.speak(line, KIND, "say" if ask else "tell", persona=persona, now=now, need=athome.Need(athome.DESK))


def offer(kind, line, question, action, now):
    """Asks with a card and the ears. The question, or None when the ears could not say it."""
    from ... import deliver, questions

    asked = questions.ask(CONV, {
        "header": HEADERS[kind], "question": question, "allow_text": False, "harmless": True,
        "options": [{"label": label} for label in LABELS[kind]], "recommended": None,
    }, now=now, ttl_s=OFFER_TTL_S, action=dict(action, kind=KIND, checkin=kind), origin="checkin")
    said = say(line, PERSONA[kind], True, now)
    if not said.get("ok"):
        questions.cancel(question_id=asked["id"])
        logger.info("check-in %s not said: %s", kind, said.get("why"))
        return None
    deliver.store(line, KIND, [questions.public(asked)], meta={"pushed": False, "persona": PERSONA[kind]})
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
        self.desk = deskbox.Desk()
        self.probed_at = 0.0
        self.snapshot = {}
        self.me = None
        self.last = {}
        self.failed = {}
        self.creatine_looked = 0.0
        self.practice_looked = 0.0
        self.active_looked = 0.0
        self.eyes = deskbox.Desk()
        self.untold = []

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
                self.untold += self.merge_github(state["github"], events, now)

        update(merged, self.path)

    async def tell(self):
        """Tells of what a look at GitHub found as things that happened, on the hub's own loop, until each is taken in."""
        found, self.untold = self.untold, []
        for event in found:
            if not await happened.tell(event):
                self.untold.append(event)

    @staticmethod
    def merge_github(record, events, now):
        seen = set(record["seen"])
        fresh = [event for event in events if event["key"] not in seen]
        new = fresh if record.get("seeded") else []
        record["queue"] += [{"key": event["key"], "line": event["line"], "at": now} for event in new]
        record["seeded"] = True
        record["seen"] = (record["seen"] + [event["key"] for event in fresh])[-SEEN_KEPT:]
        return [event["event"] for event in new if event.get("event")]

    def candidates(self, state, cfg, now):
        """The check-ins that could be said now, most pressing first: (kind, item)."""
        from ... import questions

        meals = parts.other("meals", "meals")
        state["github"]["queue"] = [i for i in state["github"]["queue"]
                                    if cfg[switch_of(i)] and now - i["at"] <= GITHUB_TTL_S and not own_ci(i)]
        meal = state["meal"]
        if meal.get("question"):
            state["meal"] = meal = settle(meal, questions.get(meal["question"]), now)
        out = [(switch_of(item), item) for item in state["github"]["queue"]]
        if cfg["creatine"]:
            item = self.creatine_candidate(state, cfg, now)
            if item is not None:
                out.append(("creatine", item))
        if cfg["practice"]:
            item = self.practice_candidate(state, cfg, now)
            if item is not None:
                out.append(("practice", item))
        if cfg["meal"]:
            last = meal_last(meal, now)
            reason = meal_due(last, meal, cfg, now, **meal_today(state, cfg, now))
            if reason is None:
                small = [m for m in (meals.small_since(meals.last(now), now) if meals else ()) if last is None or m["ts"] > last]
                out.append(("meal", {"last": last, "light": [m["what"] for m in reversed(small)]}))
            else:
                self.last["meal"] = reason
        return out

    def watch_active(self, cfg, now):
        """Keeps when he was last about and when he got up: his touches of the desk, his messages, and the ears
        coming up after a rest. The offers' loop looks at the desk every minute; while it does not, this one does,
        and after a time nobody looked the watch starts over, so that is never taken for a rest."""
        from ... import db, selfrestart

        self.active_looked = now
        looked, touched = proactive.watched()
        if not 0 <= now - looked <= 3 * PROBE_S and now != self.eyes.looked_at:
            self.eyes.observe(deskbox.call(["probe"]), now, gap_s=3 * PROBE_S)
        rest_s = cfg["meal_rest_h"] * 3600
        ears = selfrestart.ears_view()
        up = ears["age"] is not None and ears["age"] <= EARS_FRESH_S

        def seen(state):
            record = dict(state["active"])
            if now - float(record.get("looked_at") or 0) > UNWATCHED_S:
                record.pop("ears_at", None)
                record["at"] = now
            record["looked_at"] = now
            signs = [touched, self.desk.moved_at, self.eyes.moved_at]
            signs += [m["ts"] for m in db.messages_since(record["at"])
                      if m.get("role") == "user" and origins.is_turn(m)]
            if up:
                if record.get("ears_at") and now - record["ears_at"] >= rest_s:
                    signs.append(now)
                record["ears_at"] = now
            for at in sorted(at for at in signs if at and at <= now):
                record = note_active(record, at, rest_s)
            state["active"] = record

        return update(seen, self.path)

    def meal_waits(self, cfg, now):
        """Why the meal ask waits after all, once the look at the desk that found him there is counted: his first
        touch after a night says he just got up."""
        state = self.watch_active(cfg, now)
        reason = meal_due(meal_last(state["meal"], now), state["meal"], cfg, now, **meal_today(state, cfg, now))
        return [reason] if reason else []

    def creatine_candidate(self, state, cfg, now):
        """Marks the day's first sight of the desktop and settles an ask left unanswered; the item to say
        when the ask is due, or None."""
        from ... import questions, selfrestart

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

    def practice_candidate(self, state, cfg, now):
        """The same for his practice. A card he left unanswered is asked again later."""
        from ... import questions, selfrestart

        daily = parts.other("practice", "daily")
        if daily is None:
            return None
        record = dict(state["practice"])
        if record.get("question"):
            gone = (questions.get(record["question"]) or {}).get("state")
            if gone != "pending":
                record.pop("question")
                if gone != "answered":
                    record["remind_at"] = now + cfg["practice_again_min"] * 60
        ears = selfrestart.ears_view()
        record = creatine_seen(record, ears["age"] is not None and ears["age"] <= EARS_FRESH_S, now)
        state["practice"] = record
        reason = practice_due(record, cfg, now, daily.going())
        if reason is not None:
            self.last["practice"] = reason
            return None
        return {"again": bool(record.get("asked_at"))}

    def context(self, now, need_probe, cfg=None):
        from ... import brains, character, lockguard, selfrestart, streamer
        ears = selfrestart.ears_view()
        ctx = {"guests": character.guests(), "streaming": streamer.on(), "ears": ears["state"], "ears_age": ears["age"],
               "busy": brains.any_busy(), "waiting": waiting.waiting_on_him(), "asking": waiting.busy(now)}
        cheap = blockers("t3", dict(ctx, screen="unlocked", desk={"call": None, "idle_s": 0}, waiting=ctx["asking"]),
                         {"t3": True, "active_min": 1e9, "night": ""}, now)
        if cheap:
            return dict(ctx, screen=None, desk={}), cheap
        ctx["screen"] = lockguard.screen()
        cfg = cfg or config()
        ctx["talk"] = proactive.talk(now, max(cfg["after_turn_min"], cfg["meal_talk_min"]) * 60, tuple(TALK_TOPIC.values()))
        if need_probe or now - self.probed_at >= PROBE_S:
            self.snapshot = self.desk.observe(deskbox.call(["probe"]), now, gap_s=3 * PROBE_S)
            self.probed_at = now
        ctx["desk"] = self.snapshot
        return ctx, []

    def tick(self, now=None):
        """Synchronous, in a worker thread: one look, and at most one line. The kind said, or None. What waits
        on him goes first. While something waits that he may not be asked yet, the desk is still looked at
        every PROBE_S, so his return is seen."""
        now = time.time() if now is None else now
        cfg = config()
        self.last = {"at": now}
        work = {}
        ready = waiting.look(now)

        if cfg["github"] or cfg["github_builds"] or any(map(happened.waited_for, GITHUB_KINDS)):
            self.poll_github(cfg, now)

        def gather(state):
            work["items"] = self.candidates(state, cfg, now)
            work["said_at"] = float(state.get("said_at") or 0)
            work["gap"] = ASK_GAP_S if state.get("said_kind") in waiting.SWITCHES else GAP_S

        if cfg["creatine"] and not 0 <= now - self.creatine_looked < PROBE_S:
            self.creatine_looked = now
            creatine_done(now, self.path)
        if cfg["practice"] and not 0 <= now - self.practice_looked < PROBE_S:
            self.practice_looked = now
            practice_settled(now, self.path)
        if cfg["meal"] and not 0 <= now - self.active_looked < PROBE_S:
            self.watch_active(cfg, now)
        update(gather, self.path)
        items = [(item["switch"], item) for item in ready if cfg[item["switch"]]] + work["items"]
        if not items:
            if waiting.any_left() and now - self.probed_at >= PROBE_S:
                waiting.saw(self.context(now, True, cfg)[0], now)
            return None
        if now - work["said_at"] < work["gap"]:
            self.last["why"] = ["a check-in was said a moment ago"]
            return None
        ctx, held = self.context(now, False, cfg)
        if held:
            self.last["why"] = held
            return None
        waiting.saw(ctx, now)
        for kind, item in items:
            why = self.held(kind, item, ctx, cfg, now)
            if not why and kind in waiting.SWITCHES and self.probed_at < now:
                ctx = self.context(now, True, cfg)[0]
                why = self.held(kind, item, ctx, cfg, now)
            if not why and kind == "meal":
                why = self.meal_waits(cfg, now)
            if why:
                self.last.setdefault("held", {})[kind] = why
                continue
            if self.speak(kind, item, now):
                return kind
        return None

    def held(self, kind, item, ctx, cfg, now):
        """Every reason this one may not be said now."""
        if now - self.failed.get(kind, 0) < RETRY_S:
            return ["the ears refused it a moment ago"]
        if kind not in waiting.SWITCHES:
            return blockers(kind, ctx, cfg, now)
        return blockers(kind, dict(ctx, waiting=ctx.get("asking")), cfg, now) + waiting.holds(item, ctx, now)

    def speak(self, kind, item, now):
        if kind in waiting.SWITCHES:
            return self.speak_waiting(kind, item, now)
        if kind in GITHUB_SWITCHES:
            return self.speak_github(kind, item, now)
        if kind == "creatine":
            return self.speak_creatine(item, now)
        if kind == "practice":
            return self.speak_practice(item, now)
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

    def speak_practice(self, item, now):
        if practice_settled(now, self.path):
            self.last["practice"] = PRACTISED_WHY
            return False
        line = LINES["practice_again" if item.get("again") else "practice"]
        asked = offer("practice", line, "Did you do your Japanese practice today?", {"decisions": ["yes", "no"]}, now)
        if asked is None:
            self.failed["practice"] = now
            return False

        def asked_practice(state):
            record = dict(state["practice"])
            record.pop("remind_at", None)
            state["practice"] = dict(record, asked_at=now, question=asked["id"])

        self.done(asked_practice, now)
        return True

    def speak_waiting(self, kind, item, now):
        asked = waiting.speak(item, now)
        if asked is False:
            self.failed[kind] = now
        if asked:
            self.done(lambda state: None, now, kind)
        return bool(asked)

    def done(self, change_state, now, kind=None):
        def wrapped(state):
            change_state(state)
            state.update(said_at=now, said_kind=kind)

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

    def speak_github(self, kind, item, now):
        from ... import deliver

        said = say(item["line"], personas.DIABLO, False)
        drop = said.get("ok") or not str(said.get("why") or "").startswith("busy")

        def dropped(state):
            state["github"]["queue"] = [i for i in state["github"]["queue"] if i.get("key") != item["key"]]

        if not said.get("ok"):
            self.failed.update(dict.fromkeys(GITHUB_SWITCHES, now))
            logger.info("check-in %s not said: %s", kind, said.get("why"))
            if drop:
                update(dropped, self.path)
            return False
        deliver.store(item["line"], "github", meta={"pushed": False, "persona": personas.DIABLO})
        personas.spoke(personas.DIABLO)
        self.done(dropped, now)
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
                state["meal"]["yeses"] = [at for at in state["meal"].get("yeses") or () if now - at < 86400] + [now]

        update(closed, path)
        return LINES["meal_yes"] if picked == 0 else LINES["meal_no"]
    if kind == "creatine":
        return creatine_answer(picked, now, path, minutes=_snoozes.pop(question.get("id"), None))
    if kind == "practice":
        return practice_answer(picked, now, path, minutes=_snoozes.pop(question.get("id"), None))
    if kind in ("t3_held", "t3_look"):
        return waiting.answer(question, now)
    if kind == "t3_pick":
        index = int(action.get("index") or 0)
        current = action["questions"][index]
        answers = dict(action.get("answers") or {})
        answers[current["id"]] = (current.get("raw") or current["labels"])[picked]
        if index + 1 < len(action["questions"]):
            from ... import questions

            line, block = t3ask.pick_block(dict(action, answers=answers), index + 1)
            if action.get("desk"):
                choices.show(questions.get(block["id"]))
            return line, block
        if not t3ask.respond(action["env"], action["thread_id"], action["request_id"], answers):
            return LINES["t3_failed"]
        spoken = [question["labels"][(question.get("raw") or question["labels"]).index(answers[question["id"]])]
                  for question in action["questions"]]
        return LINES["t3_done"].format(labels=", ".join(spoken))
    return "That did nothing."


def creatine_answer(picked, now, path=None, minutes=None, again=None):
    """Logs a yes or no to the creatine card and the line to say back. A first no sets one real reminder
    through the remind CLI (hub/parts/reminders/duereminders.py says it at the desk and pings the phone), checkins.
    creatine_remind_min minutes on or the minutes he named; only when that fails does the check-in ask
    again itself."""
    duereminders = parts.other("reminders", "duereminders")
    set_again = again or duereminders and duereminders.set_again
    cfg = config()
    minutes = minutes or cfg["creatine_remind_min"]
    reminded = bool((load(path).get("creatine") or {}).get("reminded"))
    made, said = None, ""
    if picked == 1 and not reminded:
        made, said = set_again(LINES["creatine_reminder"], minutes) if set_again else (None, "not set: this hub has no reminders")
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


def practice_answer(picked, now, path=None, minutes=None, again=None):
    """Ticks the day the card was asked on with a yes, or sets a real reminder after a no, every time he says one: the
    minutes he named on, else checkins.practice_remind_min. The check-in asks again itself
    checkins.practice_again_min after that, or in its place when no reminder could be set."""
    daily, duereminders = parts.other("practice", "daily"), parts.other("reminders", "duereminders")
    cfg = config()
    minutes = minutes or cfg["practice_remind_min"]
    made, said, wait = None, "not set", minutes
    if picked == 1:
        set_again = again or duereminders and duereminders.set_again
        if set_again:
            made, said = set_again(LINES["practice_reminder"], minutes)
        if made is None and said.startswith("not set"):
            logger.warning("practice: the reminder was not set (%s); asking again myself", said)
        else:
            wait += cfg["practice_again_min"]
    out = {}

    def closed(state):
        record = dict(state["practice"])
        record.pop("question", None)
        out["day"] = record.get("day") or creatine_day(now)
        if picked == 0:
            record.pop("remind_at", None)
            record["taken"] = "card"
        else:
            record["remind_at"] = now + wait * 60
        state["practice"] = record

    update(closed, path)
    if picked == 0:
        if daily:
            daily.tick("card", now, out["day"])
        return LINES["practice_yes"]
    return LINES["practice_no"].format(when=minutes_words(minutes))


def minutes_words(minutes):
    minutes = round(minutes)
    if minutes == 30:
        return "half an hour"
    if minutes == 60:
        return "an hour"
    return f"{minutes} minutes" if minutes != 1 else "a minute"


_loop = Loop()


def last_touch():
    """When the pointer or the focused window at his desk was last seen to move, by the offers' loop or this
    one, whichever of them looks; 0 for never."""
    return max(proactive.watched()[1], _loop.desk.moved_at, _loop.eyes.moved_at)


def at_desk(now):
    """Whether something he did at his desk shows he is there."""
    from ... import lockguard
    if lockguard.screen() != "unlocked":
        return False
    seen = max([last_touch(), *waiting.desk_lines(now)])
    return 0 <= now - seen <= proactive.config()["active_min"] * 60


def status():
    return _loop.last


async def run():
    """The loop the hub starts: one look every TICK_S seconds, never two at once."""
    while True:
        try:
            await asyncio.to_thread(_loop.tick)
        except Exception:
            logger.exception("check-in look failed")
        await _loop.tell()
        if not await loops.rest(TICK_S):
            return
