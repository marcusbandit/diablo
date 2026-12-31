"""The hub's running turns, one JSON line per change, for the orb beside the cursor.

shell.qml runs this and reads its stdout. It opens /v1/events, asks GET /v1/busy, and prints
every `busy` event as {"turns": [...], "live": {"text", "since"}, "heard": stamp} (turns_line: the
live line beside the orb, and when Marcus last spoke to him mid-turn, for the receipt), asking
/v1/busy again every half minute so a missed end can not hold the orb up; a keepalive from the
hub prints {"alive": true}, so the orb can tell a quiet hub from a lost one. When the hub cannot
be reached it prints {"turns": [], "tasks": [], "needs": [], "lost": true} and tries again, so a
dropped link never leaves the orb busy.

The live task cards ride along the same way: GET /v1/tasks at the start and with every recheck,
asking for the active ones and the freshly finished ones apart, so finished cards can never
crowd a live one out of the hub's cap, then each `task` event, printed as {"tasks": [{"id", "state", "title", "step", "machine", "link",
"started_at", "finished_at", "ask"}]}. The active ones (queued, working, waiting) give the orb one moon
each; the Tasks section of the central card lists them all, finished ones too until they are
DONE_KEPT_S (FAILED_KEPT_S for a failure) old, so the list and the moons read one feed.

What waits on Marcus goes out as {"needs": [{"id", "kind", "title", "text", "since"}]}, for the count
on the orb and the list hovering it shows. The hub keeps that list, so the count is what it will ask
him aloud (hub/parts/desktop/waiting.py): GET /v1/needs with each recheck, then each `needs` event. From a hub
without one it is every pending question (GET /v1/questions and the `question` event) and every
waiting task card.

Before each connection it prints {"hub": {"url", "token"}} from config.toml, so History in the
central card reads the hub with the same pair.

Standard library only: the system python runs it, no venv.

It also carries what the brain shows on screen (`screen` events from POST /v1/screen): a small
card goes into presence.json beside the ears' own cards, a large one opens the central card
through panel.json, and an HTML page is saved under pages/ for the web view to load. An `open`
event (POST /v1/screen/open) opens the central card on Settings at its page. A `marks` event
(POST /v1/screen/marks) is one beat of marks over the real screen, or a clear, kept in marks.json
for the overlay. A `drop` event takes one card down, beside the orb or in the central card, when
the hub's on-screen store hides it (hub/parts/desktop/onscreen.py). Every beat and card carries its `item`
({id, kind, title}), and an `onscreen` event carries everything he has up with the labels setting;
it is kept in onscreen.json, fetched again with every recheck, for the labels on his drawings and for
where the hub says his orb is docked.

An `artifact` event (one was made, changed or deleted) goes out as {"artifact": id}, so the central card draws
the one it shows again. An empty id goes out with every new connection: any of them may have changed meanwhile.

A `duck` event (POST /v1/ears/duck, the brain's keep_sound_up) goes to the ears on this machine
at 127.0.0.1:8758, which keep other sound up for the rest of the conversation or turn it down again.
"""

