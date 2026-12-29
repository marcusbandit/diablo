"""What becomes of a reminder when it comes due, asked before anything of it is said, shown or pinged.

at_due() takes the judgement of the model (planner.py). One not older than FRESH_S, made on the same day and after his last line,
holds, and replan.py sees to it that there is one by the time a reminder comes due. Without one a reminder that may move is held
while it is judged, for WAIT_MOST_S at most, and then comes as it is. One whose minute matters never waits: it comes, unless a
judgement that is ready calls it off.

A move is silent. It is for that one time (`remind move`), and its reason stays with the reminder, where list_reminders shows it.
STATE keeps the day all reminders were last judged on, so a restart judges nothing twice.
"""

import json
import logging
import os
import threading
import time
from pathlib import Path

from ... import gatekeeper, planwords
from . import day, planner, reminders
from .ledger import parse_client

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_REPLAN_STATE") or Path.home() / ".local" / "state" / "diablo" / "replan.json")
KIND = "reminder"
FRESH_S = 20 * 60
WAIT_MOST_S = 180
RETRY_S = 30
HOLD_MOST_S = 150
KEPT_MOST = 200
THINKING = "it is being judged against his day"
OFF = "he said it is off"

_lock = threading.RLock()
_rulings, _asked, _marks = {}, {}, {}


def forget():
    """Clears what is kept in memory."""
    for kept in (_rulings, _asked, _marks):
        kept.clear()


def seen():
    """The marks of the day everything was last judged on, None before the first time."""
    try:
        found = json.loads(STATE.read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and "facts" in found and "ahead" in found else None


def keep(marks):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(marks))
        tmp.replace(STATE)
    except OSError:
        logger.exception("could not keep the day the reminders were judged on")


def stored():
    """The reminders of the store, those that are over included. Tasks say themselves what they are for."""
    return [row for row in reminders.by_id().values() if row.get("kind") == "remind"]


def came(row, due):
    """(its own time, how often it was moved) for an occurrence that has come due."""
    last = row.get("last_delivery") or {}
    plan = (last.get("plan") or {}) if last.get("due_at") == due else {}
    return float(plan.get("slot") or due), int(plan.get("moves") or 0)


def judge(items, look):
    """Has the model judge them all in one go and keeps what it says for when each comes due. Whether it answered."""
    try:
        said = planner.judge(items, look)
    except Exception as error:
        logger.warning("the reminders could not be judged: %s", error)
        return False
    marks = day.marks(look)
    with _lock:
        for place, ruling in said.items():
            _rulings[(items[place]["id"], items[place]["slot"])] = {"at": look["now"], "marks": marks, "line": look["line"], "said": ruling}
        trim(_rulings)
    return True


def trim(kept):
    for key in list(kept)[:-KEPT_MOST]:
        del kept[key]


def ready(each, look):
    """The model's ruling for one reminder while it still holds, else None."""
    kept = _rulings.get((each["id"], each["slot"]))
    if not kept or look["now"] - kept["at"] > FRESH_S or kept["line"] != look["line"] or day.changed(kept["marks"], day.marks(look), look["now"]):
        return None
    return kept["said"]


def stale(each, look, gap_s):
    """Whether one that is about to come due needs another judgement. While he talks every line would, so gap_s passes between two."""
    kept = _rulings.get((each["id"], each["slot"]))
    return ready(each, look) is None and (not kept or look["now"] - kept["at"] >= gap_s)


def move(each, at, why):
    """Moves this one time of a reminder, in silence. Whether the store took it."""
    reply = reminders.run(["move", str(each["id"]), f"@{int(at)}", f"--because={why}", "--slot", str(int(each["slot"]))])
    if not reply.get("ok"):
        logger.warning("reminder %s could not be moved: %s", each["id"], reply.get("error"))
        return False
    reminders.changed()
    gatekeeper.log("move", KIND, each["text"], f"to {day.clock_text(at)}: {why}")
    return True


