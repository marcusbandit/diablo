"""Workout: training logged as sets and reps in short sessions, read and added to from chat and the app.

pushup on the desktop owns the log. It writes overview.json, which Syncthing carries to the standby
and the hub. Diablo never edits the log: a set or a session said in chat or entered in the app
goes to this hub's own file in the pushup inbox, and pushup counts it the next time it reads the
inbox. Each set is one manual line, so pushup counts it as a set; session_id and set_no group the
sets of one session, and a close line ends a session early. The formats are in pushup/docs/sync.md.
"""

import datetime as dt
import json
import os
import re
import socket
import statistics
import time
import uuid
from pathlib import Path

from ... import cardwords, owner, parts, settings
from . import exercises

ID = "workout"
TITLE = "Workout"

EFFORTS = ("easy", "normal", "hard")
ACTIVITIES = ("climbing", "bouldering", "weights", "gym", "running", "cycling", "swimming", "football", "hiit", "yoga", "walking", "other")
GROUPS = ("push", "pull", "legs", "core")
GROUP_COLORS = {"push": "#2d81ff", "pull": "#3fd6b8", "legs": "#f2a516", "core": "#e5484d"}
GROUP_TONES = {"push": "accent", "pull": "ok", "legs": "warn", "core": "ink"}
REFRESH_MIN = 15
STALE_S = 3600
BAR_DAYS = 14
DAY_ROLL_H = 7
PUSH_UPS = ("pushups", "declinepushups", "widepushups", "diamondpushups", "inclinepushups", "pseudoplanchepushups")
CARD_TIMEOUT_S = 8
CARD_CONNECT_S = 4
MAX_SETS = 20
REST_DEFAULT_MIN = 5
REST_MAX_MIN = 30
SESSION_SETS = 3
DAY_END_H = 3
SET_SPACING_S = 90
LOG_TAIL = 256 * 1024
LOG_WHOLE = 8 * 1024 * 1024
MAX_DAYS = 400
PLAN_GROUPS = ("push", "legs", "pull", "core")
PLAN_DEFAULT = {"push": "push-ups", "legs": "squats", "pull": "inverted rows", "core": "dip bar knee raises"}
PLAN_TASK = owner.fill("Plan {owner}'s next")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_TYPES = ("push", "pull", "legs", "core", "planche", "lever", "full", "climbing", "gym", "rest")
VALID_GOALS = ("planche", "front_lever", "core", "climbing", "physique", "legs", "flexibility")
VALID_GEAR = ("chair", "table", "bar", "chairs", "parallettes", "gym")

TENDON_ALIASES = {
    "finger pulleys": ("finger pulley", "finger tendon", "finger tendons", "a2 pulley", "a4 pulley", "pulley", "fingers"),
    "wrist tendons": ("wrist", "wrists", "wrist tendon", "wrist flexor", "wrist extensor"),
    "medial elbow": ("golfer's elbow", "golfers elbow", "inner elbow", "medial epicondyle", "elbow tendon"),
    "lateral elbow": ("tennis elbow", "outer elbow", "lateral epicondyle"),
    "biceps tendon": ("bicep tendon", "distal biceps"),
    "triceps tendon": ("tricep tendon", "back of elbow"),
    "shoulder tendon": ("rotator cuff", "supraspinatus", "shoulder joint"),
    "hip flexor tendon": ("groin tendon", "hip tendon", "psoas tendon"),
    "patellar tendon": ("knee", "knees", "knee tendon", "patellar", "quad tendon", "it band"),
    "hamstring tendon": ("proximal hamstring", "back of knee"),
    "achilles tendon": ("achilles", "ankle tendon", "ankle", "ankles"),
}
TENDON_PART = {
    "finger pulleys": "pull", "wrist tendons": "push", "medial elbow": "pull", "lateral elbow": "pull",
    "biceps tendon": "pull", "triceps tendon": "push", "shoulder tendon": "push", "hip flexor tendon": "core",
    "patellar tendon": "legs", "hamstring tendon": "legs", "achilles tendon": "legs",
}
MUSCLE_PART = {
    "chest": "push", "upper chest": "push", "mid chest": "push", "lower chest": "push", "serratus": "push",
    "shoulders": "push", "front delts": "push", "side delts": "push", "rear delts": "pull",
    "triceps": "push", "triceps long head": "push", "triceps lateral head": "push",
    "biceps": "pull", "brachialis": "pull", "forearms": "pull", "forearm flexors": "pull", "forearm extensors": "pull",
    "traps": "pull", "upper traps": "pull", "mid traps": "pull", "lats": "pull",
    "abs": "core", "upper abs": "core", "lower abs": "core", "obliques": "core", "lower back": "core", "hip flexors": "core",
    "glutes": "legs", "glute medius": "legs", "adductors": "legs", "quads": "legs", "hamstrings": "legs", "calves": "legs", "tibialis": "legs",
}

TOOLS = owner.fill_all([
    {
        "name": "workout_log",
        "description": (
            "Log ANY training, set, weight, pain (muscle or tendon), or rest day into {owner}'s workout log. "
            "Never refuse an exercise name: known exercises resolve to their canonical name (including plain-English "
            "descriptions like 'lying leg raises' for lifting straight legs on your back), and any new exercise is "
            "automatically added to his custom library with inferred or provided muscles, tendons, and group. "
            "kind set logs one set (did = reps or seconds, optional weight_kg and weight_kind: total/added/assisted). "
            "'I did 5 of these' is kind set, did 5, no exercise: it goes to the open or last exercise. "
            "After a set or sets said just now, a rest starts on his desktop (5 minutes, or rest_minutes when he names "
            "another length) and the next set comes up when it ends, until the session's sets are done. "
            "kind sets logs several sets at once (reps = list of numbers, optional weight_kg). "
            "kind close ends the open session. "
            "kind session logs training like climbing, bouldering, gym, or running with minutes and effort. "
            "kind hurt / healed records a sore muscle or tendon (pass where like 'left finger pulley' or 'right medial elbow', "
            "or spots as [[name, side, kind]]) so pushup protects it automatically. "
            "kind rest / resume_day marks today as a guilt-free rest day or clears it. pushup on his desktop keeps the log: never edit its files, log through this tool. "
            "Say what you logged in one short line."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["set", "sets", "close", "session", "hurt", "healed", "rest", "resume_day"]},
                "exercise": {"type": "string", "description": "for set and sets: any exercise name or description; left out or 'these' uses the open or last exercise"},
                "did": {"type": "integer", "description": "for set: reps done, or seconds for a hold, 1 to 1000"},
                "reps": {"type": "array", "items": {"type": "integer"}, "description": "for sets: reps of each set in order, 1 to 1000 each, at most 20 sets"},
                "weight_kg": {"type": "number", "description": "optional weight in kg (e.g. 60 for 60 kg bench press, or 10 with weight_kind added for +10 kg pull-ups)"},
                "weight_kind": {"type": "string", "enum": ["total", "added", "assisted"], "description": "total (default for weighted lifts), added (+kg), or assisted (-kg)"},
                "group": {"type": "string", "enum": list(exercises.GROUPS), "description": "optional group when adding a custom exercise"},
                "timed": {"type": "boolean", "description": "optional timed flag when adding a custom exercise"},
                "muscles": {"type": "object", "description": "optional {muscle: 0..1} weights when adding a custom exercise"},
                "tendons": {"type": "object", "description": "optional {tendon: 0..1} weights when adding a custom exercise"},
                "point": {"type": "string", "description": "optional short explanation of what muscles the custom exercise hits and why"},
                "activity": {"type": "string", "description": "for a session: one of " + ", ".join(ACTIVITIES) + ", or its own name"},
                "minutes": {"type": "integer", "description": "for a session: how long, 1 to 1440"},
                "effort": {"type": "string", "enum": list(EFFORTS), "description": "for a session, or for set and sets how they felt"},
                "where": {"type": "string", "description": "for hurt/healed: e.g. 'left finger pulley', 'right medial elbow', 'both wrist tendons', 'left front delts', or 'arms'"},
                "spots": {"type": "array", "items": {"type": "array"}, "description": "for hurt/healed: list of [name, side, kind] like [['finger pulleys', 'left', 'tendon']]"},
                "minutes_ago": {"type": "integer", "description": "when it ended, in minutes before now; 0 or left out for just now"},
                "rest_minutes": {"type": "integer", "description": "for set and sets: the rest before the next set, only when he names one ('rest 10 minutes'); default 5, 0 for no rest"},
            },
            "required": ["kind"],
        },
    },
    {
        "name": "workout_card",
        "description": (
            "Run the workout card on his desktop while it is up, for when he is on the floor away from the keyboard: "
            "start (the hold timer now), countdown (10 seconds to get into position, then the hold), pause, resume, "
            "stop (ends the hold and logs it), snooze (puts the card away for minutes, default 5, and brings it back), "
            "remove (takes the exercise on the card off his list), undo (puts the last removed one back). "
            "Short spoken commands like 'start the timer' or 'snooze this' usually run before a turn; use this for the rest. "
            "Say the result in a few words."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "enum": list(cardwords.COMMANDS)},
                "minutes": {"type": "integer", "description": "for snooze: 1 to 120, default 5"},
            },
            "required": ["command"],
        },
    },
    {
        "name": "workout_stats",
        "description": (
            "{owner}'s training right now: today's scheduled day focus and why, active goals, home gear, "
            "the muscles and tendons he said hurt, the open session, today's sets "
            "with weights, streak, and last seven days. Answer with the short facts he asked about."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "workout_exercises",
        "description": (
            "Find exercises by name or plain-English description (e.g. 'lying on back lifting straight legs' -> Lying leg raises), "
            "showing what muscles each hits and why. Without a query, lists recent and default exercises."
        ),
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}},
    },
    {
        "name": "workout_config",
        "description": (
            "View or change the exercises on his list, and his other training settings. The list rotates: each day takes one exercise "
            "from each family on it. Push-ups, dips, rows, legs and core come every day and which exercise of the family it is changes from day "
            "to day, the one done least recently next and the plain one more often than the odd ones. Calves, planche, lever, arms and cardio "
            "come about every other day. A weekday his split narrows to one area only takes that area's families. An exercise he adds joins its family's turns; removing one takes it out of them. add and "
            "remove take exercise names; remove ['this'] takes off the one on the card that is up now. Call it with nothing to read the "
            "list by family and the settings. "
            "Also his weekly day split (mon..sun -> push, pull, legs, core, planche, lever, full, climbing, gym, rest), "
            "his training goals (planche, front_lever, core, climbing, physique, legs, flexibility), "
            "his home gear (chair, table, bar, chairs, parallettes, gym), and the earliest time of day a workout card "
            "comes up by itself. Synced to pushup through the inbox."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "add": {"type": "array", "items": {"type": "string"}, "description": "exercises or stretches to put on his list"},
                "remove": {"type": "array", "items": {"type": "string"}, "description": "exercises or stretches to take off it; 'this' is the one on the card"},
                "split": {"type": "object", "description": "partial or full map of weekday (mon..sun) to focus (push, pull, legs, core, planche, lever, full, climbing, gym, rest)"},
                "goals": {"type": "array", "items": {"type": "string"}, "description": "list of active goals"},
                "gear": {"type": "array", "items": {"type": "string"}, "description": "list of gear available at home"},
                "earliest": {"type": "string", "description": "no card by itself before this time of day, 24 hour HH:MM"},
            },
        },
    },
    {
        "name": "workout_plan",
        "description": (
            "Show or schedule his workout plan ('show me the workout plan'): short sessions spread through the day "
            "inside his training window, taking the moves pushup planned from his weekly split, gear and what he said hurts, "
            "one from each family that day and the ones not done yet today first, sized from his recent sets. Rest days "
            "come from the split. Without schedule it only proposes the plan; tell him in a line or two. With schedule true, "
            "after he agrees, each slot is set as a reminder through add_reminder, plus one task at the end that "
            "plans the next stretch, so they survive restarts. Never use session cron jobs for this."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "how many days ahead, 1 to 14, default 7"},
                "per_day": {"type": "integer", "description": "sessions a day, 1 to 6; default the workout.per_day setting"},
                "schedule": {"type": "boolean", "description": "true sets the reminders; false or left out only proposes"},
            },
        },
    },
])