import functools
import json
import os
import re
import socket
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")) / "diablo" / "config.toml"
STATE = Path(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")) / "diablo"
KEEP_CARDS = 3
PINNED = ("reminder",)
DROPPED_KEEP_S = 600
DROPPED_MOST = 20
KEEP_PAGES = 20
PING_S = 10
RETRY_S = 3
RECHECK_S = 30
EARS_URL = "http://127.0.0.1:8758"


def local_hub():
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    from hub import localenv

    return localenv.get("DIABLO_HUB_URL")


@functools.cache
def no_hub():
    sys.stderr.write("busy: no hub address; set DIABLO_HUB_URL in ~/.config/diablo/local.env or hub_url in config.toml\n")


def config():
    cfg = {"hub_url": local_hub(), "hub_token": ""}
    try:
        with open(CONFIG, "rb") as handle:
            data = tomllib.load(handle)
        cfg.update({key: data[key] for key in cfg if key in data})
    except (OSError, tomllib.TOMLDecodeError):
        pass
    if not cfg["hub_url"]:
        no_hub()
    return cfg


LOCK = threading.Lock()


def say(body):
    with LOCK:
        sys.stdout.write(json.dumps(body) + "\n")
        sys.stdout.flush()


def shown(event):
    return {"turns": [{"words": turn.get("words") or "thinking", "origin": turn.get("origin", ""), "since": turn.get("since", 0)}
                      for turn in event.get("turns") or [] if isinstance(turn, dict)]}


# The live line beside the orb: what the turn he works on does now, in Marcus's words, and since
# when on this clock. A hub step goes out only when its words change, so the time a turn's words
# last changed here is when its step began.
LIVE = {
    "thinking": "Thinking", "checking mail": "Reading your mail", "reading files": "Reading files",
    "searching the web": "Searching the web", "reading the web": "Reading a page",
    "looking through files": "Browsing files", "searching files": "Searching files",
    "writing files": "Writing files", "editing files": "Editing files", "asking a helper": "Asking a helper",
    "finding a tool": "Finding a tool", "the lights": "Adjusting the lights", "messaging you": "Messaging you",
    "remembering": "Remembering", "setting a reminder": "Setting a reminder", "checking reminders": "Checking your reminders",
    "cancelling a reminder": "Cancelling a reminder", "watching T3": "Watching T3", "updating a task": "Updating a task",
    "making a card": "Making a card", "asking you": "Asking you", "speaking": "Speaking",
    "searching the vault": "Searching the vault", "reading the vault": "Reading the vault",
    "writing the vault": "Writing to the vault", "running a command": "Running a command", "checking T3": "Checking T3",
}
LIVE_HOST = (("launching on ", "Starting on {host}"), ("T3 on ", "Running T3 on {host}"), ("on ", "Working on {host}"))
LIVE_THING = "Checking {thing}"
LIVE_CHARS = 48
TURNS = {}
TURNS_LOCK = threading.Lock()
# The hub's `at` on the newest busy snapshot applied, so a recheck fetched before an event that
# came in meanwhile never puts back a turn that already ended.
TURNS_AT = [0.0]


def live_text(words):
    """A turn's words (hub/busy.py words) as the live line says them."""
    words = " ".join(str(words or "").split()) or "thinking"
    if words in LIVE:
        text = LIVE[words]
    else:
        prefix = next(((head, form) for head, form in LIVE_HOST if words.startswith(head)), None)
        if prefix:
            text = prefix[1].replace("{host}", words[len(prefix[0]):])
        elif words.split()[0].endswith("ing"):
            text = words
        else:
            text = LIVE_THING.replace("{thing}", words)
    text = text[:1].upper() + text[1:]
    return text if len(text) <= LIVE_CHARS else text[:LIVE_CHARS - 3].rstrip() + "..."


def from_owner(origin):
    """A turn Marcus started, typed or spoken, not a watcher, a schedule or a background run."""
    origin = str(origin or "").lower()
    return origin.startswith(("telegram", "spoken aloud")) or re.search(r"\bapp\b", origin) is not None


def turns_line(event, now=None):
    """A `busy` event as the orb reads it: the turns, the live line, and when Marcus last spoke to
    him while a turn of the same conversation was already running (`heard`, for the receipt).
    A turn that came in behind another is queued until its own words change, and the live line
    follows the newest turn that is not queued. None for a snapshot older than one applied."""
    now = time.time() if now is None else now
    with TURNS_LOCK:
        at = number(event.get("at"), 0.0)
        if at and at < TURNS_AT[0]:
            return None
        TURNS_AT[0] = max(TURNS_AT[0], at)
        return {**shown(event), **_follow(event, now)}


def _follow(event, now):
    turns = sorted((t for t in event.get("turns") or [] if isinstance(t, dict)), key=lambda t: number(t.get("since"), 0))
    keys = [str(t.get("id") or f"{t.get('origin', '')}:{t.get('since', 0)}") for t in turns]
    known = {key: TURNS[key] for key in keys if key in TURNS}
    fresh = {}
    for key, turn in zip(keys, turns):
        words = " ".join(str(turn.get("words") or "thinking").split())
        conv = turn.get("conv")
        # An older turn of the same conversation still runs: this one waits behind it.
        ahead = [k for k, row in fresh.items() if row["conv"] == conv]
        old = known.get(key)
        if old is None:
            heard = any(k in known for k in ahead) and from_owner(turn.get("origin"))
            started = number(turn.get("since"), now) + SKEW[0] if words == "thinking" else now
            fresh[key] = {"conv": conv, "words": words, "since": min(started, now), "queued": bool(ahead),
                          "heard": now if heard else 0.0}
        elif old["words"] != words:
            fresh[key] = {**old, "words": words, "since": now, "queued": False}
        elif old["queued"] and not ahead:
            fresh[key] = {**old, "since": now, "queued": False}
        else:
            fresh[key] = old
    TURNS.clear()
    TURNS.update(fresh)
    rows = [fresh[key] for key in keys]
    working = [row for row in rows if not row["queued"]] or rows
    live = {"text": live_text(working[-1]["words"]), "since": working[-1]["since"]} if rows else None
    return {"live": live, "heard": max((row["heard"] for row in rows), default=0.0)}


ACTIVE = ("queued", "working", "waiting")
FINISHED = ("done", "failed")
DONE_KEPT_S = 120
FAILED_KEPT_S = 600
TASKS = {}
TASKS_LOCK = threading.Lock()
# Bumped by every task event, so a listing asked for before one never undoes it.
TASK_EVENTS = [0]
LAST_TASKS = [None]
# How far this machine's clock runs ahead of the hub's, from the `now` of each listing, so the
# stamps and the keep times are on this clock.
SKEW = [0.0]


def kept_for(state):
    return FAILED_KEPT_S if state == "failed" else DONE_KEPT_S


def entry(task, now=None):
    """What the presence keeps of one task, with the hub's stamps moved onto this clock: every
    active one, and a finished one while it is newer than its keep time. None for an older or
    malformed one."""
    if not isinstance(task, dict) or not task.get("id") or task.get("state") not in ACTIVE + FINISHED:
        return None
    started = number(task.get("started_at"), 0.0)
    finished = number(task.get("finished_at"), 0.0)
    row = {"state": task["state"], "finished_at": finished + SKEW[0] if finished else None}
    if stale(row, now):
        return None
    links = task.get("links") if isinstance(task.get("links"), dict) else {}
    link = str(links.get("thread") or links.get("pr") or "")
    ask = task.get("ask") if task["state"] == "waiting" and isinstance(task.get("ask"), dict) else {}
    return {"id": str(task["id"]), "state": task["state"],
            "title": " ".join(str(task.get("title") or "").split())[:60],
            "step": " ".join(str(task.get("step") or "").split())[:120],
            "machine": " ".join(str(task.get("machine") or "").split())[:40],
            "link": link if link.startswith(("https://", "http://", "t3code://")) else "",
            "started_at": started + SKEW[0] if started else 0.0,
            "finished_at": row["finished_at"],
            "ask": " ".join(str(ask.get("question") or "").split())[:NEED_CHARS]}


def stale(row, now=None):
    """A finished row past its keep time, or one with no finish time."""
    now = time.time() if now is None else now
    if row["state"] not in FINISHED:
        return False
    return not row.get("finished_at") or now - row["finished_at"] > kept_for(row["state"])


def expire(now=None):
    """Drops the finished tasks past their keep time. True when any went."""
    now = time.time() if now is None else now
    gone = [key for key, row in TASKS.items() if stale(row, now)]
    for key in gone:
        TASKS.pop(key, None)
    return bool(gone)


def tasks_line():
    with TASKS_LOCK:
        rows = sorted(TASKS.values(), key=lambda t: (t["started_at"], t["id"]))
    return {"tasks": rows}


def say_tasks():
    """Prints the tasks line, only when it differs from the last one printed."""
    with TASKS_LOCK:
        expire()
    line = tasks_line()
    with TASKS_LOCK:
        if line == LAST_TASKS[0]:
            return
        LAST_TASKS[0] = line
    say(line)


def track(task):
    """One task event into the set of active ones. True when the set changed."""
    if not isinstance(task, dict) or not task.get("id"):
        return False
    TASK_EVENTS[0] += 1
    kept = entry(task)
    if kept is None:
        return TASKS.pop(str(task["id"]), None) is not None
    changed = TASKS.get(kept["id"]) != kept
    TASKS[kept["id"]] = kept
    return changed


def replace_tasks(listing, events_before=None):
    """The whole set from a listing, unless a task event came in while it was being fetched."""
    with TASKS_LOCK:
        if events_before is not None and events_before != TASK_EVENTS[0]:
            return False
        TASKS.clear()
        for kept in filter(None, map(entry, listing)):
            TASKS[kept["id"]] = kept
        return True


# Needs you: every pending question (ask_user, GET /v1/questions and the `question` event) and
# every task card waiting on Marcus, oldest first, for the count on the orb and the list its hover shows.
QUESTIONS = {}
QUESTION_EVENTS = [0]
LAST_NEEDS = [None]
NEED_CHARS = 160
HUB_NEEDS = [None]
NEEDS_EVENTS = [0]


APPROVAL_CHARS = 900


def picks(question):
    """What a card for a question shows: {"choices": its options, "lines": what an approval is for}. One that takes
    several picks, or an approval too long to read there in full, has no choices: that is answered in the app."""
    choices = [str(o.get("label") if isinstance(o, dict) else o)[:60] for o in question.get("options") or []]
    approval = question.get("approval") if isinstance(question.get("approval"), dict) else {}
    body = " ".join(str(approval.get("body") or "").split())
    lines = [f"{field.get('label')}: {field.get('value')}" for field in approval.get("fields") or [] if isinstance(field, dict)]
    lines += [body[:APPROVAL_CHARS]] if body else []
    whole = not approval.get("cut") and len(body) <= APPROVAL_CHARS
    return {"choices": choices if whole and not question.get("multi") else [], "lines": lines}


def question_entry(question):
    if not isinstance(question, dict) or not question.get("id") or question.get("state", "pending") != "pending":
        return None
    expires = number(question.get("expires"), 0.0)
    return {"id": str(question["id"]), "kind": "question",
            "title": " ".join(str(question.get("header") or "").split())[:40],
            "text": " ".join(str(question.get("question") or "").split())[:NEED_CHARS],
            "since": number(question.get("created"), 0.0) + SKEW[0],
            **picks(question),
            "expires": expires + SKEW[0] if expires else None}


def track_question(question):
    """One question event. True when the pending set changed."""
    if not isinstance(question, dict) or not question.get("id"):
        return False
    QUESTION_EVENTS[0] += 1
    kept = question_entry(question)
    if kept is None:
        return QUESTIONS.pop(str(question["id"]), None) is not None
    changed = QUESTIONS.get(kept["id"]) != kept
    QUESTIONS[kept["id"]] = kept
    return changed


def replace_questions(listing, events_before=None):
    with TASKS_LOCK:
        if events_before is not None and events_before != QUESTION_EVENTS[0]:
            return False
        QUESTIONS.clear()
        for kept in filter(None, map(question_entry, listing)):
            QUESTIONS[kept["id"]] = kept
        return True


def keep_needs(listing, events_before=None):
    """The hub's own list, from an event or, with events_before, from a read no event has overtaken. None is
    a hub that keeps none."""
    with TASKS_LOCK:
        if events_before is None:
            NEEDS_EVENTS[0] += 1
        elif events_before != NEEDS_EVENTS[0]:
            return
        HUB_NEEDS[0] = None if not isinstance(listing, list) else [
            {"id": str(need["id"]), "kind": "question" if need.get("kind") == "question" else "task",
             "title": " ".join(str(need.get("title") or "").split())[:60],
             "text": " ".join(str(need.get("text") or "").split())[:NEED_CHARS],
             "since": number(need.get("since"), 0.0)}
            for need in listing if isinstance(need, dict) and need.get("id")]


def ask_needs(base, headers):
    with TASKS_LOCK:
        before = NEEDS_EVENTS[0]
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{base}/v1/needs", headers=headers), timeout=10) as reply:
            keep_needs(json.loads(reply.read()).get("needs"), before)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        keep_needs(None, before)


def choices_of(need):
    """What the card of a pending question shows beside its text (picks()), without the empty ones."""
    found = QUESTIONS.get(need) or {}
    return {key: found[key] for key in ("choices", "lines") if found.get(key)}


def needs_line(now=None):
    now = time.time() if now is None else now
    with TASKS_LOCK:
        if HUB_NEEDS[0] is not None:
            return {"needs": [{**need, "since": need["since"] + SKEW[0], **choices_of(need["id"])} for need in HUB_NEEDS[0]]}
        asks = [{**{key: q[key] for key in ("id", "kind", "title", "text", "since")}, **choices_of(q["id"])}
                for q in QUESTIONS.values() if not q["expires"] or q["expires"] > now]
        asks += [{"id": t["id"], "kind": "task", "title": t["title"], "text": t.get("ask") or t["step"], "since": t["started_at"]}
                 for t in TASKS.values() if t["state"] == "waiting"]
    return {"needs": sorted(asks, key=lambda a: (a["since"], a["id"]))}


def say_needs():
    """Prints the needs line, only when it differs from the last one printed."""
    line = needs_line()
    with TASKS_LOCK:
        if line == LAST_NEEDS[0]:
            return
        LAST_NEEDS[0] = line
    say(line)


def write_json(path, body):
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(body))
    tmp.replace(path)


