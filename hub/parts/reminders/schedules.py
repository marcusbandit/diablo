"""Scheduled work: the messages he sends ahead and the tasks Diablo runs on a cadence, with what became of each run.

The reminder service (reminders/) owns every schedule: its text, its times and its options, in its own
store. It claims each occurrence once and posts it here. This module keeps two tables in the hub's
database, which is what the standby hub copies:

    schedules       a mirror of the service's rows, so the list can be read where the service is not
    schedule_runs   one row for each occurrence, keyed by the id the service gives it

A run has one of these states:

    running         his turn is on
    waiting         the run before it on the same schedule is still going, so this one starts after it
    retry           the model could not be reached; the next try is at next_try (RETRY_AFTER)
    needs_input     it asked him something he has not answered (read from the question, never stored)
    done, failed    it is over
    did_not_run     it never started: it came too late, a later run took its place, or it was paused

Only the main hub runs anything. A run that a stopped hub left behind is taken up once, by the hub that
began it and within RESUME_S of its start; a copy of the database on another box never starts it.

Options, kept on the schedule by the reminder service: name, model, effort, lands ("room", the main
conversation, or "history", only the run), notify (a phone notification when it ends).

Another part may bring runs of a kind of its own (line_up, the moment "run <kind>"): they stand in the same history, are tried
again, taken up after a restart and wait for each other, and the part does the turn itself. Their schedule is a number below
0, and their note holds what happened, as JSON with a title.
"""

import asyncio
import datetime as dt
import json
import logging
import re
import socket
import threading
import time

from ... import agent, brains, closing, components, db, events, gatekeeper, loops, models, owner, parts, questions, sections
from ... import deliver as delivery
from . import reminders
from .words import IDEAS as IDEA_WORDS
from .words import WHY

logger = logging.getLogger(__name__)

RETRY_AFTER = (300, 900, 1800)
RESUME_S = 24 * 3600
LOOK_S = 15
SYNC_S = 120
FRESH_S = 5
KEEP_DAYS = 90
KEEP_RUNS = 2000
ERROR_CHARS = 300
PING_CHARS = 400
TITLE_CHARS = 80
TEXT_CHARS = 8000
LEVELS = ("low", "medium", "high", "xhigh", "max")
LANDS = ("room", "history")
KINDS = ("message", "task")
FEW = 3
IDEAS = (
    {"id": "brief", "part": None, "at": "07:30", "repeat": "weekdays", "day": None},
    {"id": "mail", "part": "mail", "at": "08:00", "repeat": "weekdays", "day": None},
    {"id": "workout", "part": "workout", "at": "18:00", "repeat": "weekly", "day": 2},
    {"id": "groceries", "part": "groceries", "at": "10:00", "repeat": "weekly", "day": 5},
    {"id": "week", "part": None, "at": "17:00", "repeat": "weekly", "day": 6},
)
ORIGIN = brains.SCHEDULED_ORIGIN
LIVE = ("running", "waiting", "retry")
MODEL_RE = re.compile(r"^[\w.:/\[\]-]{1,80}$")
CLIENT_RE = re.compile(r"^task-(\d+)-")
# What a turn that never got through to a model says. Anything else is an answer, and is not tried again.
UNREACHED_RE = re.compile(
    r"overloaded|rate.?limit|usage limit|limit reached|too many requests|timed? ?out|connection|connect to|network"
    r"|unreachable|temporarily unavailable|service unavailable|bad gateway|gateway timeout|internal server error|dns"
    r"|name resolution|\b(?:429|500|502|503|504|529)\b", re.I)
RESUMED = "The hub stopped while you were on this. Look at what is already done before you do any of it again."
OVERTAKEN = WHY["overtaken"]
STILL_GOING = WHY["still_going"]
CUT_OFF = WHY["cut_off"]
UNREACHED = WHY["unreached"]
OUTDATED = "the reminder service on the hub is too old for this; update it first"

active = set()
_tasks = set()
# Held over every change he makes and every read of the service, so none of them works on an older picture than the last.
_lock = threading.RLock()
_read = {"at": 0.0, "ok": False, "error": ""}


class Problem(Exception):
    """A change that was not made: the status and the reason for the route to answer with."""

    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


# The two tables

COLUMNS = ("client_id", "schedule", "kind", "title", "text", "note", "options", "recurrence", "due", "manual", "missed",
           "late", "state", "error", "started", "finished", "attempt", "next_try", "resumed", "hub", "said", "reply_id",
           "reply", "steps", "asked", "model", "own")