def _dir(key, default):
    return Path(os.path.expanduser(settings.get(key) or os.environ.get(key.upper().replace(".", "_")) or default))


def state_dir():
    return _dir("workout.dir", "~/.local/state/pushup")


def inbox_dir():
    return _dir("workout.inbox", "~/.local/state/pushup-inbox")


def own_file():
    return inbox_dir() / f"diablo-{socket.gethostname()}.jsonl"


def custom_file():
    return inbox_dir() / "custom-exercises.json"


def used():
    """Whether anything was ever trained: pushup's own log or summary, or a line a hub wrote."""
    return any((state_dir() / name).is_file() for name in ("log.jsonl", "overview.json")) or bool(inbox_lines())


def _sync_custom():
    try:
        path = custom_file()
    except Exception:
        path = None
    exercises.swap_custom(path)


def _number(key, default, low, high):
    try:
        value = int(float(settings.get(key) or default))
    except (TypeError, ValueError):
        value = default
    return max(low, min(high, value))


def gap_s():
    return _number("workout.session_gap_min", 20, 5, 120) * 60


def read_overview():
    try:
        text = (state_dir() / "overview.json").read_text()
    except FileNotFoundError:
        return "missing", None
    except OSError:
        return "unreadable", None
    try:
        data = json.loads(text)
    except ValueError:
        return "unreadable", None
    stamp = data.get("generated") if isinstance(data, dict) else None
    if isinstance(data, dict) and data.get("schema") == 1 and isinstance(stamp, (int, float)) and not isinstance(stamp, bool) and stamp > 0:
        return "ok", data
    return "unreadable", None


def overview():
    return read_overview()[1]


def inbox_lines():
    """Every line the Diablo hubs wrote to the inbox, oldest first."""
    out = []
    folder = inbox_dir()
    if not folder.is_dir():
        return out
    for path in sorted(folder.glob("diablo-*.jsonl")):
        try:
            lines = path.read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and isinstance(entry.get("ts"), (int, float)) and not isinstance(entry.get("ts"), bool):
                out.append(entry)
    return sorted(out, key=lambda e: e["ts"])


def pending(since, lines=None):
    out = []
    for entry in inbox_lines() if lines is None else lines:
        if entry.get("result") not in ("manual", "session"):
            continue
        logged = entry.get("logged")
        if (logged if isinstance(logged, (int, float)) else entry["ts"]) > since:
            out.append(entry)
    return out


_tail_cache = {"key": None, "lines": []}


_whole_cache = {"key": None, "lines": []}


def log_tail():
    """The newest part of pushup's own log, for recent exercises, set sizes and the desktop's
    sessions. Read only, and read again only when the file changed."""
    return _read_log(_tail_cache, LOG_TAIL)


def whole_log():
    """pushup's log far enough back for the history, years of it."""
    return _read_log(_whole_cache, LOG_WHOLE)


def _read_log(cache, limit):
    path = state_dir() / "log.jsonl"
    try:
        stat = path.stat()
    except OSError:
        return []
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if cache["key"] == key:
        return list(cache["lines"])
    lines = _read_tail(path, limit)
    cache.update(key=key, lines=lines)
    return list(lines)


def _read_tail(path, limit=LOG_TAIL):
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - limit))
            raw = handle.read().decode("utf-8", "replace")
    except OSError:
        return []
    lines = raw.splitlines()
    if size > limit and lines:
        lines = lines[1:]
    out = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("ts"), (int, float)) and not isinstance(entry.get("ts"), bool):
            out.append(entry)
    return out


def _did(entry):
    did = entry.get("did")
    return did if isinstance(did, int) and not isinstance(did, bool) and did > 0 else None


def done_sets(lines=None, tail=None):
    """Every set with reps in it that is known here, oldest first: pushup's own log and the inbox."""
    out = []
    for entry in (log_tail() if tail is None else tail) + (inbox_lines() if lines is None else lines):
        if entry.get("result") in ("manual", "done") and _did(entry) and isinstance(entry.get("exercise"), str):
            out.append(entry)
    return sorted(out, key=lambda e: e["ts"])


def sessions(lines, tail=None):
    _sync_custom()
    desk = [e for e in (log_tail() if tail is None else tail) if e.get("session_id") and e.get("result") == "done"]
    lines = sorted([*lines, *desk], key=lambda e: e["ts"]) if desk else lines
    closed = {e.get("session_id") for e in lines if e.get("result") == "close"}
    out, by_id = [], {}
    for entry in lines:
        if entry.get("result") not in ("manual", "done") or not _did(entry):
            continue
        sid = entry.get("session_id") or entry.get("id") or f"line-{entry['ts']}"
        if sid not in by_id:
            ident = exercises.resolve(entry.get("exercise"))
            by_id[sid] = {"id": sid, "exercise": ident or str(entry.get("exercise") or ""), "name": exercises.name_of(entry.get("exercise")),
                          "timed": exercises.timed(entry.get("exercise")), "sets": [], "weights": [], "weight_kg": None, "weight_kind": None,
                          "start": entry["ts"], "end": entry["ts"],
                          "closed": sid in closed or not entry.get("session_id") or entry.get("result") == "done",
                          "source": "desktop" if entry.get("result") == "done" else entry.get("source") or "diablo"}
            out.append(by_id[sid])
        session = by_id[sid]
        session["sets"].append(entry["did"])
        w = entry.get("weight_kg")
        w_val = round(float(w), 2) if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0 else None
        session["weights"].append(w_val)
        if w_val is not None:
            session["weight_kg"] = w_val
            session["weight_kind"] = entry.get("weight_kind") or "total"
        session["end"] = max(session["end"], entry["ts"])
        if entry.get("effort") in EFFORTS:
            session["effort"] = entry["effort"]
    for entry in lines:
        # A rest still counting keeps its session open past the gap, so a long named rest stays one session.
        if entry.get("result") == "rest_timer" and entry.get("session_id") in by_id and not entry.get("stop"):
            until = entry.get("until")
            if isinstance(until, (int, float)) and not isinstance(until, bool):
                by_id[entry["session_id"]]["rest_until"] = max(by_id[entry["session_id"]].get("rest_until", 0), until)
    return out


def current(lines, now):
    """The session still open: the newest, unless it was closed or went quiet for longer than the gap."""
    found = sessions(lines)
    if not found:
        return None
    session = max(found, key=lambda s: s["end"])
    if session["closed"] or now - max(session["end"], session.get("rest_until", 0)) > gap_s():
        return None
    return session


def training(now=None):
    """Whether a session is open right now, for hub/packs.py."""
    return current(inbox_lines(), time.time() if now is None else now) is not None


