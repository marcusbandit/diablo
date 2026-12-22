"""Does what a standing order does: a tool of the hub, a mail, work in a project. Each is written down before it is done, so a
run taken up again after a restart does none of them twice."""

import hashlib
import json

from ... import components, gate, models, parts, permissions, toolcall, tools
from . import authority, store
from .words import DOING, SOURCE

TITLE_CHARS = 80


class Undone(Exception):
    """It was not done, in words for the one who asked."""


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
    """One of authority.WHOLE, exactly as his yes to the order fixed it."""
    allowed(do)
    part = authority.whole(do)
    if part is None:
        raise Undone(DOING["off"].format(tool=permissions.title(do)))
    if not store.claim(order, run, do, event, do):
        raise Undone(DOING["again"])
    try:
        part.start(authority.given(order, do), {"conv": room(order), "origin": ""}, event.get("begins") or 0)
    except ValueError as error:
        raise Undone(str(error)) from None
    return DOING[do].format(to=part.name(authority.given(order, do)))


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