JSON_COLUMNS = ("options", "steps", "asked")


def _write(sql, params=()):
    with db._lock:
        cur = db._conn.execute(sql, params)
        db._conn.commit()
    return cur.rowcount


def _rows(sql, params=()):
    with db._lock:
        return [dict(row) for row in db._conn.execute(sql, params).fetchall()]


def _run_row(row):
    for name in JSON_COLUMNS:
        try:
            row[name] = json.loads(row[name]) if row[name] else ({} if name == "options" else [])
        except ValueError:
            row[name] = {} if name == "options" else []
    return row


def get_run(client_id):
    found = _rows("SELECT * FROM schedule_runs WHERE client_id = ?", (str(client_id),))
    return _run_row(found[0]) if found else None


def _runs(where, params=(), tail=""):
    return [_run_row(row) for row in _rows(f"SELECT * FROM schedule_runs WHERE {where} {tail}", params)]


def _packed(fields):
    return {name: json.dumps(value) if name in JSON_COLUMNS else value for name, value in fields.items()}


def _add_run(fields, own=True):
    """Stores a new run. False when that occurrence is known already."""
    fields = _packed({**fields, "own": int(own)})
    names = [name for name in COLUMNS if name in fields]
    return _write(f"INSERT OR IGNORE INTO schedule_runs ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",
                  [fields[name] for name in names]) == 1


def _set_run(client_id, **fields):
    fields = _packed(fields)
    _write(f"UPDATE schedule_runs SET {', '.join(f'{name} = ?' for name in fields)} WHERE client_id = ?",
           [*fields.values(), client_id])
    changed()


def drop(client_id):
    """Leaves a run out of the history, as if it never was."""
    _write("DELETE FROM schedule_runs WHERE client_id = ?", (client_id,))
    changed()


def _move(client_id, states, **fields):
    """_set_run for a run that is still in one of these states. False when it has moved on, since his changes and the
    loop come from different threads."""
    fields = _packed(fields)
    done = _write(f"UPDATE schedule_runs SET {', '.join(f'{name} = ?' for name in fields)} WHERE client_id = ?"
                  f" AND state IN ({', '.join('?' for _ in states)})", [*fields.values(), client_id, *states]) == 1
    if done:
        changed()
    return done


def changed():
    events.publish({"kind": "schedules"})


def host():
    return socket.gethostname()


# A run, from the moment the service posts it

def options_of(raw):
    """The options as they count: every key with its default, a value that no longer fits left out."""
    raw = raw if isinstance(raw, dict) else {}
    level = str(raw.get("effort") or "")
    model = str(raw.get("model") or "")
    return {
        "name": " ".join(str(raw.get("name") or "").split())[:TITLE_CHARS],
        "model": models.current(model) if MODEL_RE.match(model) else "",
        "effort": level if level in LEVELS else "",
        "lands": raw["lands"] if raw.get("lands") in LANDS else "room",
        "notify": bool(raw.get("notify")),
    }


def title_of(options, text):
    first = next((line for line in str(text or "").splitlines() if line.strip()), "")
    words = " ".join((options.get("name") or first).split())
    return words if len(words) <= TITLE_CHARS else words[:TITLE_CHARS - 1].rstrip() + "\u2026"


def note_of(text, about, raw):
    """What the brain is told beside the words themselves: for a task the line the service puts over it, for a
    message that he wrote it ahead. The words stay as he wrote them, in the room and in the turn."""
    if about.get("kind") == "message":
        late = ", and it is running late" if about.get("late") else ""
        return owner.fill(f"{{owner}} wrote this message ahead, to be sent to you now{late}. Answer it as you would have then.")
    sent = raw.replace("\u2014", ", ").replace("\u2013", "-")
    return "" if text == raw else text[:-len(sent)].strip() if text.endswith(sent) else text


def _about(client_id, raw):
    """What is known of the schedule behind an occurrence. An older reminder service sends only the id."""
    found = CLIENT_RE.match(client_id)
    about = dict(raw) if isinstance(raw, dict) else {}
    about["id"] = about.get("id") if isinstance(about.get("id"), int) else int(found.group(1)) if found else 0
    about["kind"] = about.get("kind") if about.get("kind") in KINDS else "task"
    return about