def read_json(path, fallback):
    try:
        body = json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback
    return body if isinstance(body, dict) else fallback


# How busy the hub is and when it last answered, kept in hub-load.json for the central card's
# Hub status and for the ears' line when the hub can't be reached (voice/hubaway.py). Seconds.
HUB_LOAD = "hub-load.json"
LOAD_EVERY_S = 50
KEPT_OUTAGES = 10
SNAPSHOT_FRESH_S = 10 * 60
RESTART_S = 2 * 60
LOOK_GAP_S = 5 * 60
WATCH_LOCK = threading.Lock()
WATCH = [None]
WATCH_SHOWN = [""]
AWAY_LINES = {
    "restarting": "Couldn't reach Diablo for {d}. He is restarting and should be back in a moment.",
    "overloaded": "Couldn't reach Diablo for {d}. Last check showed him very busy, so he is likely overloaded and should be back soon.",
    "busy": "Couldn't reach Diablo for {d}. Last check showed him busy, so he is likely slow to answer.",
    "calm": "Couldn't reach Diablo for {d}. Last check looked calm, so the hub may be down or restarting, or the network is out.",
    "unknown": "Couldn't reach Diablo for {d}. No earlier check to go by, so the hub may be down or the network is out.",
}
LEVEL_WORDS = {"calm": "calm", "busy": "busy", "overloaded": "overloaded"}


