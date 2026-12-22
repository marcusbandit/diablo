"""Does what a standing order does: a tool of the hub, a mail, work in a project. Each is written down before it is done, so a
run taken up again after a restart does none of them twice."""

import datetime as dt
import hashlib
import json
import logging
import time

from ... import components, gate, models, owner, parts, permissions, toolcall, tools
from . import authority, store, taking
from .words import DOING, OFF, SAID, SOURCE

logger = logging.getLogger(__name__)
TITLE_CHARS = 80
WAIT_S = 24 * 3600


class Undone(Exception):
    """It was not done, in words for the one who asked."""


class Missed(Undone):
    """A call or a meeting that will not be. `line` tells him so."""

    def __init__(self, do, order, why):
        super().__init__(why)
        self.line = SAID["missed"][do].format(to=authority.whole_name(order, do), why=why)


def digest(do, arguments):
    return hashlib.sha256(json.dumps([do, arguments], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def spec(name):
    """A tool of the hub as a run is offered it, without what a run may not ask of it."""
    found, left_out = tools.BY_NAME[name].spec(), authority.LEFT_OUT.get(name, ())
    schema = found.get("inputSchema") or {"type": "object", "properties": {}}
    kept = {key: value for key, value in (schema.get("properties") or {}).items() if key not in left_out}
    return {"name": name, "description": found.get("description") or "", "inputSchema": {**schema, "properties": kept}}


def trimmed(name, arguments):
    known = spec(name)["inputSchema"]["properties"]
    return {key: value for key, value in arguments.items() if key in known}


def room(order):
    """The conversation its tools run in, which also notes what they read from outside (hub/outside.py)."""
    return f"order-{order['id']}"


def hub_tool(name, arguments, order):
    """Runs a tool his sentence covers. What a run read before it takes nothing away from that."""
    def covered(called, given):
        tool = tools.BY_NAME[called]
        return gate.clear(tool, given, call) if gate.asks(tool, given) else gate.Verdict(True)

    call = toolcall.Call(conv=room(order), guard=room(order), check=covered)
    return str(toolcall.run(name, trimmed(name, arguments), call))


def of(order):
    """Where he reads that words came from which a run brought him."""
    return SOURCE.format(title=order["title"])


def source(order, event):
    """The same for what set it off, or nothing when only this hub can say that it happened."""
    return "" if event["own"] else of(order)


def allowed(name):
    """Raises Undone when he blocked the tool, also for what he said yes to before he did."""
    if permissions.blocked(name):
        raise Undone(DOING["blocked"].format(tool=permissions.title(name)))


def act(name, arguments, order, event, run):
    """One of ACTS. The same one with the same arguments happens once a run."""
    allowed(name)
    mark = digest(name, arguments)
    if not store.claim(order, run, name, event, mark):
        return DOING["again"]
    return hub_tool(name, arguments, order)


def mail(arguments):
    """The mail as it would go out: {account, address, subject, text, reply_to, answers}. Raises Undone."""
    box = parts.other("mail", "mailtools")
    if box is None or not components.tool_on("mail_send"):
        raise Undone(DOING["no_mail"])
    allowed("mail_send")
    try:
        found = box.drafted({key: arguments.get(key) for key in ("to", "subject", "text", "reply_to", "account") if arguments.get(key)})
    except Exception as error:
        raise Undone(str(error)) from None
    return {"account": found["account"], "address": found["address"], "subject": found["subject"], "text": found["text"],
            "reply_to": str(arguments.get("reply_to") or ""), "answers": (found["headers"] or {}).get("message-id", "")}


def send(draft, order, event, run, yes):
    """Sends it. `yes` names the one yes it goes out on, so it never goes twice."""
    allowed("mail_send")
    if not store.claim(order, run, authority.SEND, event, yes):
        raise Undone(DOING["again"])
    box = parts.other("mail", "mailtools")
    try:
        box.send({"account": draft["account"], "to": draft["address"], "subject": draft["subject"], "text": draft["text"],
                  "reply_to": draft["reply_to"]}, yes={"id": yes}, sent=lambda made: store.made(order, run, authority.SEND, event, made))
    except Exception as error:
        raise Undone(str(error)) from None
    return DOING["sent"].format(to=draft["address"])


def whole(do, order, event, run):
    """Does one of authority.WHOLE, exactly as his yes to the order fixed it: what the run hears, and what he is told beyond it. A call that has to wait, for the
    morning or for the line, is put by for later.py. Raises Missed when it will not be, and then it counts as never tried."""
    try:
        fresh = store.claim(order, run, do, event, do)
    except Exception:
        logger.exception("a standing order could not write down what it does")
        raise Missed(do, order, DOING["broke"]) from None
    if not fresh:
        raise Undone(DOING["again"])
    return begin(do, order, event, run)


def begin(do, order, event, run):
    """What whole() does once it is written down, now or when it has waited. Nothing of more than a day ago sets it off, unless he tries it by hand."""
    part, to = authority.whole(do), authority.whole_name(order, do)
    try:
        allowed(do)
        if part is None:
            raise Undone(OFF[do])
        if event["at"] < time.time() - WAIT_S and not store.by_hand(run):
            raise Undone(DOING["old"])
        if do == authority.CALL and store.did(order["id"], do, taking.midnight(), run):
            raise Undone(DOING["today"])
        part.start(authority.given(order, do), {"conv": room(order), "origin": "", "run": run}, event)
    except Exception as error:
        if not isinstance(error, (Undone, ValueError)):
            logger.exception("a standing order could not do %s", do)
            error = DOING["broke"]
        at = getattr(error, "again_at", 0)
        waits = at and at < event["at"] + WAIT_S
        if waits and noted(store.hold, order["id"], run, "whole", {"do": do, "event": event}, at):
            return DOING["waits"].format(why=error, time=clock(at)), SAID["waits"].format(to=to, why=error, time=clock(at))
        noted(store.release, run, do, do)
        raise Missed(do, order, DOING["broke"] if waits else error) from None
    noted(store.reclaim, run, do, do)
    return DOING[do].format(to=to), ""


def noted(write, *what):
    """Writes down how it went. What he is told does not hang on that. False when it could not be written."""
    try:
        write(*what)
        return True
    except Exception:
        logger.exception("a standing order could not write down how it went")
        return False


def clock(at):
    return f"{dt.datetime.fromtimestamp(at, owner.zone()):%A at %H:%M}"


def what_came(do, order, run):
    """What he is told of one of authority.WHOLE that this run began before the hub restarted. It is not tried again."""
    part, to = authority.doer(do), authority.whole_name(order, do)
    for each in store.held("run = ? AND what = 'whole' AND state = 'held'", (run,)):
        return SAID["waits"].format(to=to, why=DOING["waited"], time=clock(each["at"]))
    return "" if part is not None and part.began(run) else SAID["unsure"][do].format(to=to)


def start(project, title, order, event, run, yes):
    """Starts work in a project of his. What it is told is his own sentence, and what happened as data."""
    if not store.claim(order, run, authority.START, event, yes):
        raise Undone(DOING["again"])
    options = order["options"]
    model = {"instanceId": "claudeAgent", "model": models.current(options.get("model") or models.OPUS),
             "options": [{"id": "effort", "value": options.get("effort") or "high"}]}
    made = None
    for begin in parts.hooks("start thread"):
        try:
            made = begin(name_of(project), " ".join(str(title or order["title"]).split())[:TITLE_CHARS], brief(order, event), model, key=yes, kind="partner")
        except Exception as error:
            raise Undone(str(error)) from None
    if not made:
        store.release(run, authority.START, yes)
        raise Undone(DOING["no_project"].format(project=project))
    store.made(order, run, authority.START, event, made["thread"])
    return DOING["started"].format(project=project)


def name_of(project):
    """A project as T3 is asked for it: the last word of owner/name, letters and digits only."""
    return "".join(letter for letter in str(project).rstrip("/").rpartition("/")[2].lower() if letter in "abcdefghijklmnopqrstuvwxyz0123456789")


def brief(order, event):
    return DOING["brief"].format(text=order["text"], event=fenced(event_text(event), digest(event["key"], order["id"])))


def event_text(event):
    lines = [event["title"], *(f"{name}: {value}" for name, value in event["fields"].items())]
    return "\n".join(lines) + (f"\n\n{event['text']}" if event["text"] else "")


def fenced(text, mark):
    """Somebody else's words between two lines nobody can guess."""
    return f"{mark}\n{text}\n{mark}"