def arrive(text, client_id, raw=None):
    """An occurrence came due. Starts its run in the background, once for each client_id. True when it did."""
    about = _about(client_id, raw)
    earlier, answered = db.by_client_id(client_id, sections.MAIN_ID)
    if answered is not None or client_id in active:
        return False
    row = get_run(client_id)
    if row is not None and (row["own"] or row["state"] == "done"):
        # Known, and either over, waiting for its own next try, or cut off, which the loop takes up.
        return False
    if row is not None:
        # Only what the service saw while it could not get through. From here on it is the hub's own.
        _write("DELETE FROM schedule_runs WHERE client_id = ? AND own = 0", (client_id,))
    if earlier is not None:
        logger.warning("scheduled run %s was cut off by a restart; running it again", client_id)
        db.delete_message(earlier["id"])
    options = options_of(about.get("options"))
    shown = str(about.get("text") or "").strip() or text
    before = [run for run in _runs("schedule = ? AND state IN ('running', 'waiting', 'retry')", (about["id"],))
              if about["id"]]
    going = [run for run in before if run["state"] == "running"]
    row = {"client_id": client_id, "schedule": about["id"], "kind": about["kind"], "title": title_of(options, shown),
           "text": shown, "note": note_of(text, about, shown), "options": options,
           "recurrence": str(about.get("recurrence") or ""), "due": float(about.get("due_at") or time.time()),
           "manual": int(bool(about.get("manual"))), "missed": int(about.get("missed") or 0),
           "late": int(bool(about.get("late"))), "state": "waiting" if going else "running", "attempt": 0, "hub": host()}
    if any(run["state"] == "waiting" for run in before):
        _add_run({**row, "state": "did_not_run", "error": STILL_GOING, "finished": time.time()})
        changed()
        return False
    for run in before:
        if run["state"] == "retry":
            _move(run["client_id"], ("retry",), state="did_not_run", error=OVERTAKEN, finished=time.time(), next_try=None)
    if not _add_run(row):
        return False
    changed()
    if not going:
        launch(client_id)
    return True


def brought(kind):
    """The part that brings runs of a kind the reminder service does not have (the moment "run <kind>"): it does the turn
    of one and rings his phone. None for the service's own, and for a part that is off."""
    return None if kind in KINDS else parts.ask(f"run {kind}")


def line_up(row):
    """Starts a run another part brings, or lets it wait while another of its kind goes: none is ever dropped for a later
    one. False when it is known already."""
    going = _runs("kind = ? AND state = 'running'", (row["kind"],))
    if not _add_run({**row, "state": "waiting" if going else "running", "attempt": 0, "hub": host()}):
        return False
    changed()
    if not going:
        launch(row["client_id"])
    return True


def follow(row):
    """The run that waited for this one starts now."""
    if row["kind"] in KINDS:
        if row["schedule"]:
            next_waiting(row["schedule"])
        return
    rows = _runs("kind = ? AND own = 1 AND state IN ('running', 'waiting')", (row["kind"],), "ORDER BY due, rowid")
    waits = next((each for each in rows if each["state"] == "waiting"), None)
    if waits and all(each["state"] == "waiting" for each in rows) and _move(waits["client_id"], ("waiting",), state="running"):
        launch(waits["client_id"])


def launch(client_id, resumed=False):
    if client_id in active or not components.main_hub() or closing.closing():
        return
    active.add(client_id)
    task = asyncio.create_task(_go(client_id, resumed))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _go(client_id, resumed=False):
    row = None
    try:
        row = get_run(client_id)
        if row is not None:
            await _attempt(row, resumed)
    except Exception as error:
        logger.exception("scheduled run %s broke", client_id)
        if not closing.closing():
            _set_run(client_id, state="failed", error=str(error)[:ERROR_CHARS], finished=time.time())
    finally:
        active.discard(client_id)
    if row is not None:
        follow(row)


def next_waiting(schedule):
    """The run that waited for the one before it starts now, and takes the place of one that was to be tried again."""
    rows = _runs("schedule = ? AND own = 1 AND state IN ('running', 'waiting', 'retry')", (schedule,), "ORDER BY due")
    waits = [row for row in rows if row["state"] == "waiting"]
    if not waits or any(row["state"] == "running" for row in rows):
        return
    for row in rows:
        if row["state"] == "retry":
            _move(row["client_id"], ("retry",), state="did_not_run", error=OVERTAKEN, finished=time.time(), next_try=None)
    if _move(waits[0]["client_id"], ("waiting",), state="running"):
        launch(waits[0]["client_id"])