def last_exercise(lines, data, tail=None):
    """The exercise logged last anywhere, as (id or old name, reps)."""
    sets = done_sets(lines, tail)
    newest = sets[-1] if sets else None
    last = (data or {}).get("last") or {}
    if isinstance(last.get("ts"), (int, float)) and _did(last) and isinstance(last.get("exercise"), str):
        if newest is None or last["ts"] > newest["ts"]:
            newest = last
    if newest is None:
        return None
    return exercises.resolve(newest["exercise"]) or newest["exercise"], newest["did"]


def recent(lines=None, tail=None, limit=8):
    """The exercises he logged lately, newest first, by their correct names."""
    seen, out = set(), []
    for entry in reversed(done_sets(lines, tail)):
        ident = exercises.resolve(entry["exercise"])
        if ident and ident not in seen:
            seen.add(ident)
            out.append(exercises.entry(ident))
        if len(out) >= limit:
            break
    return out


def usual_reps(ident, lines=None, tail=None):
    history = [e["did"] for e in done_sets(lines, tail) if exercises.resolve(e["exercise"]) == ident][-6:]
    if not history:
        return 30 if exercises.BY_ID.get(ident, {}).get("timed") else 10
    return max(1, int(round(statistics.median(history))))


def format_weight(weight_kg, weight_kind=None):
    if not isinstance(weight_kg, (int, float)) or isinstance(weight_kg, bool) or weight_kg <= 0:
        return ""
    num = int(weight_kg) if float(weight_kg).is_integer() else round(float(weight_kg), 1)
    if weight_kind == "added":
        return f"+{num} kg"
    if weight_kind == "assisted":
        return f"-{num} kg"
    return f"{num} kg"


def describe(entry):
    if entry.get("result") == "session":
        name = entry.get("label") or entry.get("activity") or "training"
        return f"{name}, {entry.get('minutes')} min, {entry.get('effort') or 'normal'}"
    if entry.get("result") == "rest":
        return "rest day"
    if entry.get("result") in ("hurt", "healed"):
        spots = entry.get("spots") or []
        if spots:
            what = ", ".join(f"{s[1]} {s[0]}" for s in spots if isinstance(s, list) and len(s) >= 2)
            return f"{entry['result']}: {what}"
        return f"{entry['result']}: {entry.get('part') or 'body'}"
    w = format_weight(entry.get("weight_kg"), entry.get("weight_kind"))
    base = f"{entry.get('did')} {exercises.name_of(entry.get('exercise')).lower()}"
    return f"{base} @ {w}" if w else base


def _ago(arguments):
    ago = arguments.get("minutes_ago") or 0
    if isinstance(ago, bool) or not isinstance(ago, (int, float)) or not 0 <= ago <= 7 * 24 * 60:
        raise ValueError("minutes_ago must be a number of minutes, at most a week")
    return ago


def _base(now, ts, source):
    return {"id": f"diablo-{uuid.uuid4().hex[:12]}", "ts": round(ts, 3), "logged": round(now, 3), "source": source}


def _reps(value, what="did"):
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 1000:
        raise ValueError(f"{what} must be a whole number from 1 to 1000")
    return value


def _weight(arguments):
    raw = arguments.get("weight_kg")
    if raw is None or raw == "":
        return None, None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not 0 < raw <= 1000:
        raise ValueError("weight_kg must be a number from 0.5 to 1000")
    kind = str(arguments.get("weight_kind") or "total").strip().lower()
    if kind not in ("total", "added", "assisted"):
        kind = "total"
    return round(float(raw), 2), kind


def parse_where(where):
    text = " ".join(str(where or "").lower().replace("_", " ").split())
    if not text:
        return None, []
    words = text.split()
    side = None
    spots = []
    part = None
    i = 0
    while i < len(words):
        w = words[i]
        if w in ("left", "right", "both"):
            side, i = w, i + 1
            continue
        if w in ("my", "the", "and", "tendon"):
            i += 1
            continue
        matched = None
        for span in (3, 2, 1):
            if i + span > len(words):
                continue
            cand = " ".join(words[i:i + span])
            if cand in TENDON_PART:
                matched = (cand, TENDON_PART[cand], "tendon", span)
                break
            for tkey, aliases in TENDON_ALIASES.items():
                if cand in aliases:
                    matched = (tkey, TENDON_PART[tkey], "tendon", span)
                    break
            if matched:
                break
            if cand in MUSCLE_PART:
                matched = (cand, MUSCLE_PART[cand], "muscle", span)
                break
            if cand + "s" in MUSCLE_PART:
                matched = (cand + "s", MUSCLE_PART[cand + "s"], "muscle", span)
                break
        if matched:
            name, p, kind, span = matched
            sides = ("left", "right") if side in (None, "both") else (side,)
            for s in sides:
                spots.append([name, s, kind])
            part = part or p
            side, i = None, i + span
            continue
        if w in ("push", "pull", "legs", "core"):
            part = w
        elif w in ("arms", "arm"):
            part = "push"
        elif w == "back":
            part = "pull"
        i += 1
    return part, spots


def pick_exercise(raw, lines, data, now, arguments=None):
    _sync_custom()
    text = " ".join(str(raw or "").split())
    if text and not exercises.is_deictic(text):
        ident = exercises.resolve(text)
        args = arguments or {}
        if ident:
            told = {key: args[key] for key in ("group", "timed", "muscles", "tendons", "point") if args.get(key) is not None}
            known = exercises.entry(ident) or {}
            if told and known.get("custom"):
                exercises.register_custom(known["name"], path=custom_file(), **{**{k: known.get(k) for k in ("group", "timed", "muscles", "tendons", "point")}, **told})
            return ident, False
        created = exercises.register_custom(
            text,
            path=custom_file(),
            group=args.get("group"),
            timed=args.get("timed"),
            muscles=args.get("muscles"),
            tendons=args.get("tendons"),
            point=args.get("point"),
        )
        return created["id"], True
    open_now = current(lines, now)
    if open_now:
        return open_now["exercise"], False
    last = last_exercise(lines, data)
    if last:
        return last[0], False
    raise ValueError("there is no open session and nothing logged yet, so say which exercise")


def entries_for(arguments, now, lines=None, data=None, source="diablo"):
    _sync_custom()
    lines = inbox_lines() if lines is None else lines
    kind = str(arguments.get("kind") or "").strip()
    ago = _ago(arguments)
    ts = round(now - ago * 60, 3)
    if kind == "session":
        activity = " ".join(str(arguments.get("activity") or "").lower().split())
        minutes = arguments.get("minutes")
        effort = str(arguments.get("effort") or "normal").lower()
        if not activity:
            raise ValueError("a session needs the activity")
        if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or not 1 <= minutes <= 1440:
            raise ValueError("minutes must be from 1 to 1440")
        entry = _base(now, ts, source)
        entry.update(result="session", activity=activity, minutes=int(round(minutes)), effort=effort if effort in EFFORTS else "normal")
        if activity not in ACTIVITIES:
            entry["label"] = activity
        return [entry]
    if kind in ("rest", "resume_day"):
        entry = _base(now, ts, source)
        entry.update(result=kind)
        return [entry]
    if kind in ("hurt", "healed"):
        spots = arguments.get("spots") if isinstance(arguments.get("spots"), list) else []
        part, parsed_spots = parse_where(arguments.get("where"))
        all_spots = spots or parsed_spots
        if not all_spots and not part:
            raise ValueError("say which muscle, tendon, or body part hurts (e.g. 'left finger pulley', 'right medial elbow', or 'arms')")
        if all_spots and not part:
            first_name = all_spots[0][0]
            part = TENDON_PART.get(first_name) or MUSCLE_PART.get(first_name) or "push"
        entry = _base(now, ts, source)
        entry.update(result=kind, part=part)
        if all_spots:
            entry["spots"] = all_spots
        return [entry]
    if kind == "close":
        open_now = current(lines, now)
        if open_now is None:
            raise ValueError("no session is open")
        entry = _base(now, now, source)
        entry.update(result="close", session_id=open_now["id"])
        return [entry]
    if kind == "set":
        reps = [_reps(arguments.get("did"))]
    elif kind == "sets":
        raw = arguments.get("reps")
        if not isinstance(raw, list) or not raw:
            raise ValueError("reps must be a list with one number a set")
        if len(raw) > MAX_SETS:
            raise ValueError(f"at most {MAX_SETS} sets at once")
        reps = [_reps(value, "each set's reps") for value in raw]
    else:
        raise ValueError("kind must be set, sets, close, session, hurt, healed, rest, or resume_day")
    weight_kg, weight_kind = _weight(arguments)
    felt = str(arguments.get("effort") or "").lower()
    felt = felt if felt in EFFORTS else None
    ident, created = pick_exercise(arguments.get("exercise"), lines, data, now, arguments)
    open_now = current(lines, now)
    first_ts = ts - SET_SPACING_S * (len(reps) - 1)
    step = SET_SPACING_S
    if open_now and open_now["exercise"] == ident and first_ts - max(open_now["end"], open_now.get("rest_until", 0)) <= gap_s() \
            and ts + 1 >= open_now["start"]:
        sid, start_no = open_now["id"], len(open_now["sets"]) + 1
        if first_ts <= open_now["end"]:
            first_ts = open_now["end"] + 0.001
            step = max(0.001, (ts - first_ts) / (len(reps) - 1)) if len(reps) > 1 else 0
    else:
        sid, start_no = f"s-{uuid.uuid4().hex[:10]}", 1
    meta = exercises.entry(ident) or {}
    out = []
    for index, did in enumerate(reps):
        entry = _base(now, first_ts + step * index, source)
        entry.update(result="manual", exercise=exercises.stored(ident), did=did, session_id=sid, set_no=start_no + index)
        if felt:
            entry["effort"] = felt
        if weight_kg is not None:
            entry["weight_kg"] = weight_kg
            entry["weight_kind"] = weight_kind
        if created or meta.get("custom"):
            if meta.get("muscles"):
                entry["muscles"] = meta["muscles"]
            if meta.get("tendons"):
                entry["tendons"] = meta["tendons"]
            if meta.get("point"):
                entry["point"] = meta["point"]
            if meta.get("group"):
                entry["group"] = meta["group"]
            entry["timed"] = bool(meta.get("timed"))
            if created and index == 0:
                entry["added_custom"] = True
        out.append(entry)
    return out


