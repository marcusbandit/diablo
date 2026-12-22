"""The lines he typed that wait their turn, where he can see and change them (#910).

A client hands a typed line to POST /v1/queue instead of holding a request open for its whole turn.
The line waits here, in the database, until nothing else runs with that persona in that conversation,
and then runs like any other chat turn. Until then it can be changed, moved, taken back or sent now.

One line runs at a time per lane, which is a section and a persona. A lane is busy while any turn is
open there, whoever started it (busy.running and liveturns.running), so a spoken line that waits for
the brain always goes before a line that waits here, and nothing here is on its path: busy.end and
Live.end only ask for a look at the queue once their turn is over.

A line leaves the table when its turn has answered. One whose turn broke off stays as `failed`, with its
words, and one the hub went down under is failed too: it may have done half of what was asked, so only he
sends it again. Lines still waiting go on after a restart, but not when the hub was gone long enough for the
standby to have answered him: they are `held` then, until he says so. A line that waited answers nothing he
was asked after he wrote it (answering.match, before): a "yes" typed while a reply runs is no yes to the
question that reply ends with. The client id is the key, so the same line sent twice is one line.
"""

import asyncio
import contextvars
import json
import logging
import time

from . import brains, busy, closing, db, devices, events, files, liveturns, personas, replies, sections, settings

logger = logging.getLogger(__name__)

WAITING, RUNNING, FAILED, HELD = "waiting", "running", "failed", "held"
OPEN = (WAITING, FAILED, HELD)
# The standby takes over after a minute without this hub (standby.FAIL_AFTER), so a line is not run after less.
GONE_S = 45
BEAT_S = 15
ALIVE = "lineup.alive"
STOP_WITHIN_S = 60
STOP_AGAIN_S = 0.1
LINES_MAX = 50
RESTARTED = "restarted"

# Set by the server: runs one line as a chat turn, and stops what runs in a section for one persona.
run_line = None
stop_turn = None
_beating = None

_tasks: dict = {}
_stopping: set = set()
_looking = {"soon": False}


def elsewhere():
    """Whether another hub answers these lines: a standby only holds a copy of them. Set by the server."""
    return False