def lands_in_room(row):
    return row["options"].get("lands") != "history"


def conversation(row):
    return brains.MAIN if lands_in_room(row) else f"schedule-{row['schedule']}"


def pick(options):
    """(model, effort) he chose for this schedule, "" for the part that follows the hub; None when both do."""
    model, effort = options.get("model") or "", options.get("effort") or ""
    return (model, effort) if model or effort else None


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _list(value):
    return value if isinstance(value, list) else []


def _answer(turn):
    """What the turn said. The CLI gives an error it ends on as the text too, and that is no answer."""
    text = _text(turn.text)
    return "" if text == agent.FALLBACK or text and text == _text(turn.error) else text


def unreached(turn):
    """Whether the turn never got an answer out of a model and did nothing, so trying again is safe."""
    if _list(turn.steps) or _list(turn.objects) or getattr(turn, "acted", False) is True:
        return False
    if _text(getattr(turn, "unreached", "")):
        return True
    text, error = _answer(turn), _text(turn.error)
    if text == brains.SIGN_IN_NOTE or getattr(turn, "auth", False) is True and not text:
        return True
    return bool(error) and not text and bool(UNREACHED_RE.search(error))


async def _attempt(row, resumed=False):
    client_id, other = row["client_id"], brought(row["kind"])
    if other is None and row["kind"] not in KINDS:
        _set_run(client_id, state="did_not_run", error=WHY["off"], finished=time.time())
        return
    room = lands_in_room(row) and other is None
    said = row["said"]
    if room and said is None:
        said = (db.by_client_id(client_id, sections.MAIN_ID)[0] or {}).get("id")
    if room and said is None:
        said = db.add_message("schedule", "user", row["text"], {
            "section": sections.MAIN_ID, "client_id": client_id,
            "schedule": {"id": row["schedule"], "kind": row["kind"], "title": row["title"], "due": row["due"]}})
    now = time.time()
    _set_run(client_id, state="running", said=said, started=row["started"] or now, attempt=row["attempt"] + 1,
             next_try=None, error="", hub=host())
    conv, chosen = conversation(row), pick(row["options"])
    notes = [note for note in (row["note"], RESUMED if resumed else "") if note]
    turn, error = None, ""
    try:
        if other is not None:
            turn = await other.turn(get_run(client_id), resumed)
            if turn is None:
                return
        else:
            turn = await brains.ask(conv, row["text"], origin=ORIGIN, **({"notes": notes} if notes else {}),
                                    **({"message_id": said} if room else {}), **({"pick": chosen} if chosen else {}))
    except Exception as problem:
        logger.exception("scheduled run %s failed", client_id)
        error = str(problem)[:ERROR_CHARS] or type(problem).__name__
    if closing.closing() and (turn is None or not _answer(turn)):
        # Cut off by the hub's own stop. The row stays as it is, for the next start to take up.
        logger.info("scheduled run %s stops with the hub", client_id)
        return
    if turn is not None and unreached(turn):
        tried = row["attempt"]
        if tried < len(RETRY_AFTER):
            _set_run(client_id, state="retry", error=UNREACHED, next_try=time.time() + RETRY_AFTER[tried])
            logger.warning("scheduled run %s: %s, next try in %s s", client_id, _text(turn.error)[:120], RETRY_AFTER[tried])
            return
        error = UNREACHED
    await _finish(get_run(client_id), turn, error)
    if not room and other is None:
        try:
            await brains.reset(conv)
        except Exception:
            logger.exception("could not close the conversation of scheduled run %s", client_id)