def span(seconds):
    seconds = max(0, round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 60 else f"{round(minutes / 60)} h"


def away_cause(watch, now):
    if watch.get("down_since") is None:
        return None
    note = watch.get("restarting") or {}
    at = note.get("at")
    if isinstance(at, (int, float)) and watch["down_since"] - at <= RESTART_S and now - at <= RESTART_S:
        return "restarting"
    snapshot, checked = watch.get("snapshot"), watch.get("checked_at")
    if not isinstance(snapshot, dict) or not isinstance(checked, (int, float)) or watch["down_since"] - checked > SNAPSHOT_FRESH_S:
        return "unknown"
    return snapshot.get("level") if snapshot.get("level") in ("overloaded", "busy") else "calm"


def status_line(watch, now):
    cause = away_cause(watch, now)
    if cause:
        return AWAY_LINES[cause].format(d=span(now - watch["down_since"]))
    level = (watch.get("snapshot") or {}).get("level")
    return f"Reachable and {LEVEL_WORDS[level]}." if level in LEVEL_WORDS else None


def watch_now():
    with WATCH_LOCK:
        if WATCH[0] is None:
            found = read_json(STATE / HUB_LOAD, {})
            WATCH[0] = {"snapshot": found.get("snapshot"), "checked_at": found.get("checked_at"), "ok_at": found.get("ok_at"),
                        "down_since": found.get("down_since"), "restarting": found.get("restarting"), "last_look": found.get("last_look"),
                        "outages": [o for o in found.get("outages") or [] if isinstance(o, dict)][-KEPT_OUTAGES:]}
        return WATCH[0]


def change_watch(change, now=None):
    """Apply `change` to the watch; when what shows changed, keep it on disk and print it."""
    now = time.time() if now is None else now
    watch = watch_now()
    with WATCH_LOCK:
        change(watch, now)
        shown = {**watch, "line": status_line(watch, now), "cause": away_cause(watch, now), "at": now}
        after = json.dumps({**watch, "line": shown["line"]}, sort_keys=True)
        fresh = after != WATCH_SHOWN[0]
        WATCH_SHOWN[0] = after
    if fresh:
        try:
            write_json(STATE / HUB_LOAD, shown)
        except OSError as error:
            sys.stderr.write(f"hub load: {error}\n")
        say({"hubload": shown})
    return watch


def unwatched(watch, now):
    look = watch.get("last_look")
    return isinstance(look, (int, float)) and now - look > LOOK_GAP_S


def close_outage(watch, now):
    """The open outage ends now, or at the last look when nobody looked for a while."""
    end = watch["last_look"] if unwatched(watch, now) else now
    for outage in watch["outages"]:
        if outage.get("to") is None:
            outage["to"] = max(outage.get("from") or end, end)


def reached(watch, now):
    watch["ok_at"] = now
    if watch.get("down_since") is not None:
        close_outage(watch, now)
        watch["down_since"] = None
        watch["last_look"] = None


def missed(watch, now):
    if watch.get("down_since") is not None and unwatched(watch, now):
        close_outage(watch, now)
        watch["down_since"] = None
    if watch.get("down_since") is None:
        watch["down_since"] = now
        watch["outages"] = (watch["outages"] + [{"from": now, "to": None}])[-KEPT_OUTAGES:]
    watch["last_look"] = now


def took_load(snapshot):
    def change(watch, now):
        reached(watch, now)
        watch["snapshot"] = snapshot
        watch["checked_at"] = now
    return change


def restarting(reason):
    def change(watch, now):
        watch["restarting"] = {"at": now, "reason": str(reason or "")[:200]}
    return change


def ask_load(base, headers, fresh=False):
    """GET /v1/load at most every LOAD_EVERY_S, at once after the hub was away."""
    checked = watch_now().get("checked_at")
    if not fresh and isinstance(checked, (int, float)) and time.time() - checked < LOAD_EVERY_S:
        return
    with urllib.request.urlopen(urllib.request.Request(f"{base}/v1/load", headers=headers), timeout=10) as reply:
        snapshot = json.loads(reply.read())
    if isinstance(snapshot, dict) and snapshot.get("level") in LEVEL_WORDS:
        change_watch(took_load(snapshot))


def save_page(card_id, html):
    """The page as a file the web view loads; only the newest KEEP_PAGES stay. The name is the
    card id kept to letters and digits, so nothing from the stream picks the path."""
    pages = STATE / "pages"
    pages.mkdir(parents=True, exist_ok=True)
    name = "".join(ch for ch in str(card_id) if ch.isalnum())[:32] or "page"
    path = pages / f"{name}.html"
    path.write_text(html)
    old = sorted(pages.glob("*.html"), key=lambda p: p.stat().st_mtime)[:-KEEP_PAGES]
    for stale in old:
        stale.unlink(missing_ok=True)
    return str(path)


def number(value, fallback):
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def locked():
    """The same lock voice/presence.py takes, so the ears and this never write over each other."""
    import fcntl

    STATE.mkdir(parents=True, exist_ok=True)
    handle = open(STATE / "presence.lock", "a")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


PAGES = ("settings", "voice", "history", "tasks", "hub")
MARKS_CPS = 15.0


def marks_cps():
    """How many characters a second he speaks, for how long a beat stays: marks_cps in config.toml."""
    try:
        with open(CONFIG, "rb") as handle:
            value = number(tomllib.load(handle).get("marks_cps"), MARKS_CPS)
    except (OSError, tomllib.TOMLDecodeError):
        return MARKS_CPS
    return value if 3 <= value <= 60 else MARKS_CPS


def mark(beat, now=None):
    """One beat into marks.json: a beat of the show already there joins it, a new show replaces
    it, and clear takes everything down. Returns what happened."""
    now = time.time() if now is None else now
    if not isinstance(beat, dict):
        return None
    if beat.get("clear"):
        write_json(STATE / "marks.json", {"show": "", "beats": [], "count": 0, "at": now, "cleared": True})
        return "cleared"
    show = str(beat.get("show") or "")
    if not show or not isinstance(beat.get("n"), int):
        return None
    body = read_json(STATE / "marks.json", {})
    kept = {k: beat[k] for k in ("n", "say", "marks", "wait", "caption", "lazy", "keep") if k in beat}
    kept["at"] = now
    if body.get("show") != show:
        body = {"show": show, "beats": [], "at": now}
    beats = [b for b in body.get("beats") or [] if isinstance(b, dict) and b.get("n") != kept["n"]]
    beats.append(kept)
    out = {"show": show, "at": body.get("at", now), "count": int(beat.get("count") or len(beats)),
           "cps": marks_cps(), "beats": sorted(beats, key=lambda b: b["n"])}
    item = beat.get("item") if isinstance(beat.get("item"), dict) else body.get("item")
    if isinstance(item, dict):
        out["item"] = item
    linger = number(beat.get("linger"), 0) or number(body.get("linger"), 0)
    if linger > 0:
        out["linger"] = linger
    write_json(STATE / "marks.json", out)
    return "marked"


def show(event, now=None):
    """A `screen` event onto the desktop: small into presence.json, large into panel.json, an
    `open` one into panel.json as the Settings page it names, the History tab or Tasks."""
    now = time.time() if now is None else now
    if event.get("marks") is not None:
        return mark(event.get("marks"), now)
    if event.get("drop") is not None:
        return drop(str(event.get("drop") or ""))
    if event.get("open") is not None:
        page = event.get("open")
        if page not in PAGES:
            return None
        panel = read_json(STATE / "panel.json", {})
        if page in ("history", "tasks"):
            write_json(STATE / "panel.json", {**panel, "open": True, "view": page, "page": "", "at": now})
        else:
            write_json(STATE / "panel.json", {**panel, "open": True, "view": "settings", "page": page, "page_at": now, "at": now})
        return page
    card = dict(event.get("card") or {})
    if not card.get("id"):
        return None
    html = card.pop("html", "") or ""
    if html:
        card["page"] = save_page(str(card["id"]), html)
    card["at"] = now
    if event.get("size") == "large" or card.get("sections"):
        panel = read_json(STATE / "panel.json", {})
        write_json(STATE / "panel.json", {**panel, "open": True, "view": "now", "card": card, "page": "", "at": now})
        return "large"
    with locked():
        body = read_json(STATE / "presence.json", {"cards": []})
        cards = [c for c in body.get("cards") or []
                 if isinstance(c, dict) and c.get("id") != card["id"] and now < number(c.get("at"), now) + number(c.get("ttl"), 10)]
        write_json(STATE / "presence.json", {**body, "cards": kept_cards(cards + [card])})
    return "small"


def kept_cards(cards):
    """The newest KEEP_CARDS cards, and every pinned one (a due reminder) besides them, in order: a
    reminder stays until it is answered or taken down, however many replies come after it."""
    pinned = [c for c in cards if c.get("kind") in PINNED]
    rest = [c for c in cards if c.get("kind") not in PINNED][-KEEP_CARDS:]
    keep = {id(c) for c in pinned + rest}
    return [c for c in cards if id(c) in keep]


def dropped_ids(body, card_id, now):
    """The cards the hub took down lately, as {id: when}, with card_id added: shell.qml stops
    their commands and takes them away, also the ones only a running command still holds up."""
    before = body.get("dropped")
    before = before if isinstance(before, dict) else {}
    kept = {str(k): number(v, 0) for k, v in before.items() if now - number(v, 0) < DROPPED_KEEP_S}
    kept[card_id] = now
    return dict(sorted(kept.items(), key=lambda kv: kv[1])[-DROPPED_MOST:])


def drop(card_id):
    """One card down: out of presence.json, and the central card closed when it holds it."""
    if not card_id:
        return None
    gone = None
    now = time.time()
    with locked():
        body = read_json(STATE / "presence.json", {"cards": []})
        cards = [c for c in body.get("cards") or [] if isinstance(c, dict)]
        kept = [c for c in cards if str(c.get("id")) != card_id]
        write_json(STATE / "presence.json", {**body, "cards": kept, "dropped": dropped_ids(body, card_id, now)})
        if len(kept) != len(cards):
            gone = "small"
    panel = read_json(STATE / "panel.json", {})
    if str((panel.get("card") or {}).get("id") or "") == card_id:
        write_json(STATE / "panel.json", {**panel, "open": False if panel.get("view") == "now" else panel.get("open", False),
                                          "card": None, "page": "", "at": time.time()})
        gone = "large"
    return gone


def keep_onscreen(body, now=None):
    """What the hub says he has up, whether to label it, and where his orb and his text go, into onscreen.json."""
    if not isinstance(body, dict):
        return False
    items = [item for item in body.get("items") or [] if isinstance(item, dict) and item.get("id")]
    kept = {"indicator": bool(body.get("indicator")), "items": items, "at": time.time() if now is None else now}
    dock = body.get("dock")
    if isinstance(dock, dict) and dock.get("mode") in ("follow", "dock"):
        kept["dock"] = {key: dock.get(key) for key in ("mode", "x", "y", "at")}
    text = body.get("text")
    if isinstance(text, dict) and text.get("mode") in ("beside", "panel"):
        kept["text"] = {key: text.get(key) for key in ("mode", "corner", "at")}
    write_json(STATE / "onscreen.json", kept)
    return True


def duck(event, opener=urllib.request.urlopen):
    """A `duck` event to the ears' control panel. True when the ears took it."""
    body = json.dumps({"keep_up": bool(event.get("keep_up", True))}).encode()
    request = urllib.request.Request(f"{EARS_URL}/v1/ears/duck", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "X-Diablo-Ears": "1"})
    with opener(request, timeout=5) as reply:
        return reply.status == 200