def entry_for(arguments, now):
    """One line, for the calls that write one: a single set or a training session."""
    return entries_for(arguments, now)[0]


def log(arguments, now=None, source="diablo"):
    now = time.time() if now is None else now
    entries = entries_for(arguments, now, data=overview(), source=source)
    _append(entries)
    return entries


def reps_text(session):
    unit = " s" if session["timed"] else ""
    weights = session.get("weights") or []
    parts = []
    for idx, n in enumerate(session["sets"]):
        w = format_weight(weights[idx], session.get("weight_kind")) if idx < len(weights) and weights[idx] else ""
        parts.append(f"{n}{unit} @ {w}" if w else f"{n}{unit}")
    return ", ".join(parts)


def logged_text(entries, lines_after, now):
    first = entries[0]
    res = first.get("result")
    if res == "session":
        return f"logged {describe(first)}; pushup counts it when it next reads its inbox"
    if res == "rest":
        return "marked today as a rest day; pushup will hold off when it next reads its inbox"
    if res == "resume_day":
        return "cleared today's rest day; back to today's plan"
    if res in ("hurt", "healed"):
        spots = first.get("spots") or []
        what = ", ".join(f"{s[1]} {s[0]}" + (" (tendon)" if len(s) >= 3 and s[2] == "tendon" else "") for s in spots) if spots else (first.get("part") or "body")
        return f"logged {res} ({what}); pushup protects it when it next reads its inbox"
    if res == "close":
        done = next((s for s in sessions(lines_after) if s["id"] == first["session_id"]), None)
        if done:
            return f"closed the {done['name'].lower()} session: {plural(len(done['sets']), 'set')}, {reps_text(done)}"
        return "closed the session"
    session = next((s for s in sessions(lines_after) if s["id"] == first["session_id"]), None)
    name = exercises.name_of(first["exercise"])
    w = format_weight(first.get("weight_kg"), first.get("weight_kind"))
    w_part = f" @ {w}" if w else ""
    added = " (added to your exercise library)" if first.get("added_custom") else ""
    if added and not first.get("muscles") and not first.get("group"):
        added = (" (added to your exercise library, but its name does not say what it works, so it counts for no muscle: "
                 "ask him, or pass group and muscles on the next set)")
    if len(entries) == 1:
        said = f"logged set {first['set_no']} of {name.lower()}: {first['did']}{' s' if session and session['timed'] else ''}{w_part}{added}"
    else:
        said = f"logged {plural(len(entries), 'set')} of {name.lower()}: " + ", ".join(str(e["did"]) for e in entries) + f"{w_part}{added}"
    if session and len(session["sets"]) > len(entries):
        said += f" (this session: {reps_text(session)})"
    return said + "; pushup counts it when it next reads its inbox"


def night(ts, data=None):
    """Between the end of his day and the morning: no rest counts and no next set then. The day's end is pushup's
    own (overview.json carries it), so the hub never promises a rest the desktop won't show."""
    end_h = (data or {}).get("day_ends")
    if isinstance(end_h, bool) or not isinstance(end_h, int) or not 0 <= end_h <= 23:
        end_h = _number("workout.day_ends", DAY_END_H, 0, 23)
    hour = dt.datetime.fromtimestamp(ts).hour
    if end_h < DAY_ROLL_H:
        return end_h <= hour < DAY_ROLL_H
    return hour >= end_h or hour < DAY_ROLL_H


def clock_text(value):
    """A time of day as HH:MM, or None when it isn't one."""
    m = re.fullmatch(r"(\d{1,2})(?::([0-5]\d))?", str(value).strip())
    return f"{int(m[1]):02d}:{m[2] or '00'}" if m and int(m[1]) < 24 else None


def _rest_minutes(arguments):
    raw = arguments.get("rest_minutes")
    if raw is None or raw == "":
        return REST_DEFAULT_MIN
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not 0 <= raw <= REST_MAX_MIN:
        raise ValueError(f"rest_minutes must be from 0 to {REST_MAX_MIN}")
    return raw


def rest_after(entries, arguments, now, lines_after=None):
    """After a set said just now: a rest line in the inbox, which pushup on the desktop shows as the rest bubble and
    follows with the next set's card. Returns what to tell him about it, or "" when no rest starts."""
    first = entries[0]
    if first.get("result") != "manual":
        return ""
    lines = inbox_lines() if lines_after is None else lines_after
    if (arguments.get("minutes_ago") or 0) > 0:
        return ""
    minutes = _rest_minutes(arguments)
    last = entries[-1]
    total = int(_number("workout.sets", SESSION_SETS, 1, 10))
    until = now + minutes * 60
    data = overview()
    if not minutes or last["set_no"] >= total or night(now, data) or night(until, data):
        stop_running_rest(lines, now)
        if not minutes:
            return ""
        if last["set_no"] >= total:
            return f"that's the session, {plural(last['set_no'], 'set')}"
        return "no rest count this late, the next set is for tomorrow"
    session = next((x for x in sessions(lines) if x["id"] == last["session_id"]), None)
    entry = _base(now, now, "diablo")
    entry.update(result="rest_timer", until=round(until, 3), minutes=minutes, exercise=last["exercise"],
                 session_id=last["session_id"], set_no=last["set_no"] + 1, sets=total, did=last["did"],
                 timed=int(bool(session and session["timed"])))
    _append([entry])
    at = dt.datetime.fromtimestamp(until).strftime("%H:%M")
    return f"rest {minutes:g} min, set {last['set_no'] + 1} at {at}"


def stop_running_rest(lines, now):
    """A set said with no rest after it ends a rest still counting on the desktop, so its next-set card never comes
    for a set he already did."""
    rests = [e for e in lines if e.get("result") == "rest_timer"]
    newest = rests[-1] if rests else None
    if newest and not newest.get("stop") and isinstance(newest.get("until"), (int, float)) and newest["until"] > now:
        entry = _base(now, now, "diablo")
        entry.update(result="rest_timer", stop=1, session_id=newest.get("session_id"))
        _append([entry])


def _append(entries):
    path = own_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as handle:
        for entry in entries:
            handle.write(json.dumps(entry) + "\n")


def spread(moves):
    """Moves interleaved by group in their ranked order, so a full body day's few sessions are not all core."""
    buckets = {}
    for move in moves:
        info = exercises.entry(exercises.resolve(move) or move) or {}
        buckets.setdefault(info.get("group") or "other", []).append(move)
    out, rows = [], list(buckets.values())
    while any(rows):
        for row in rows:
            if row:
                out.append(row.pop(0))
    return out