class Problem(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _rows(where="1 = 1", args=()):
    with db._lock:
        found = db._conn.execute(f"SELECT * FROM queued_lines WHERE {where} ORDER BY position, created", args).fetchall()
    return [dict(row, body=json.loads(row["body"])) for row in found]


def _write(sql, args=()):
    with db._lock:
        count = db._conn.execute(sql, args).rowcount
        db._conn.commit()
    return count


def get(client_id):
    return next(iter(_rows("client_id = ?", (str(client_id),))), None)


def public(line):
    body = line["body"]
    return {"client_id": line["client_id"], "section": line["section"], "text": body["text"], "state": line["state"],
            "error": line["error"], "created": line["created"], "persona": persona_of(line), "source": body.get("source") or "",
            **({"files": [files.public(record) for record in map(files.get, body["attachments"]) if record]} if body.get("attachments") else {}),
            **{key: body[key] for key in ("attachments", "edits", "reply_to", "alone") if body.get(key) is not None}}


def listing(section=None):
    return [public(line) for line in (_rows("section = ?", (section,)) if section else _rows())]


def tell(section):
    events.publish({"kind": "queue", "section": section, "lines": listing(section)})


def persona_of(line):
    """Who a line goes to, the way chat_turn picks them. That can hang on who answered last, so a line that
    runs keeps who it was when it started."""
    body = line["body"]
    if line.get("state") == RUNNING and body.get("lane"):
        return body["lane"]
    text, addressed = body["text"], personas.valid(body.get("persona"))
    replied = db.get_message(body["reply_to"]) if body.get("reply_to") is not None else None
    return personas.picked(text, body.get("agent")) or replies.persona_for(replied, text, addressed) or personas.route(text, addressed)


def waited_note(written):
    """For a turn whose line waited here."""
    return (f"(He wrote this at {time.strftime('%H:%M', time.localtime(written))} and it waited until you were free. "
            "It is no answer to anything you wrote after that, and no yes to anything you asked there.)")


def _end_of_line(first=False):
    with db._lock:
        low, high = db._conn.execute("SELECT MIN(position), MAX(position) FROM queued_lines").fetchone()
    return (low or 0) - 1 if first else (high or 0) + 1


def caller_id(caller):
    """Who sent a line, as it is kept: the machines, or a device by its id. Never a token."""
    return "" if (caller or {}).get("master") else str(((caller or {}).get("device") or {}).get("id") or "none")


def caller_of(line):
    """The caller of a line as of now, so a device he revoked while it waited sends nothing any more."""
    if line["device"] == "":
        return {"master": True}
    device = next((d for d in db.list_devices() if str(d["id"]) == line["device"]), None)
    if device is None:
        raise Problem(403, "this device is no longer paired")
    return {"master": False, "device": device}


def add(body, caller, now=False):
    """Puts a line in its place and answers it, or None when it was answered already. The same client id again
    is the same line: one that failed or was held goes on, first in line, with the text it has now."""
    client_id = str(body.get("client_id") or "")
    text = str(body.get("text") or "").strip()
    if not client_id:
        raise Problem(400, "a line needs a client id")
    if not text and not body.get("attachments"):
        raise Problem(400, "empty text")
    section = sections.live(str(body.get("section") or "").strip() or sections.MAIN_ID)
    if section is None:
        raise Problem(404, "no such section")
    line = get(client_id)
    if line is not None:
        if line["state"] in (FAILED, HELD):
            _write("UPDATE queued_lines SET state = ?, error = '', position = ?, body = ? WHERE client_id = ?",
                   (WAITING, _end_of_line(first=True), json.dumps({**line["body"], "waited": True}), client_id))
        elif not now or line["state"] == RUNNING:
            return public(line)
    else:
        his, answered = db.by_client_id(client_id, section["id"])
        if answered is not None or (his is not None and (his["meta"] or {}).get("answered_by") is not None):
            return None
        if len(_rows("section = ?", (section["id"],))) >= LINES_MAX:
            raise Problem(429, "too many lines wait already")
        kept = {**{key: value for key, value in body.items() if value is not None}, "text": text, "section": section["id"], "client_id": client_id,
                "written": time.time()}
        kept["waited"] = bool(_rows("section = ?", (section["id"],))) or blocked({"section": section["id"], "body": kept})
        _write("INSERT INTO queued_lines (client_id, section, created, position, state, error, device, body) VALUES (?, ?, ?, ?, ?, '', ?, ?)",
               (client_id, section["id"], time.time(), _end_of_line(), WAITING, caller_id(caller), json.dumps(kept)))
        alive()
    line = get(client_id)
    tell(line["section"])
    look_soon()
    return public(line)


def _open(client_id):
    line = get(client_id)
    if line is None:
        raise Problem(404, "no such line")
    if line["state"] not in OPEN:
        raise Problem(409, "he started on it")
    return line


def change(client_id, text=None, held=None, attachments=None, before=False, caller=None):
    """New words, a hold while he edits it, or another place: before the line named, or last for None. A line that
    got new words or files from the hub's own token, or from a device he has not approved, is that one's from then on, not the
    device's that queued it."""
    line = _open(client_id)
    state, position, body, device = line["state"], line["position"], line["body"], line["device"]
    if caller is not None and not devices.his(caller) and (text is not None or attachments is not None):
        device = caller_id(caller)
    if attachments is not None:
        body = {**body, "attachments": [str(file_id) for file_id in attachments]}
    if text is not None:
        if not str(text).strip() and not body.get("attachments"):
            raise Problem(400, "empty text")
        body = {**body, "text": str(text).strip(), "written": time.time(), "waited": True}
    if held is not None and state != FAILED:
        state = HELD if held else WAITING
    if before is not False:
        others = [row for row in _rows("section = ?", (line["section"],)) if row["client_id"] != client_id]
        at = next((i for i, row in enumerate(others) if row["client_id"] == before), None) if before else len(others)
        if at is None:
            raise Problem(404, "no such line to put it before")
        low = others[at - 1]["position"] if at else None
        high = others[at]["position"] if at < len(others) else None
        position = (low + high) / 2 if low is not None and high is not None else high - 1 if high is not None else (low or 0) + 1
    if not _write("UPDATE queued_lines SET state = ?, position = ?, body = ?, device = ? WHERE client_id = ? AND state = ?",
                  (state, position, json.dumps(body), device, line["client_id"], line["state"])):
        raise Problem(409, "he started on it")
    tell(line["section"])
    look_soon()
    return public(get(client_id))


def remove(client_id):
    line = _open(client_id)
    _write("DELETE FROM queued_lines WHERE client_id = ?", (line["client_id"],))
    tell(line["section"])


async def send_now(client_id):
    """The line goes next, and what runs before it is stopped."""
    line = _open(client_id)
    _write("UPDATE queued_lines SET state = ?, error = '', position = ? WHERE client_id = ?",
           (WAITING, _end_of_line(first=True), line["client_id"]))
    tell(line["section"])
    for persona in {persona_of(line), *(personas.of(live.where.get("persona")) for live in blocking(line))}:
        if blocked(line) or _starting(line["section"], persona):
            await stop(line["section"], persona)
    look_soon()
    found = get(client_id)
    return public(found) if found else None


def joinable(line):
    """The typed turn whose reply can take a line in, or None. A spoken one never does: its words are on their way out."""
    persona = persona_of(line)
    return next((live for live in liveturns.running.values()
                 if live.where.get("joins") and live.where["section"] == line["section"] and live.id != line["body"].get("alone")
                 and personas.of(live.where.get("persona")) == persona and not live.line.over.is_set()), None)


def join(client_id):
    """The line goes into the reply he is writing now, and is answered there. When that one ends before it has
    read the line, or cannot take it, the line waits in its place again."""
    line = _open(client_id)
    live = joinable(line)
    if line["body"].get("edits") is not None or live is None:
        raise Problem(409, "no reply to add this to")
    _start(line, live)
    return public(get(client_id))


async def stop(section, persona=None, using=None):
    """Stops what runs in a section, for one persona or both. A typed turn that is still being prepared, or that
    waits behind another, has no brain to stop yet: it is told, and stopped the moment it has one."""
    lives = [live for live in _lives(section) if live.line is not None and persona in (None, personas.of(live.where.get("persona")))]
    starting = [(client_id, _tasks[client_id]) for client_id in _starting(section, persona)
                if client_id not in {live.where.get("client_id") for live in lives}]
    for live in lives:
        live.line.stopped = True
    stopped = await (using or stop_turn)(section, persona)
    for wait in [_stop_live(live) for live in lives] + [_stop_starting(*each) for each in starting]:
        task = asyncio.get_running_loop().create_task(wait)
        _stopping.add(task)
        task.add_done_callback(_stopping.discard)
    return bool(stopped or lives or starting)


async def _stop_live(live):
    """Ends one typed turn, and never another one: its line names a session only while this turn runs in it."""
    until = time.monotonic() + STOP_WITHIN_S
    while not live.over and time.monotonic() < until:
        session = live.line.session() if live.line.session is not None else None
        if session is not None and session.busy:
            session.kill()
            return
        await asyncio.sleep(STOP_AGAIN_S)


async def _stop_starting(client_id, task):
    """The same for a line that has only just started and has no turn to see yet."""
    while _tasks.get(client_id) is task:
        live = next((live for live in liveturns.running.values() if live.where.get("client_id") == client_id), None)
        if live is not None:
            if live.line is not None:
                live.line.stopped = True
                await _stop_live(live)
            return
        await asyncio.sleep(STOP_AGAIN_S)


def _starting(section, persona=None):
    """The client ids of the lines that run now."""
    return [line["client_id"] for line in _rows("section = ? AND state = ?", (section, RUNNING))
            if line["client_id"] in _tasks and persona in (None, persona_of(line))]


def _lives(section):
    now = time.time()
    return [live for live in liveturns.running.values() if live.where["section"] == section and now - live.since < liveturns.MAX_AGE_S]


def blocking(line):
    """The turns a line waits for: those of its persona in its section, and the one that answers the line it edits."""
    persona, edits = persona_of(line), line["body"].get("edits")
    return [live for live in _lives(line["section"])
            if personas.of(live.where.get("persona")) == persona or edits is not None and live.message == edits]


def blocked(line):
    """Whether a line has to wait. The runs that go on in the background by themselves hold nobody up."""
    now, conv, persona = time.time(), sections.conv_for(line["section"]), persona_of(line)
    return bool(blocking(line)) or any(
        turn["conv"] == conv and turn["persona"] == persona and turn["origin"] != brains.DEEP_ORIGIN and now - turn["since"] < busy.MAX_AGE_S
        for turn in busy.running.values())


def look_soon():
    """A look at the queue once whatever runs now is done with its step. Safe from any thread and without a loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = events._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(look_soon)
        return
    if not _looking["soon"]:
        _looking["soon"] = True
        loop.call_soon(look)


def look():
    """Starts the first waiting line of every lane that is free."""
    _looking["soon"] = False
    if run_line is None or elsewhere() or closing.closing():
        return
    lines = _rows("state IN (?, ?)", (WAITING, RUNNING))
    # A line that has only just started has no turn to see yet, so its lane is taken whatever its place.
    taken = {(line["section"], persona_of(line)) for line in lines if line["state"] == RUNNING}
    for line in lines:
        lane = (line["section"], persona_of(line))
        if lane not in taken and not blocked(line):
            taken.add(lane)
            _start(line)


def _start(line, joins=None):
    client_id = line["client_id"]
    body = json.dumps({**line["body"], "lane": persona_of(line)})
    if not _write("UPDATE queued_lines SET state = ?, error = '', body = ? WHERE client_id = ? AND state = ?", (RUNNING, body, client_id, line["state"])):
        return
    tell(line["section"])
    # A context of its own: the turn that just ended left its message and origin in this one.
    _tasks[client_id] = asyncio.get_running_loop().create_task(_run(line, joins), context=contextvars.Context())


async def _run(line, joins=None):
    client_id = line["client_id"]
    error, back = None, None
    try:
        body = line["body"]
        written = float(body.get("written") or line["created"])
        await run_line(body, caller_of(line), written=written if joins is not None or body.get("waited") or time.time() - written > 1 else None,
                       **({"joins": joins} if joins is not None else {}))
    except brains.Unjoined as left:
        if left.started:
            error = "the agent failed"
        else:
            back = {**line["body"], "waited": True, **({"alone": joins.id} if left.alone else {})}
    except asyncio.CancelledError:
        # The hub goes down: settle() finds the line at the next start.
        raise
    except Exception as problem:
        error = str(getattr(problem, "detail", "") or problem or type(problem).__name__)[:300]
        if not hasattr(problem, "detail"):
            logger.exception("a line of the queue broke off")
    finally:
        _tasks.pop(client_id, None)
    if back is not None:
        _write("UPDATE queued_lines SET state = ?, body = ? WHERE client_id = ?", (WAITING, json.dumps(back), client_id))
    elif error is None:
        _write("DELETE FROM queued_lines WHERE client_id = ?", (client_id,))
    else:
        _write("UPDATE queued_lines SET state = ?, error = ? WHERE client_id = ?", (FAILED, error, client_id))
    tell(line["section"])
    look_soon()


def settle():
    """At the start: what became of the lines the last hub left."""
    away = time.time() - float(settings.get(ALIVE) or 0) > GONE_S
    for line in _rows():
        client_id = line["client_id"]
        if line["state"] == RUNNING:
            his, answered = db.by_client_id(client_id, line["section"])
            if answered is not None or (his is not None and (his["meta"] or {}).get("answered_by") is not None):
                _write("DELETE FROM queued_lines WHERE client_id = ?", (client_id,))
                continue
            if his is not None:
                # The line keeps his words, and is stored again when he sends it again.
                db.delete_message(his["id"])
            _write("UPDATE queued_lines SET state = ?, error = ? WHERE client_id = ?", (FAILED, RESTARTED, client_id))
        elif line["state"] == WAITING and away:
            _write("UPDATE queued_lines SET state = ? WHERE client_id = ?", (HELD, client_id))


async def _beat():
    """While lines wait, notes that this hub is up, so the next start knows how long it was gone."""
    while True:
        if _rows("state = ?", (WAITING,)):
            alive()
        await asyncio.sleep(BEAT_S)


def alive():
    settings.set_setting(ALIVE, time.time())


def start(run, stop_it, other_hub):
    """The server is up: run(body, caller) answers one line, stop_it(section, persona) ends what runs, and
    other_hub() says whether that is another hub's work."""
    global run_line, stop_turn, elsewhere, _beating
    run_line, stop_turn, elsewhere = run, stop_it, other_hub
    if elsewhere():
        return
    settle()
    for ended in (busy.ended, liveturns.ended):
        if look_soon not in ended:
            ended.append(look_soon)
    _beating = asyncio.get_running_loop().create_task(_beat())
    look_soon()