async def _finish(row, turn, error):
    """Puts the outcome where he asked for it, then closes the run. A run that asks him something is always in the
    room, where the question can be answered."""
    client_id, other = row["client_id"], brought(row["kind"])
    reply = _answer(turn) if not error else ""
    if not error and not reply:
        error = _text(turn.error) or WHY["no_answer"]
    state = "failed" if error else "done"
    shown = reply or (agent.FALLBACK if turn is not None and not _text(turn.error) else f"That failed: {error[:ERROR_CHARS]}")
    objects, did = _list(getattr(turn, "objects", None)), _text(getattr(turn, "did", ""))
    asked = [block for block in objects if questions.asks(block)]
    message_id = None
    if lands_in_room(row) or asked:
        filed = [each for each in _list(getattr(turn, "threads", None)) if isinstance(each, str)]
        try:
            done = await delivery.deliver(
                shown, "scheduled" if other is None else row["kind"], objects=asked or None, client_id=client_id,
                source="schedule" if other is None else delivery.SOURCE,
                meta={"did": did, "pushed": other is not None, "schedule": {"id": row["schedule"], "title": row["title"]},
                      **({"threads": filed} if filed else {}), **({"brought": turn.brought} if _text(getattr(turn, "brought", "")) else {})},
                telegram_text=f"Scheduled task done. {shown}")
            message_id = (done or {}).get("id")
        except Exception:
            logger.exception("could not tell the owner about scheduled run %s", client_id)
    _set_run(client_id, state=state, error=error[:ERROR_CHARS], reply=reply, reply_id=message_id, finished=time.time(),
             steps=[str(step) for step in _list(getattr(turn, "steps", None))][:50],
             asked=[block["id"] for block in asked if block.get("id")], model=_text(getattr(turn, "model", "")))
    if row["options"].get("notify"):
        await (other.ping if other else ping)(row, shown)


async def ping(row, text):
    """The phone notification a schedule asks for when a run ends. One whose outcome is in no conversation waits with its words
    while he sleeps; any other is there to read when he wakes."""
    if not components.main_hub():
        return
    try:
        await gatekeeper.ping({"op": "notify", "title": row["title"], "text": " ".join(text.split())[:PING_CHARS], "label": "schedule"},
                              "schedule", keep="" if lands_in_room(row) else f"{row['title']}: {text}")
    except Exception as error:
        logger.warning("scheduled run %s: the phone ping failed: %s", row["client_id"], error)


# What a restart or a wait leaves behind

def wanted(row):
    """Whether a run that waits is still asked for: a cadence he paused or deleted since takes its retry with it."""
    if row["manual"] or row["recurrence"] in ("", "none") or not _read["ok"]:
        return True
    found = _rows("SELECT data FROM schedules WHERE id = ?", (row["schedule"],))
    return bool(found) and json.loads(found[0]["data"]).get("status") != "paused"


def take_up(now=None):
    """Starts what is due to start: a retry whose time has come, a run a stopped hub left behind, once, and a run
    whose turn it is. Everything it cannot start any more is closed."""
    now = time.time() if now is None else now
    if closing.closing():
        return
    for row in _runs("own = 1 AND state IN ('running', 'waiting', 'retry')", (), "ORDER BY due"):
        client_id = row["client_id"]
        if client_id in active:
            continue
        if row["hub"] != host():
            _set_run(client_id, state="failed" if row["attempt"] else "did_not_run", error=CUT_OFF, finished=now, next_try=None)
        elif row["state"] == "retry":
            if not wanted(row):
                _move(client_id, ("retry",), state="did_not_run", error=WHY["paused"], finished=now, next_try=None)
            elif (row["next_try"] or 0) <= now and _move(client_id, ("retry",), state="running", next_try=None):
                launch(client_id)
        elif row["state"] == "running":
            _, answered = db.by_client_id(client_id, sections.MAIN_ID)
            if answered is not None:
                _set_run(client_id, state="done", reply=answered["text"], reply_id=answered["id"], finished=now)
            elif row["resumed"] or now - (row["started"] or now) > RESUME_S:
                _set_run(client_id, state="failed", error=CUT_OFF, finished=now)
            else:
                logger.warning("scheduled run %s was cut off by a restart; taking it up", client_id)
                _set_run(client_id, resumed=1)
                launch(client_id, resumed=bool(row["attempt"]))
    for row in _runs("own = 1 AND state = 'waiting'", (), "ORDER BY due"):
        if row["client_id"] not in active:
            follow(row)


def prune(now=None):
    now = time.time() if now is None else now
    _write("DELETE FROM schedule_runs WHERE state NOT IN ('running', 'waiting', 'retry') AND (due < ? OR client_id NOT IN"
           " (SELECT client_id FROM schedule_runs ORDER BY due DESC LIMIT ?))", (now - KEEP_DAYS * 86400, KEEP_RUNS))


async def run():
    """The main hub's loop."""
    synced = pruned = 0.0
    while True:
        try:
            now = time.time()
            if now - synced >= SYNC_S:
                synced = now
                await asyncio.to_thread(sync)
            if now - pruned >= 86400:
                pruned = now
                await asyncio.to_thread(prune)
            take_up()
        except Exception:
            logger.exception("the schedules loop failed")
        if not await loops.rest(LOOK_S):
            return