def plan_slots(now=None, days=7, per_day=None, lines=None, tail=None):
    """Short sessions at sensible times: a few a day inside the window, a rest day, groups in turn."""
    now_dt = dt.datetime.fromtimestamp(time.time() if now is None else now)
    per_day = per_day or _number("workout.per_day", 3, 1, 6)
    lines = inbox_lines() if lines is None else lines
    tail = log_tail() if tail is None else tail
    window = str(settings.get("workout.window") or "10:00-20:00")
    try:
        begin, end = (dt.datetime.strptime(part.strip(), "%H:%M").time() for part in window.split("-", 1))
    except ValueError:
        begin, end = dt.time(10), dt.time(20)
    rest = str(settings.get("workout.rest_day") or "sun").strip().lower()[:3]
    span = (end.hour * 60 + end.minute) - (begin.hour * 60 + begin.minute)
    if span < 60:
        begin, span = dt.time(10), 600
    count = per_day
    earliest = dt.time.fromisoformat(clock_text((overview() or {}).get("earliest")) or "00:00")
    if earliest > begin:
        first = earliest.hour * 60 + earliest.minute
        span = min(max(60, begin.hour * 60 + begin.minute + span - first), max(0, 1425 - first))
        begin, count = earliest, max(1, min(per_day, span // 60))
    week = (overview() or {}).get("plan", {}).get("week")
    week = week if isinstance(week, dict) else {}
    have = recent(lines, tail, limit=20)
    choices = {group: [e["id"] for e in have if e["group"] == group][:2] or [PLAN_DEFAULT[group]] for group in PLAN_GROUPS}
    turns = {group: 0 for group in PLAN_GROUPS}
    slots, order, planned_times, last = [], 0, {}, None
    for offset in range(days):
        day = now_dt.date() + dt.timedelta(days=offset)
        planned = week.get(day.isoformat())
        planned = planned if isinstance(planned, dict) else None
        if planned and planned.get("rest"):
            continue
        moves = spread([m for m in (planned or {}).get("moves") or [] if isinstance(m, str) and m])
        timed_moves = set((planned or {}).get("timed") or [])
        if not planned and WEEKDAYS[day.weekday()] == rest:
            continue
        for index in range(count):
            minute = begin.hour * 60 + begin.minute + round(span * (index + 0.5) / count / 15) * 15
            at = dt.datetime.combine(day, dt.time(minute // 60 % 24, minute % 60))
            if at < now_dt + dt.timedelta(minutes=30):
                continue
            if moves:
                move = min(moves, key=lambda m: (m == last, planned_times.get(m, 0)))
                planned_times[move] = planned_times.get(move, 0) + 1
                last = move
                ident = exercises.resolve(move) or move
                info = dict(exercises.entry(ident) or {"name": exercises.name_of(move), "group": "full"})
                info["timed"] = move in timed_moves
                group = info.get("group") or "full"
            else:
                group = PLAN_GROUPS[order % len(PLAN_GROUPS)]
                order += 1
                pool = choices[group]
                ident = pool[turns[group] % len(pool)]
                turns[group] += 1
                info = exercises.entry(ident)
            reps = usual_reps(ident, lines, tail)
            slots.append({"at": at.strftime("%Y-%m-%dT%H:%M"), "exercise": ident, "name": info["name"], "group": group,
                          "sets": 3, "reps": reps, "timed": info["timed"]})
    return slots


def slot_text(slot):
    amount = f"{slot['reps']} seconds" if slot["timed"] else f"{slot['reps']}"
    return f"{slot['name']}: 3 sets of {amount}"


def plan(arguments, now=None):
    days = arguments.get("days") or 7
    per_day = arguments.get("per_day") or None
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 14:
        return "not planned: days must be from 1 to 14"
    if per_day is not None and (isinstance(per_day, bool) or not isinstance(per_day, int) or not 1 <= per_day <= 6):
        return "not planned: per_day must be from 1 to 6"
    slots = plan_slots(now, days, per_day)
    if not slots:
        return "nothing to plan: no slot is left in the window for those days"
    lines = [f"{s['at'].replace('T', ' ')}  {slot_text(s)}" for s in slots]
    if not arguments.get("schedule"):
        return (f"proposed {plural(len(slots), 'session')} over {plural(days, 'day')}:\n" + "\n".join(lines) +
                "\nnothing is set yet; call again with schedule true once he agrees")
    reminders = parts.other("reminders", "reminders")
    if reminders is None:
        return "not planned: this hub has no reminders to put the sessions in"
    pending_plan = [row for row in reminders.upcoming() or [] if str(row.get("text") or "").startswith(PLAN_TASK)
                    and float(row.get("next_due") or 0) > (time.time() if now is None else now) + 600]
    if pending_plan:
        return (f"not planned: a plan is already scheduled, and reminder #{pending_plan[0].get('id')} plans the next stretch; "
                "cancel that plan's reminders with cancel_reminder first if he wants a new one")
    failed = []
    for slot in slots:
        said = reminders.call("add_reminder", {"text": slot_text(slot), "due": slot["at"]})
        if said.startswith("not set"):
            failed.append(f"{slot['at']}: {said}")
    from ... import events

    events.publish({"kind": "panel", "modules": ["reminders", "today"]})
    set_count = len(slots) - len(failed)
    head = f"set {set_count} of {plural(len(slots), 'reminder')}"
    if set_count:
        last = dt.datetime.fromisoformat(slots[-1]["at"]) + dt.timedelta(hours=1)
        said = reminders.call("add_reminder", {
            "text": f"{PLAN_TASK} {days} days of workouts: call workout_plan with days {days} and schedule true, then tell him in one line.",
            "due": last.strftime("%Y-%m-%dT%H:%M"), "task": True,
        })
        head += (f", and the task that plans the next stretch was not set ({said})" if said.startswith("not set")
                 else f", and a task at {last.strftime('%a %H:%M')} to plan the next stretch")
    else:
        head += ", so nothing will plan the next stretch"
    return head + (":\n" + "\n".join(failed) if failed else "")


def exercises_text(query):
    _sync_custom()
    if str(query or "").strip():
        hits = exercises.search(query)
        if not hits:
            return f"no exercise matches {query!r} yet; you can log it directly with workout_log and it will be added automatically"
        parts = [f"{h['name']} ({h['group']})" + (f": {h['point']}" if h.get("point") else "") for h in hits]
        return "matches:\n" + "\n".join(parts)
    have = recent()
    defaults = [exercises.entry(i) for i in exercises.DEFAULTS if i not in {e["id"] for e in have}]
    return "recent: " + (", ".join(e["name"] for e in have) or "none yet") + "\ndefaults: " + ", ".join(e["name"] for e in defaults)


def listed_names(names):
    return ", ".join(exercises.name_of(name) for name in names)


def by_family(plan_data):
    """His list by the family each exercise takes turns in, as pushup sorted it: {family: [names]}."""
    out = {}
    for row in plan_data.get("list") or []:
        out.setdefault(row.get("family") or row.get("group") or "other", []).append(row.get("id"))
    return out


def how_often(family, plan_data):
    if set((plan_data.get("split") or {}).values()) - {"full", "rest", "climbing", "gym"}:
        return "on the days his split has it"
    return "every day" if family in (plan_data.get("daily_families") or []) else "about every other day"


def family_turns(name, plan_data, gone=(), new=()):
    """Where an added exercise lands, in words. None for a stretch, or before pushup synced its families."""
    known = plan_data.get("families") or {}
    family = known.get(name)
    if not family:
        return None
    with_it = [*by_family(plan_data).get(family, []), *(n for n in new if known.get(n) == family)]
    others = [n for n in dict.fromkeys(with_it) if n != name and n not in gone]
    often = how_often(family, plan_data)
    return (f"{exercises.name_of(name)} takes turns with {listed_names(others)}, one of them {often}" if others
            else f"{exercises.name_of(name)} comes up {often}")


def wanted_moves(args, key, stretches=()):
    """The moves and stretches named under add or remove, as pushup calls them."""
    out, known = [], {exercises.squash(name): name for name in stretches}
    for raw in args.get(key) or []:
        stretch = known.get(exercises.squash(raw)) or known.get(exercises.squash(re.sub(r"\s+stretch$", "", str(raw), flags=re.I)))
        if stretch:
            out.append(stretch)
            continue
        ident = exercises.resolve(raw)
        if not ident:
            near = exercises.closest(raw)
            raise ValueError(f"no exercise called {raw!r}" + (f"; closest: {', '.join(near)}" if near else ""))
        out.append(exercises.stored(ident))
    return list(dict.fromkeys(out))


def list_change(args, plan_data, run=None):
    """What add and remove come to: (the moves to write down for pushup, the lines to say). A move on the card that is
    up is taken off there, so the card moves on and can undo it. The synced list can be minutes old, so it only words
    the answer: every named move is written down, and pushup ignores what changes nothing."""
    if any(not isinstance(args.get(key) or [], list) for key in ("add", "remove")):
        raise ValueError("add and remove take lists of exercise names")
    said, remove = [], [name for name in args.get("remove") or [] if not exercises.is_deictic(name)]
    this = len(remove) < len(args.get("remove") or [])
    stretches = plan_data.get("stretch_names") or plan_data.get("stretches") or []
    payload = {"add": wanted_moves(args, "add", stretches), "remove": wanted_moves({"remove": remove}, "remove", stretches)}
    up = desk_card(run) if this or payload["remove"] else None
    showing = (up or {}).get("exercise")
    if this and not showing:
        raise ValueError("no card is up, so name the exercise to remove")
    if showing and (this or showing in payload["remove"]):
        answer = card_command("remove", run=run)
        if answer.get("said") in ("removed", "last_one", "no_move"):
            said.append(answer["say"])
            payload["remove"] = [name for name in payload["remove"] if name != showing]
        elif showing not in payload["remove"]:
            payload["remove"].append(showing)
    mine = [e.get("id") for e in plan_data.get("list") or []]
    both = [*mine, *(plan_data.get("stretches") or [])]
    if mine:
        absent = [name for name in payload["remove"] if name not in both]
        there = [name for name in payload["add"] if name in both]
        said += [f"not on the list at the last sync: {listed_names(absent)}"] if absent else []
        said += [f"already on the list at the last sync: {listed_names(there)}"] if there else []
        if payload["remove"] and not payload["add"] and not set(mine) - set(payload["remove"]):
            raise ValueError("at least one exercise has to stay on the list")
    said += [joins for name in payload["add"] if name not in both and (joins := family_turns(name, plan_data, payload["remove"], payload["add"]))]
    needs = plan_data.get("needs") or {}
    said += [f"{exercises.name_of(name)} needs {needs[name]} before it comes up" for name in payload["add"] if name in needs]
    return {key: names for key, names in payload.items() if names}, said


def config_update(arguments, now=None, run=None):
    now = time.time() if now is None else now
    args = arguments or {}
    payload, said = {}, []
    changing = bool(args.get("add") or args.get("remove"))
    if isinstance(args.get("split"), dict) and args["split"]:
        clean = {}
        for k, v in args["split"].items():
            d = str(k).strip().lower()[:3]
            f = str(v).strip().lower()
            if d not in WEEKDAYS:
                raise ValueError(f"unknown day {k!r}; use mon..sun")
            if f not in DAY_TYPES:
                raise ValueError(f"unknown focus {v!r}; use {', '.join(DAY_TYPES)}")
            clean[d] = f
        payload["split"] = clean
    if isinstance(args.get("goals"), list) and args["goals"]:
        bad = [g for g in args["goals"] if str(g).strip().lower() not in VALID_GOALS]
        if bad:
            raise ValueError(f"unknown goals {bad}; pick from {', '.join(VALID_GOALS)}")
        payload["goals"] = [str(g).strip().lower() for g in args["goals"]]
    if isinstance(args.get("gear"), list):
        bad = [g for g in args["gear"] if str(g).strip().lower() not in VALID_GEAR]
        if bad:
            raise ValueError(f"unknown gear {bad}; pick from {', '.join(VALID_GEAR)}")
        payload["gear"] = [str(g).strip().lower() for g in args["gear"]]
    if args.get("earliest") not in (None, ""):
        payload["earliest"] = clock_text(args["earliest"])
        if not payload["earliest"]:
            raise ValueError(f"earliest must be a time like 12:00, not {args['earliest']!r}")
    if changing:
        moves, said = list_change(args, (overview() or {}).get("plan") or {}, run)
        payload.update(moves)
        if not payload:
            return "; ".join(said)
    if not payload:
        plan_data = (overview() or {}).get("plan") or {}
        if not plan_data:
            return "no workout config synced yet; pass add, remove, split, goals, gear, or earliest to set them"
        lines = []
        if plan_data.get("list"):
            blocked = [f"{exercises.name_of(e.get('id'))} ({e['needs']})" for e in plan_data["list"] if e.get("needs")]
            lines.append(f"{len(plan_data['list'])} exercises on the list, one from each family on its day:")
            lines += [f"{family}, {how_often(family, plan_data)}: {listed_names(names)}" for family, names in by_family(plan_data).items()]
            lines += ["missing gear: " + ", ".join(blocked)] if blocked else []
        if plan_data.get("stretches"):
            lines.append("stretches: " + listed_names(plan_data["stretches"]))
        if plan_data.get("split"):
            lines.append("split: " + ", ".join(f"{d}={plan_data['split'].get(d, '?')}" for d in WEEKDAYS))
        if plan_data.get("goals"):
            lines.append("goals: " + ", ".join(plan_data["goals"]))
        if "gear" in plan_data:
            lines.append("gear: " + (", ".join(plan_data["gear"]) or "floor and wall only"))
        if (overview() or {}).get("earliest"):
            lines.append("no card by itself before: " + overview()["earliest"])
        return "\n".join(lines) or "no workout config set yet"
    entry = _base(now, now, "diablo")
    entry.update(result="config", **payload)
    path = own_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as handle:
        handle.write(json.dumps(entry) + "\n")
    summary_parts = []
    if "add" in payload:
        summary_parts.append("added " + listed_names(payload["add"]))
    if "remove" in payload:
        summary_parts.append("removed " + listed_names(payload["remove"]))
    if "split" in payload:
        summary_parts.append("split " + ", ".join(f"{k}={v}" for k, v in payload["split"].items()))
    if "goals" in payload:
        summary_parts.append("goals " + ", ".join(payload["goals"]))
    if "gear" in payload:
        summary_parts.append("gear " + (", ".join(payload["gear"]) or "none"))
    if "earliest" in payload:
        summary_parts.append("no card by itself before " + payload["earliest"])
    return "; ".join(["updated workout config (" + "; ".join(summary_parts) + "); pushup applies it on next sync", *said])


def day_of(ts):
    return (dt.datetime.fromtimestamp(ts) - dt.timedelta(hours=DAY_ROLL_H)).date().isoformat()


def plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "s")


def day_name(date, today):
    try:
        day = dt.date.fromisoformat(date)
        now = dt.date.fromisoformat(today)
    except (TypeError, ValueError):
        return date or ""
    gap = (now - day).days
    if gap == 0:
        return "Today"
    if gap == 1:
        return "Yesterday"
    return f"{day.strftime('%a')} {day.day} {day.strftime('%b')}"


def day_moves(sets):
    """One day's sets by exercise, in the order he first did them."""
    moves = {}
    for entry in sets:
        ident = exercises.resolve(entry["exercise"])
        known = exercises.entry(ident) if ident else None
        key = ident or exercises.clean_id(entry["exercise"])
        move = moves.setdefault(key, {
            "id": key, "name": exercises.name_of(entry["exercise"]), "group": (known or {}).get("group") or "other",
            "timed": bool(known and known.get("timed")), "sets": [], "kg": [], "kinds": []})
        weight = entry.get("weight_kg")
        heavy = isinstance(weight, (int, float)) and not isinstance(weight, bool) and weight > 0
        move["sets"].append(entry["did"])
        move["kg"].append(round(float(weight), 2) if heavy else None)
        move["kinds"].append((entry.get("weight_kind") or "total") if heavy else None)
    return [move if any(move["kg"]) else {k: v for k, v in move.items() if k not in ("kg", "kinds")} for move in moves.values()]


def trainings(lines, log, now):
    """Every training logged as a whole (climbing, a run), oldest first. A day's activity that pushup's own
    log has is not read from the inbox too, as pushup counts it; two runs in the inbox are two runs."""
    out, had, seen = [], set(), set()
    for mine, entry in [*((True, e) for e in log), *((False, e) for e in lines)]:
        minutes = entry.get("minutes")
        if entry.get("result") != "session" or entry["ts"] > now or isinstance(minutes, bool) or not isinstance(minutes, (int, float)):
            continue
        day = day_of(entry["ts"])
        what = entry.get("label") or entry.get("activity") or "training"
        key = (day, entry.get("activity"))
        if entry.get("id") and entry["id"] in seen or not mine and key in had:
            continue
        seen.add(entry.get("id"))
        if mine:
            had.add(key)
        out.append({"day": day, "ts": entry["ts"], "what": str(what)[:60], "minutes": int(minutes),
                    "effort": entry.get("effort") if entry.get("effort") in EFFORTS else None})
    return sorted(out, key=lambda one: one.pop("ts"))


def wanted_days(since, until, today):
    try:
        first, last = dt.date.fromisoformat(str(since)), min(dt.date.fromisoformat(str(until)), today)
    except ValueError:
        raise ValueError("since and until are dates like 2026-03-10")
    if (last - first).days >= MAX_DAYS:
        raise ValueError(f"at most {MAX_DAYS} days at a time")
    return [(first + dt.timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]


def days(since, until, now=None):
    """The history the app draws: a row per training day (07:00 to 07:00) from since to until, rest days
    included, each with its exercises and their sets and the trainings logged as a whole. first is the first
    day anything was logged; a day before it is unknown, not a rest day."""
    now = time.time() if now is None else now
    _sync_custom()
    today = day_of(now)
    asked = wanted_days(since, until, dt.date.fromisoformat(today))
    lines, log_lines = inbox_lines(), whole_log()
    by_day, seen = {}, set()
    for entry in done_sets(lines, log_lines):
        if entry["ts"] > now or (entry.get("id") and entry["id"] in seen):
            continue
        seen.add(entry.get("id"))
        by_day.setdefault(day_of(entry["ts"]), []).append(entry)
    whole = {}
    for one in trainings(lines, log_lines, now):
        whole.setdefault(one.pop("day"), []).append(one)
    return {
        "today": today, "first": min([*by_day, *whole], default=None), "now": now,
        "days": [{"day": day, "moves": day_moves(by_day.get(day, [])), "trainings": whole.get(day, [])} for day in asked],
    }


def push_ups_today(data, waiting):
    day = data.get("day")
    return sum(
        e.get("did", 0) for e in waiting
        if e.get("result") == "manual" and day_of(e["ts"]) == day
        and "".join(ch for ch in str(e.get("exercise", "")).lower() if ch.isalnum()) in PUSH_UPS
    )


def today_sessions(lines, now):
    day = day_of(now)
    return [s for s in sessions(lines) if day_of(s["end"]) == day]


def session_line(session):
    return f"{session['name']}, {plural(len(session['sets']), 'set')}: {reps_text(session)}"


def stats_text(data, waiting, lines=(), now=None):
    now = time.time() if now is None else now
    if data is None:
        out = ["No training overview on this hub yet: pushup's overview.json has not synced here."]
    else:
        today = data.get("today") or {}
        out = [f"Today ({data.get('day')}): {today.get('line') or 'no sets yet'}."]
        day_plan = data.get("plan") or {}
        if day_plan:
            line = f"Plan: {day_plan.get('label') or day_plan.get('focus')}"
            if day_plan.get("reason"):
                line += f" ({day_plan['reason']})"
            out.append(line + ".")
            moves = day_plan.get("moves") or [e.get("id") for e in day_plan.get("next_exercises") or []]
            if moves and not day_plan.get("rest") and data.get("day") == day_of(now):
                today_round = day_plan.get("round") or {}
                if today_round:
                    whole = len(today_round.get("done") or []) + len(today_round.get("left") or [])
                    out.append(f"Today's exercises done: {len(today_round.get('done') or [])} of {whole}"
                               + (f", still to come: {listed_names(today_round['left'])}" if today_round.get("left") else "") + ".")
                else:
                    out.append("Moves today: " + ", ".join(exercises.name_of(m) for m in moves[:6] if isinstance(m, str)) + ".")
            if day_plan.get("goals"):
                out.append("Goals: " + ", ".join(day_plan["goals"]) + ".")
            guessed = day_plan.get("recovery") != "reported"
            if guessed and day_plan.get("sore_parts"):
                out.append("Recovering muscles: " + ", ".join(day_plan["sore_parts"]) + ".")
            if guessed and day_plan.get("sore_tendons"):
                out.append("Recovering tendons: " + ", ".join(day_plan["sore_tendons"]) + ".")
            if day_plan.get("hurting_tendons"):
                out.append("Protected tendons: " + ", ".join(f"{h['side']} {h['label'].lower()}" for h in day_plan["hurting_tendons"]) + ".")
            if day_plan.get("hurting_muscles"):
                out.append("Sore muscles: " + ", ".join(f"{h['side']} {h['label'].lower()}" for h in day_plan["hurting_muscles"]) + ".")
        challenge = data.get("challenge")
        if challenge:
            out.append(
                f"Push-up challenge day {challenge.get('day')} of {challenge.get('days')}:"
                f" {challenge.get('done')} of {challenge.get('target')} push-ups, {challenge.get('left')} left."
            )
        out.append(f"Streak: {data.get('streak', 0)} days.")
        if today.get("trained"):
            out.append("Trained today: " + ", ".join(map(str, today["trained"])) + ".")
        days = (data.get("timeline") or {}).get("recent") or []
        for day in days[1:7]:
            out.append(f"{day.get('date')}: {'; '.join(day.get('lines') or []) or 'nothing'}.")
        neglected = (data.get("week") or {}).get("neglected") or []
        if neglected:
            out.append("Least worked this week: " + ", ".join(neglected) + ".")
        age = now - float(data.get("generated") or 0)
        if age > STALE_S:
            out.append(f"This overview is {round(age / 3600)} h old; the desktop has not updated it since.")
    open_now = current(list(lines), now)
    if open_now:
        out.append(f"Open session: {session_line(open_now)}, last set {ago(now - open_now['end'])}.")
    done = [s for s in today_sessions(list(lines), now) if not open_now or s["id"] != open_now["id"]]
    if done:
        out.append("Sessions today: " + "; ".join(f"{session_line(s)} at {time.strftime('%H:%M', time.localtime(s['end']))}" for s in done) + ".")
    if waiting:
        out.append("Logged here, not counted by pushup yet: " + "; ".join(describe(e) for e in waiting) + ".")
    return "\n".join(out)


def card_run(argv, run=None):
    """pushup's card command on the desk box, as its JSON answer; unreachable when the box is not."""
    from ... import deskbox

    try:
        done = deskbox.run(["pushup/pushup", "card", *argv, "--json"], CARD_TIMEOUT_S, connect=CARD_CONNECT_S, run=run)
    except deskbox.Unreachable:
        return {"said": "unreachable"}
    try:
        found = json.loads(deskbox.last_json(done.stdout) or "{}")
    except ValueError:
        found = {}
    return found if isinstance(found, dict) and found else {"said": "unreachable"}


def desk_card(run=None):
    """The card on the desk right now ({"kind", "phase", "name", ...}), or None."""
    state = card_run([], run)
    return None if state.get("phase") in (None, "none") else state


def card_command(cmd, minutes=None, run=None):
    """Send one of cardwords.COMMANDS to the desk's card; the answer, with the line to say."""
    if cmd not in cardwords.COMMANDS:
        raise ValueError(f"no card command {cmd}")
    argv = [cmd]
    if cmd == "snooze":
        argv.append(str(max(1, min(cardwords.SNOOZE_MAX, int(minutes or cardwords.SNOOZE_DEFAULT)))))
    answer = card_run(argv, run)
    return {**answer, "say": cardwords.spoken(answer)}


def card_turn(text, run=None):
    """A short line that is a card command, carried out with no model turn when a card is up: the
    line to say, or None to let the brain have it."""
    found = cardwords.command(text)
    if found is None:
        return None
    answer = card_command(*found, run=run)
    return None if answer.get("said") in ("no_card", "unreachable", "nothing_undo") else answer["say"]


def call(name, arguments):
    if name == "workout_card":
        arguments = arguments or {}
        try:
            return card_command(str(arguments.get("command") or ""), arguments.get("minutes"))["say"]
        except (TypeError, ValueError) as error:
            return f"not sent: {error}"
    if name == "workout_log":
        arguments = arguments or {}
        now = time.time()
        try:
            if arguments.get("kind") in ("set", "sets"):
                _rest_minutes(arguments)  # a bad rest length stops the call before anything is written
            entries = log(arguments, now)
        except ValueError as error:
            return f"not logged: {error}"
        except OSError as error:
            return f"not logged, the inbox is not writable here: {error}"
        lines = inbox_lines()
        said = logged_text(entries, lines, now)
        try:
            rest = rest_after(entries, arguments, now, lines)
        except OSError as error:
            rest = f"no rest started, the inbox is not writable here: {error}"
        return f"{said}; {rest}" if rest else said
    if name == "workout_stats":
        data = overview()
        lines = inbox_lines()
        return stats_text(data, pending(float((data or {}).get("generated") or 0), lines), lines)
    if name == "workout_exercises":
        return exercises_text((arguments or {}).get("query"))
    if name == "workout_config":
        try:
            return config_update(arguments or {})
        except ValueError as error:
            return f"not updated: {error}"
        except OSError as error:
            return f"not updated, the inbox is not writable here: {error}"
    if name == "workout_plan":
        return plan(arguments or {})
    raise LookupError(name)


def act(action, args):
    args = dict(args or {})
    if action == "card":
        return card_command(str(args.get("command") or ""), args.get("minutes"))["say"]
    if action in ("set", "sets", "close", "rest", "resume_day", "hurt", "healed"):
        try:
            entries = log({**args, "kind": action}, source="app")
        except OSError as error:
            from ...modules.common import ActFailed
            raise ActFailed(f"The log could not be written here: {error}")
        return logged_text(entries, inbox_lines(), time.time())
    raise ValueError(f"workout has no action {action}")


def _bars(data):
    timeline = data.get("timeline") or {}
    sets = timeline.get("sets") or {}
    days = int(timeline.get("days") or 0)
    if not days or not sets:
        return None
    start = max(0, days - BAR_DAYS)
    first = timeline.get("first")
    labels, dates = [], []
    try:
        base = dt.date.fromisoformat(first)
        labels = [(base + dt.timedelta(days=i)).strftime("%d") for i in range(start, days)]
        dates = [(base + dt.timedelta(days=i)).isoformat() for i in range(start, days)]
    except (TypeError, ValueError):
        labels = [str(i + 1) for i in range(start, days)]
        dates = [""] * len(labels)
    def padded(values):
        values = [float(v) if isinstance(v, (int, float)) else 0.0 for v in (values or [])][:days]
        return values + [0.0] * (days - len(values))

    series = [
        {"name": group, "color": GROUP_COLORS[group], "tone": GROUP_TONES[group], "values": padded(sets.get(group))[start:days]}
        for group in GROUPS
    ]
    return {"kind": "bars", "title": "Sets a day", "caption": "Last two weeks", "icon": "trend",
            "labels": labels, "dates": dates, "unit": "set", "series": series, "stacked": True}


BODY = (
    ("Upper body", ("chest", "shoulders", "triceps", "biceps", "forearms", "traps", "lats")),
    ("Core", ("upper abs", "lower abs", "obliques", "lower back", "hip flexors")),
    ("Legs", ("glutes", "quads", "hamstrings", "adductors", "calves")),
)


def day_start(day):
    try:
        return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(DAY_ROLL_H)).timestamp()
    except (TypeError, ValueError):
        return None


def pace(challenge, extra, now=None, day=None, earliest=None):
    now = time.time() if now is None else now
    done = int(challenge.get("done") or 0) + extra
    target = int(challenge.get("target") or 0)
    if target and done >= target:
        return "Done for today. Anything more is a bonus."
    deadline = float(challenge.get("deadline") or 0)
    begin = day_start(day) or deadline - 20 * 3600
    opens = clock_text(earliest)
    if opens and day_start(day):
        begin = max(begin, dt.datetime.fromisoformat(f"{day}T{opens}").timestamp())
    if begin >= deadline:
        begin = day_start(day) or deadline - 20 * 3600
    if not deadline or now <= begin:
        return f"{max(0, target - done)} to go"
    share = min(1.0, (now - begin) / (deadline - begin))
    expected = round(target * share)
    gap = done - expected
    if gap >= 0:
        return f"On pace, {target - done} to go"
    return f"{-gap} behind pace, {target - done} to go"


def muscles(data):
    week = data.get("week") or {}
    work = week.get("work") or {}
    stretch = week.get("stretch") or {}
    if not work:
        return None
    # An overview written before the abs were split has one number for both halves.
    work, stretch = ({**{m: row["abs"] for m in ("upper abs", "lower abs") if "abs" in row}, **row} for row in (work, stretch))
    groups = []
    for name, parts in BODY:
        items = [{"label": part.capitalize(), "work": round(float(work.get(part, 0) or 0), 3),
                  "stretch": round(float(stretch.get(part, 0) or 0), 3)} for part in parts]
        groups.append({"name": name, "items": items})
    neglected = week.get("neglected") or []
    block = {"kind": "muscles", "title": "Muscles this week", "groups": groups}
    if neglected:
        block["caption"] = "Least worked: " + ", ".join(neglected)
        block["neglected"] = [str(name) for name in neglected]
    return block


def ago(seconds):
    seconds = max(0, int(seconds))
    if seconds < 90:
        return "just now"
    if seconds < 5400:
        return f"{round(seconds / 60)} min ago"
    if seconds < 36 * 3600:
        return f"{round(seconds / 3600)} h ago"
    return f"{round(seconds / 86400)} days ago"


def updated(data, now):
    stamp = float(data.get("generated") or 0)
    return {"age": max(0, int(now - stamp)), "at": time.strftime("%H:%M", time.localtime(stamp)), "every": REFRESH_MIN}


def stale_line(data, now):
    return f"The log has not refreshed since {updated(data, now)['at']}, so these numbers may be behind."


def empty_block(state):
    if state == "unreadable":
        return {
            "kind": "notice", "state": "unreadable", "tone": "fail", "retry": True, "title": "I cannot read the training log",
            "text": "The latest update came in a form I cannot read. Every update replaces it, so the next set or the next "
                    f"{REFRESH_MIN} minute refresh should put it right.",
        }
    return {
        "kind": "notice", "state": "waiting", "retry": True, "title": "No training logged yet",
        "text": f"This fills in after your first counted set. The log refreshes after every set and at least every {REFRESH_MIN} "
                "minutes, so it should appear soon after you start. A set you tell me about in chat is counted at the next refresh.",
    }


def actions_for(data, open_now=None, last=None):
    if open_now:
        reps = open_now["sets"][-1]
        unit = " s" if open_now["timed"] else ""
        return {"kind": "actions", "items": [
            {"label": f"Add a set of {reps}{unit}", "icon": "add",
             "act": {"module": ID, "action": "set", "args": {"did": reps}}},
            {"label": f"Finish {open_now['name'].lower()}", "icon": "done", "act": {"module": ID, "action": "close", "args": {}}},
            {"label": "How am I doing?", "icon": "insights", "say": "How is my training going this week?"},
        ]}
    if last and exercises.resolve(last[0]):
        name = exercises.name_of(last[0])
        first = {"label": f"Log {last[1]} {name.lower()}", "icon": "add",
                 "act": {"module": ID, "action": "set", "args": {"exercise": exercises.resolve(last[0]), "did": last[1]}}}
    else:
        first = {"label": "Log a set", "icon": "add", "say": "I did ", "send": False}
    return {"kind": "actions", "items": [
        first,
        {"label": "I trained today", "icon": "run", "say": "I trained today: ", "send": False},
        {"label": "How am I doing?", "icon": "insights", "say": "How is my training going this week?"},
    ]}


def session_block(session, now):
    out = {"id": session["id"], "exercise": session["exercise"], "name": session["name"], "timed": session["timed"],
           "sets": list(session["sets"]), "start": session["start"], "end": session["end"],
           "at": time.strftime("%H:%M", time.localtime(session["end"])), "open": False}
    if session.get("weight_kg") is not None:
        out["weight_kg"] = session["weight_kg"]
        out["weight_kind"] = session.get("weight_kind") or "total"
    if any(session.get("weights") or ()):
        out["weights"] = list(session["weights"])
    if session.get("effort"):
        out["effort"] = session["effort"]
    return out


HISTORY_SESSIONS = 6
NEXT_SLOTS = 3


def history(lines, now, idents, tail=None):
    """The last few sessions of each exercise named, newest first: what he did, the day, how it felt."""
    wanted = {i for i in idents if i}
    found = {}
    for session in reversed(sessions(lines, tail)):
        ident = session["exercise"]
        if ident not in wanted or len(found.setdefault(ident, [])) >= HISTORY_SESSIONS:
            continue
        row = session_block(session, now)
        row["day"] = day_of(session["end"])
        found[ident].append(row)
    return found


def upcoming(lines, now, tail=None):
    """Today's next sessions from the plan, soonest first; nothing once today's are past, on a
    rest day, or when the plan cannot be read. The app labels them with today's plan."""
    today = dt.datetime.fromtimestamp(time.time() if now is None else now).date().isoformat()
    try:
        return [s for s in plan_slots(now, days=1, lines=lines, tail=tail) if s["at"].startswith(today)][:NEXT_SLOTS]
    except Exception:
        return []


def sets_block(lines, data, now, tail=None):
    _sync_custom()
    open_now = current(lines, now)
    have = recent(lines, tail)
    seen = {e["id"] for e in have}
    last = last_exercise(lines, data, tail)
    today = [dict(session_block(s, now), open=bool(open_now and s["id"] == open_now["id"])) for s in today_sessions(lines, now)]
    block = {
        "kind": "sets", "title": "Sets and reps", "gap_min": gap_s() // 60,
        "current": dict(session_block(open_now, now), open=True) if open_now else None,
        "last": {"exercise": exercises.resolve(last[0]), "name": exercises.name_of(last[0]), "did": last[1],
                 "timed": exercises.timed(last[0])} if last else None,
        "today": list(reversed(today)),
        "sets_today": sets_today(lines, data, now),
        "recent": have,
        "defaults": [exercises.entry(i) for i in exercises.DEFAULTS if i not in seen],
        "library": exercises.library(),
        "plan": (data or {}).get("plan") or None,
        "next": upcoming(lines, now, tail),
    }
    block["history"] = history(lines, now, [e["id"] for e in have] + ([open_now["exercise"]] if open_now else []), tail)
    if block["current"]:
        block["current"]["suggest"] = usual_reps(open_now["exercise"], lines, tail) if open_now["exercise"] in exercises.BY_ID else open_now["sets"][-1]
    return block


def sets_today(lines, data, now):
    """Every set today: what pushup counted, plus what it has not read from the inbox yet."""
    day = day_of(now)
    counted = int(((data or {}).get("today") or {}).get("sets", 0) or 0) if (data or {}).get("day") == day else 0
    waiting = pending(float((data or {}).get("generated") or 0), lines)
    return counted + sum(1 for e in waiting if e.get("result") == "manual" and day_of(e["ts"]) == day)


def sessions_list(lines, now):
    found = today_sessions(lines, now)
    if not found:
        return None
    open_now = current(lines, now)
    items = [{"title": s["name"], "detail": reps_text(s), "trailing": "Now" if open_now and s["id"] == open_now["id"] else
              time.strftime("%H:%M", time.localtime(s["end"]))} for s in reversed(found)]
    return {"kind": "list", "title": "Sessions today", "icon": "dumbbell", "items": items}


def week_rows(data, now_day):
    timeline = data.get("timeline") or {}
    recent = timeline.get("recent") or []
    sets = timeline.get("sets") or {}
    try:
        base = dt.date.fromisoformat(timeline.get("first"))
    except (TypeError, ValueError):
        base = None
    rows = []
    for day in recent[:7]:
        date = day.get("date", "")
        groups = {}
        if base:
            try:
                index = (dt.date.fromisoformat(date) - base).days
            except (TypeError, ValueError):
                index = -1
            for group in GROUPS:
                values = sets.get(group) or []
                if 0 <= index < len(values) and isinstance(values[index], (int, float)) and values[index]:
                    groups[group] = int(values[index])
        lines = [str(line) for line in day.get("lines") or []]
        rows.append({"title": day_name(date, now_day), "date": date, "detail": "; ".join(lines) or ("" if day.get("sets") else "Rest day"),
                     "lines": lines, "groups": groups, "trailing": plural(day.get("sets", 0), "set")})
    return rows


def panel(section):
    state, data = read_overview()
    now = time.time()
    lines = inbox_lines()
    tail = log_tail()
    waiting = pending(float((data or {}).get("generated") or 0), lines)
    open_now = current(lines, now)
    last = last_exercise(lines, data, tail)
    logger = sets_block(lines, data, now, tail)
    today_list = sessions_list(lines, now)
    if data is None:
        return [empty_block(state), logger, *([today_list] if today_list else []), actions_for(None, open_now, last)]
    blocks = []
    today = data.get("today") or {}
    challenge = data.get("challenge")
    extra = push_ups_today(data, waiting)
    streak = int(data.get("streak", 0) or 0)
    stale = stale_line(data, now) if now - float(data.get("generated") or 0) > STALE_S else None
    if challenge:
        blocks.append({
            "kind": "goal", "title": "Push-ups today", "icon": "dumbbell",
            "value": int(challenge.get("done") or 0) + extra, "max": int(challenge.get("target") or 1),
            "caption": stale or pace(challenge, extra, day=data.get("day"), earliest=data.get("earliest")),
            "updated": updated(data, now), "stale": bool(stale),
            "badges": [
                {"icon": "flame", "label": f"{streak} day streak"},
                {"icon": "done", "label": plural(today.get("sets", 0), "set") + " today"},
                {"icon": "calendar", "label": f"Day {challenge.get('day')} of {challenge.get('days')}"},
            ],
        })
    blocks.append(logger)
    blocks.append(actions_for(data, open_now, last))
    if today_list:
        blocks.append(today_list)
    trained = len(today.get("trained") or [])
    if not challenge:
        items = [{"label": "Sets today", "value": str(logger["sets_today"]), "icon": "done"},
                 {"label": "Streak", "value": str(streak), "unit": "days", "icon": "flame"}]
        if trained:
            items.append({"label": "Trained today", "value": str(trained), "icon": "run"})
        blocks.append({"kind": "stats", "items": items, "updated": updated(data, now), "stale": bool(stale),
                       **({"caption": stale} if stale else {})})
    elif trained:
        blocks.append({"kind": "stats", "items": [{"label": "Trained today", "value": str(trained), "icon": "run"}]})
    body = muscles(data)
    if body:
        blocks.append(body)
    bars = _bars(data)
    if bars:
        blocks.append(bars)
    rows = week_rows(data, data.get("day"))
    if rows:
        blocks.append({"kind": "list", "link": "days", "title": "This week", "icon": "calendar", "items": rows})
    if waiting:
        blocks.append({"kind": "list", "link": "queue", "title": "Not counted yet", "icon": "clock",
                       "items": [{"title": describe(e), "trailing": time.strftime("%H:%M", time.localtime(e["ts"]))} for e in waiting]})
    if not body and not bars and not rows:
        blocks.append({"kind": "notice", "state": "quiet", "title": "Nothing trained this week",
                       "text": "Muscles, the daily chart and the week fill in once a set is counted."})
    return blocks


def summary():
    data = overview()
    if data is None:
        return None
    challenge = data.get("challenge")
    if challenge:
        return {"label": "Push-ups", "value": str(challenge.get("done") or 0), "unit": f"/ {challenge.get('target')}", "icon": "dumbbell"}
    return {"label": "Sets today", "value": str((data.get("today") or {}).get("sets", 0)), "icon": "dumbbell"}