def reads(reminder_id):
    """Whether it is known what a reminder is there for, so that it is judged when it comes due."""
    return planner.known(reminders.by_id().get(reminder_id, {}))


def called_off(client_id):
    """Whether he said himself that the plan this reminder is for him is off (hub/planwords.py), this one time of it."""
    reminder_id, due = parse_client(client_id)
    words = [word for word in planwords.live() if word["uid"] == f"reminder {reminder_id}" and word["state"] == planwords.CANCELLED]
    return bool(words) and str(int(came(reminders.by_id().get(reminder_id, {}), due)[0])) in {word["start"] for word in words}


def at_due(client_id, now=None, again=False):
    """What a reminder that has just come due may do. {} for one nobody has read yet, which comes as it is. Else purposed,
    whether a judgement stands behind it as judged, and either held or skipped as the hub answers the service, or the text it
    comes in when other words fit better. Blocking. again: the service is done with it, so nobody would ask twice."""
    now = time.time() if now is None else now
    reminder_id, due = parse_client(client_id)
    rows = stored()
    row = next((row for row in rows if row["id"] == reminder_id), None)
    if row is None or not planner.known(row) or client_id.endswith("-now"):
        return {}
    each = planner.item(row, due, came(row, due)[0], planner.DUE, came(row, due)[1], client_id)
    look = day.look(rows, now, ask_phone=False)
    ruling = ready(each, look)
    if ruling is None and planner.movable(each):
        if again:
            ruling = ready(each, look) if judge([each], look) else None
        elif think_first(each, now):
            return {"purposed": True, "held": True, "why": THINKING, "retry_s": RETRY_S}
    end = planner.settle(ruling, each, look)
    _asked.pop(client_id, None)
    settled(client_id, look)
    out = {"purposed": True, "judged": ruling is not None, "movable": planner.movable(each), "repeats": each["repeats"] != "once"}
    if end["do"] == planner.DROP:
        gatekeeper.log(gatekeeper.DROP, KIND, each["text"], end["why"], now)
        return {**out, "skipped": end["why"]}
    if end["do"] == planner.MOVE and move(each, end["at"], end["why"]):
        return {**out, "skipped": f"moved to {day.clock_text(end['at'])}: {end['why']}"}
    if end.get("firm"):
        gatekeeper.log(gatekeeper.DROP, KIND, each["text"], end["why"], now)
        return {**out, "skipped": end["why"]}
    return {**out, "own": each["text"], "text": end["text"]}


def think_first(each, now):
    """Whether a due reminder waits for its judgement, which is made in the background. Not once it failed, and never for long."""
    key = each["client_id"]
    with _lock:
        kept = _asked.setdefault(key, {"since": now, "busy": False, "failed": False})
        trim(_asked)
        if kept["failed"] or now - kept["since"] >= WAIT_MOST_S:
            return False
        if kept["busy"]:
            return True
        kept["busy"] = True

    def work():
        ok = False
        try:
            ok = judge([each], day.look(stored(), time.time(), ask_phone=True))
        except Exception:
            logger.exception("a due reminder could not be judged")
        finally:
            kept.update(busy=False, failed=not ok)

    threading.Thread(target=work, name="judge reminder", daemon=True).start()
    return True


def unsettled(found, now):
    """Whether his day has changed since a reminder that is about to be said, shown or pinged was judged. It then waits for the
    next judgement, for HOLD_MOST_S at most."""
    if not found.get("purposed") or not found.get("movable"):
        return False
    since = found.get("unsettled_at")
    if since and now - float(since) >= HOLD_MOST_S:
        return False
    before = _marks.get(found["client_id"]) or seen()
    return before is not None and day.changed(before, day.marks(day.look(stored(), now)), now)


def settled(client_id, look):
    """Notes that an open reminder still serves on this day."""
    _marks[client_id] = day.marks(look)
    trim(_marks)