# The mirror of the reminder service

LEFT_OUT = ("next", "next_words", "last_delivery")
OUTCOMES = {"sent": "done", "failed": "failed", "dropped": "did_not_run", "cancelled": "did_not_run"}


def _tell(argv):
    """The answer of the remind CLI. Raises Problem with its own words when it says no."""
    reply = reminders.run(argv)
    if reply.get("ok"):
        return reply
    error = str(reply.get("error") or "the reminder service did not answer")
    if "invalid choice" in error or "unrecognized arguments" in error:
        raise Problem(503, OUTDATED)
    raise Problem(503 if "did not answer" in error or "not installed" in error or error.startswith("remind failed") else 400, error)


def sync():
    """Copies the service's schedules and the outcomes only it knows. Writes nothing when nothing changed, since
    each write makes the standby fetch the whole database again. True when it could be read."""
    if not components.main_hub():
        return False
    with _lock:
        return _sync()


def _sync():
    try:
        found = _tell(["overview", f"--days={KEEP_DAYS}"])["result"]
    except Problem as problem:
        _read.update(at=time.time(), ok=False, error=problem.detail)
        return False
    fresh = {row["id"]: json.dumps({k: v for k, v in row.items() if k not in LEFT_OUT}, sort_keys=True)
             for row in found["schedules"]}
    held = {row["id"]: row["data"] for row in _rows("SELECT id, data FROM schedules")}
    moved = False
    for number, data in fresh.items():
        if held.get(number) != data:
            _write("INSERT INTO schedules (id, data) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET data = excluded.data", (number, data))
            moved = True
    for number in held.keys() - fresh.keys():
        _write("DELETE FROM schedules WHERE id = ?", (number,))
        moved = True
    known = {row["client_id"]: row for row in _rows("SELECT client_id, own, state, error, next_try FROM schedule_runs")}
    for each in found["runs"]:
        moved = _import(each, known.get(each["client_id"])) or moved
    seen = {each["client_id"] for each in found["runs"]}
    for client_id, row in known.items():
        if not row["own"] and row["state"] == "retry" and client_id not in seen:
            # The service was still trying it when its schedule was deleted, and speaks of it no more.
            moved = _write("UPDATE schedule_runs SET state = 'did_not_run', error = ?, next_try = NULL, finished = ?"
                           " WHERE client_id = ? AND own = 0", (WHY["deleted"], time.time(), client_id)) == 1 or moved
    _read.update(at=time.time(), ok=True, error="")
    if moved:
        changed()
    return True


def _import(each, held):
    """Keeps one occurrence as the service saw it, unless the hub ran it itself. True when something changed."""
    state = OUTCOMES.get(each["status"])
    if state == "done" and each.get("stale"):
        state = "did_not_run"
    if state is None and each["status"] == "pending" and each["attempts"] and each["error"]:
        state = "retry"
    if state is None or held is not None and held["own"]:
        return False
    error = WHY["too_late"] if each.get("stale") else "it was cancelled" if each["status"] == "cancelled" else each["error"] or ""
    next_try = each["next_attempt_at"] if state == "retry" else None
    if held is not None:
        if (held["state"], held["error"] or "", held["next_try"]) == (state, error[:ERROR_CHARS], next_try):
            return False
        _write("UPDATE schedule_runs SET state = ?, error = ?, next_try = ?, finished = ? WHERE client_id = ? AND own = 0",
               (state, error[:ERROR_CHARS], next_try, each["sent_at"], each["client_id"]))
        return True
    options = options_of(each.get("options"))
    fields = {"client_id": each["client_id"], "schedule": each["schedule"], "kind": each["kind"],
              "title": title_of(options, each["text"]), "text": each["text"], "options": options,
              "recurrence": each["recurrence"], "due": each["due_at"], "manual": int(each["manual"]),
              "missed": int(each["missed"] or 0), "late": int(each["late"]), "state": state, "error": error[:ERROR_CHARS],
              "started": each["claimed_at"], "finished": each["sent_at"], "attempt": each["attempts"], "next_try": next_try}
    if state == "done" and each["kind"] in KINDS:
        _, answered = db.by_client_id(each["client_id"], sections.MAIN_ID)
        if answered is not None:
            fields.update(reply=answered["text"], reply_id=answered["id"], finished=answered["ts"])
    return _add_run(fields, own=False)