WORDS_ID = [""]
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")) / "diablo" / "visuals"
IMAGE_BYTES = 20 * 1024 * 1024
KEEP_IMAGES = 60
SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
            "image/svg+xml": ".svg", "image/bmp": ".bmp"}


def words_line(event, pictures=None):
    """His words while he says them (hub/livewords.py) as a line for shell.qml: {"words": ...}, with None
    when those it shows are gone. None when the event is about others than the ones on screen. pictures are
    the ones he sent with the line, ready to draw ({"kind": "image", "src", "caption"}, mine_pictures)."""
    client_id = str(event.get("id") or "")
    if event.get("state") == "gone" or not event.get("text"):
        return {"words": None} if client_id == WORDS_ID[0] else None
    WORDS_ID[0] = client_id
    return {"words": {"id": client_id, "text": str(event["text"]), "persona": str(event.get("persona") or ""),
                      "section": str(event.get("section") or ""), "state": str(event.get("state") or "live"),
                      "since": number(event.get("since"), time.time()), "ttl_s": number(event.get("ttl_s"), 6),
                      **({"visuals": pictures} if pictures else {})}}


def fetch_picture(base, headers, visual, opener=urllib.request.urlopen):
    """A picture from the hub's file store, kept in the cache voice/visuals.py shares. Its path, or None."""
    file_id = "".join(ch for ch in str(visual.get("file") or "") if ch.isalnum() or ch in "-_")[:64]
    if not file_id:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    found = next(iter(sorted(CACHE.glob(f"{file_id}.*"))), None)
    if found is not None:
        found.touch()
        return found
    with opener(urllib.request.Request(f"{base}/v1/files/{file_id}", headers=headers), timeout=20) as reply:
        data = reply.read(IMAGE_BYTES + 1)
        kind = str(reply.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    suffix = SUFFIXES.get(kind) or Path(str(visual.get("name") or "")).suffix.lower()
    if len(data) > IMAGE_BYTES or suffix not in SUFFIXES.values():
        return None
    target = CACHE / f"{file_id}{suffix}"
    tmp = CACHE / f".{file_id}.{os.getpid()}.part"
    tmp.write_bytes(data)
    tmp.replace(target)
    for stale in sorted(CACHE.glob("*.*"), key=lambda p: p.stat().st_mtime)[:-KEEP_IMAGES]:
        stale.unlink(missing_ok=True)
    return target


def mine_pictures(event, base, headers, opener=urllib.request.urlopen):
    """The pictures he sent with his line (the `visuals` of a final live_words event), fetched and ready to draw."""
    out = []
    for visual in event.get("visuals") or []:
        if not isinstance(visual, dict) or visual.get("kind") != "image":
            continue
        try:
            target = fetch_picture(base, headers, visual, opener)
        except Exception as error:
            sys.stderr.write(f"picture: {error}\n")
            continue
        if target is not None:
            out.append({"kind": "image", "src": target.as_uri(), "caption": str(visual.get("caption") or "")})
    return out


def say_words(event, base, headers):
    """His words to shell.qml at once, and again with his pictures once they are fetched, while they are still up."""
    words = words_line(event)
    if words is not None:
        say(words)
    if words is None or not words["words"] or not event.get("visuals"):
        return

    def fetch():
        pictures = mine_pictures(event, base, headers)
        if pictures and WORDS_ID[0] == words["words"]["id"]:
            say(words_line(event, pictures))
    threading.Thread(target=fetch, daemon=True).start()


def check_load(base, headers, fresh=False):
    try:
        ask_load(base, headers, fresh)
    except Exception as error:
        sys.stderr.write(f"load feed: {error}\n")


def ask(base, headers):
    with urllib.request.urlopen(urllib.request.Request(f"{base}/v1/busy", headers=headers), timeout=10) as reply:
        snapshot = json.loads(reply.read())
    if number(snapshot.get("at"), 0):
        SKEW[0] = time.time() - number(snapshot["at"], 0)
    line = turns_line(snapshot)
    if line is not None:
        say(line)
    with TASKS_LOCK:
        before, asked = TASK_EVENTS[0], QUESTION_EVENTS[0]
    try:
        listing = []
        for query in (f"state={','.join(ACTIVE)}",
                      f"state={','.join(FINISHED)}&since={time.time() - SKEW[0] - FAILED_KEPT_S:.0f}"):
            with urllib.request.urlopen(urllib.request.Request(f"{base}/v1/tasks?{query}", headers=headers), timeout=10) as reply:
                body = json.loads(reply.read())
            if number(body.get("now"), 0):
                SKEW[0] = time.time() - number(body["now"], 0)
            listing += body.get("tasks") or []
        replace_tasks(listing, before)
        say_tasks()
    except Exception as error:  # the turns still count when the task list can not be read
        sys.stderr.write(f"tasks feed: {error}\n")
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{base}/v1/screen/items?full=true", headers=headers), timeout=10) as reply:
            keep_onscreen(json.loads(reply.read()))
    except Exception as error:
        sys.stderr.write(f"onscreen feed: {error}\n")
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{base}/v1/questions?state=pending", headers=headers), timeout=10) as reply:
            replace_questions(json.loads(reply.read()).get("questions") or [], asked)
    except Exception as error:
        sys.stderr.write(f"questions feed: {error}\n")
    try:
        ask_needs(base, headers)
    except Exception as error:
        sys.stderr.write(f"needs feed: {error}\n")
    say_needs()


def recheck(base, headers, done):
    while not done.wait(RECHECK_S):
        try:
            ask(base, headers)
        except Exception as error:
            sys.stderr.write(f"busy feed: {error}\n")
        check_load(base, headers)


def follow(cfg):
    base = cfg["hub_url"].rstrip("/")
    headers = {"X-Diablo-Token": cfg["hub_token"]}
    request = urllib.request.Request(f"{base}/v1/events?ping={PING_S}&orb={urllib.parse.quote(socket.gethostname())}", headers={**headers, "Accept": "text/event-stream"})
    done = threading.Event()
    try:
        with urllib.request.urlopen(request, timeout=PING_S * 3) as stream:
            back = watch_now().get("down_since") is not None
            change_watch(reached)
            ask(base, headers)
            check_load(base, headers, fresh=back)
            say({"artifact": ""})
            threading.Thread(target=recheck, args=(base, headers, done), daemon=True).start()
            for raw in stream:
                line = raw.decode("utf-8", "replace").strip()
                if line.startswith(":"):
                    say({"alive": True})
                elif line.startswith("data:"):
                    try:
                        event = json.loads(line[5:])
                    except ValueError:
                        continue
                    if isinstance(event, dict) and event.get("kind") == "busy":
                        line = turns_line(event)
                        if line is not None:
                            say(line)
                    elif isinstance(event, dict) and event.get("kind") == "task":
                        with TASKS_LOCK:
                            changed = track(event.get("task"))
                        if changed:
                            say_tasks()
                            say_needs()
                    elif isinstance(event, dict) and event.get("kind") == "question":
                        with TASKS_LOCK:
                            changed = track_question(event.get("question"))
                        if changed:
                            say_needs()
                    elif isinstance(event, dict) and event.get("kind") == "needs":
                        keep_needs(event.get("needs"))
                        say_needs()
                    elif isinstance(event, dict) and event.get("kind") == "live_words":
                        say_words(event, base, headers)
                    elif isinstance(event, dict) and event.get("kind") == "artifact":
                        say({"artifact": str(event.get("id") or "")})
                    elif isinstance(event, dict) and event.get("kind") == "screen":
                        try:
                            show(event)
                        except Exception as error:  # a bad card never cuts the busy feed
                            sys.stderr.write(f"screen: {error}\n")
                    elif isinstance(event, dict) and event.get("kind") == "onscreen":
                        try:
                            keep_onscreen(event)
                        except Exception as error:
                            sys.stderr.write(f"onscreen: {error}\n")
                    elif isinstance(event, dict) and event.get("kind") == "restarting":
                        change_watch(restarting(event.get("reason")))
                    elif isinstance(event, dict) and event.get("kind") == "duck":
                        try:
                            duck(event)
                        except Exception as error:
                            sys.stderr.write(f"duck: {error}\n")
    finally:
        done.set()


def main():
    if (STATE / HUB_LOAD).exists():
        watch = watch_now()
        now = time.time()
        say({"hubload": {**watch, "line": status_line(watch, now), "cause": away_cause(watch, now), "at": now}})
    while True:
        cfg = config()
        say({"hub": {"url": cfg["hub_url"], "token": cfg["hub_token"]}})
        try:
            follow(cfg)
        except urllib.error.HTTPError as error:
            sys.stderr.write(f"busy feed: {error}\n")
        except Exception as error:
            sys.stderr.write(f"busy feed: {error}\n")
            change_watch(missed)
        with TASKS_LOCK:
            TASKS.clear()
            QUESTIONS.clear()
            HUB_NEEDS[0] = None
            LAST_TASKS[0] = {"tasks": []}
            LAST_NEEDS[0] = {"needs": []}
        with TURNS_LOCK:
            TURNS.clear()
            TURNS_AT[0] = 0.0
        say({"turns": [], "tasks": [], "needs": [], "live": None, "heard": 0.0, "words": None, "lost": True})
        time.sleep(RETRY_S)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, BrokenPipeError):
        pass