# What the routes answer with

def _state(row):
    if row["asked"] and any((questions.get(each) or {}).get("state") == "pending" for each in row["asked"]):
        return "needs_input"
    return row["state"]


def because(row):
    """What happened that started a run another part brings."""
    if row["kind"] in KINDS or row["kind"] == "remind" or not row["note"]:
        return ""
    return str(json.loads(row["note"]).get("title") or "")


def public_run(row, whole=False):
    out = {"id": row["client_id"], "schedule": row["schedule"], "kind": row["kind"], "title": row["title"], "state": _state(row),
           "error": row["error"] or "", "due": row["due"], "started": row["started"], "finished": row["finished"],
           "attempt": row["attempt"], "next_try": row["next_try"], "late": bool(row["late"]), "manual": bool(row["manual"]),
           "missed": row["missed"], "lands": row["options"].get("lands") or "room", "message": row["reply_id"],
           "because": because(row)}
    reply = str(row["reply"] or "")
    if whole:
        return {**out, "text": row["text"], "reply": reply, "model": row["model"] or "",
                "steps": [{"step": step, "tool": events.plain_step(step)} for step in row["steps"]]}
    return {**out, "reply": " ".join(reply.split())[:200]}


def public(row, last=None):
    options = options_of(row.get("options"))
    return {"id": row["id"], "kind": row["kind"], "title": title_of(options, row["text"]), "text": row["text"], **options,
            "status": row["status"], "recurrence": row["recurrence"], "repeats": row["repeats"], "next": row.get("next_due_utc"),
            "time": str(row.get("anchor_local") or "")[:16], "home_only": bool(row.get("home_only")),
            "source": row.get("source") or "", "last": public_run(last) if last else None}


def listing():
    """Everything a client draws: the schedules, soonest first, and the latest runs."""
    if components.main_hub():
        with _lock:
            if time.time() - _read["at"] > FRESH_S:
                sync()
    rows = [json.loads(row["data"]) for row in _rows("SELECT data FROM schedules")]
    last = {row["schedule"]: row for row in _runs(
        "client_id IN (SELECT client_id FROM (SELECT client_id, ROW_NUMBER() OVER (PARTITION BY schedule ORDER BY due DESC,"
        " started DESC) AS place FROM schedule_runs) WHERE place = 1)")}
    rows.sort(key=lambda row: (row["status"] == "paused", row.get("next_due_utc") is None, row.get("next_due_utc") or "", row["id"]))
    here = components.main_hub()
    return {"schedules": [public(row, last.get(row["id"])) for row in rows], "runs": history(),
            "ideas": ideas(rows), "timezone": owner.zone_name(), "writable": here and _read["ok"], "error": _read["error"] if here else "",
            "now": time.time()}


def ideas(rows, now=None):
    """Ready-made schedules for someone with few of his own, from the parts of the hub that are on."""
    if sum(row["kind"] in KINDS and row["recurrence"] != "none" for row in rows) >= FEW:
        return []
    taken = {title_of(options_of(row.get("options")), row["text"]).lower() for row in rows}
    today = (now or dt.datetime.now(owner.zone())).date()
    found = []
    for idea in IDEAS:
        said = IDEA_WORDS[idea["id"]]
        if said["title"].lower() in taken or idea["part"] and not components.on(idea["part"]):
            continue
        due = idea["at"]
        if idea["day"] is not None:
            due = f"{today + dt.timedelta(days=(idea['day'] - today.weekday() - 1) % 7 + 1)}T{idea['at']}"
        found.append({"id": idea["id"], "kind": "task", **said, "due": due, "repeat": idea["repeat"]})
    return found


def _time(due, repeat):
    """The time to hand the service. Only a cron or manual one comes without."""
    due = _plain(str(due or "").strip())
    if not due and repeat != "manual" and not repeat.startswith("cron"):
        raise Problem(400, "it needs a time")
    return due or "now"


def coming(due, repeat="none", count=3, number=None):
    """The next times a time and a cadence come to, before anything is set, or what a change of schedule number would
    come to. Raises Problem."""
    repeat = _plain(str(repeat or "none").strip())
    argv = ["when", f"--repeat={repeat}", f"--count={int(count)}"]
    if number is None:
        return _tell([*argv, "--", _time(due, repeat)])["result"]
    due = _plain(str(due or "").strip())
    return _tell([*argv, f"--id={int(number)}", *(["--", due] if due else [])])["result"]


def history(schedule=None, before=None, limit=50):
    limit = max(1, min(int(limit), 200))
    return [public_run(row) for row in _runs(
        "(? IS NULL OR schedule = ?) AND (? IS NULL OR due < ?)", (schedule, schedule, before, before),
        f"ORDER BY due DESC, started DESC LIMIT {limit}")]


def one_run(client_id):
    row = get_run(client_id)
    if row is None:
        raise Problem(404, "no such run")
    return public_run(row, whole=True)


# Changes

def _plain(text):
    """The text, when it is one the reminder service can be handed and can store."""
    try:
        text.encode()
    except UnicodeEncodeError:
        raise Problem(400, "it holds a character that is no text")
    if "\0" in text:
        raise Problem(400, "it holds a character that is no text")
    return text


def _checked(given):
    """The options in a change, each one checked. Raises Problem."""
    out = {}
    if given.get("name") is not None:
        out["name"] = " ".join(_plain(str(given["name"])).split())[:TITLE_CHARS]
    if given.get("model") is not None:
        if given["model"] and not MODEL_RE.match(given["model"]):
            raise Problem(400, "that is no model name")
        out["model"] = given["model"]
    if given.get("effort") is not None:
        if given["effort"] and given["effort"] not in LEVELS:
            raise Problem(400, f"effort must be one of {', '.join(LEVELS)}")
        out["effort"] = given["effort"]
    if given.get("lands") is not None:
        if given["lands"] not in LANDS:
            raise Problem(400, "lands must be room or history")
        out["lands"] = given["lands"]
    if given.get("notify") is not None:
        out["notify"] = bool(given["notify"])
    return out


def _words(text):
    text = str(text or "").strip()
    if not text:
        raise Problem(400, "it needs its text")
    if len(text) > TEXT_CHARS:
        raise Problem(400, f"the text is longer than {TEXT_CHARS} characters")
    return _plain(text)


def _after(reply):
    """The schedule as it is now, once the change is mirrored."""
    from ... import upcoming

    reminders._cache.clear()
    upcoming.forget()
    sync()
    return public(reply["result"])


def create(kind, text, due="", repeat="none", source="app", **options):
    if kind not in KINDS:
        raise Problem(400, "kind must be message or task")
    repeat = _plain(str(repeat or "none").strip())
    due = _time(due, repeat)
    kept = {name: value for name, value in _checked(options).items() if value not in ("", None)}
    return _after(_tell(["add", f"--{kind}", f"--repeat={repeat}", f"--options={json.dumps(kept)}", f"--source={source}",
                         "--", due, _words(text)]))


def _row(number):
    found = _rows("SELECT data FROM schedules WHERE id = ?", (number,))
    if not found:
        sync()
        found = _rows("SELECT data FROM schedules WHERE id = ?", (number,))
    if not found:
        raise Problem(404, "no such schedule")
    return json.loads(found[0]["data"])


def edit(number, text=None, due=None, repeat=None, **options):
    # The options go to the service whole, so two changes at once must not start from the same old ones.
    with _lock:
        row = _row(number)
        argv = ["edit", str(number)]
        if text is not None:
            argv.append(f"--text={_words(text)}")
        if due:
            argv.append(f"--due={_plain(str(due).strip())}")
        if repeat:
            argv.append(f"--repeat={_plain(str(repeat).strip())}")
        changes = _checked(options)
        if changes:
            kept = {**(row.get("options") or {}), **changes}
            argv.append(f"--options={json.dumps({name: value for name, value in kept.items() if value not in ('', None)})}")
        if len(argv) == 2:
            raise Problem(400, "say what to change")
        return _after(_tell(argv))


VERBS = {"pause": "pause", "resume": "resume", "run": "now", "delete": "cancel"}


def act(number, verb):
    """Pause, resume, run now or delete. What still waited to run goes with a pause or a delete."""
    if verb not in VERBS:
        raise Problem(404, "no such action")
    with _lock:
        _row(number)
        done = _after(_tell([VERBS[verb], str(number)]))
    if verb in ("pause", "delete"):
        for row in _runs("schedule = ? AND own = 1 AND state IN ('waiting', 'retry')", (number,)):
            _move(row["client_id"], ("waiting", "retry"), state="did_not_run", finished=time.time(), next_try=None,
                  error=WHY["paused" if verb == "pause" else "deleted"])
    return done
