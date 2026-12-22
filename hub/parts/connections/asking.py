"""His yes: to one call of a tool that needs approval, and to a connection somebody else than he wants to add."""

import hashlib
import json
import threading
import time

from ... import deliver, questions
from . import servers, store
from .words import CARD

GOOD_S = 3600
KEEP_S = 7 * 24 * 3600
VALUE_CHARS = 200
FIELDS_MOST = 4
YES, ALWAYS, NO = 0, 1, 2
_lock = threading.Lock()
_proposed = []


def digest(tool, arguments):
    """Names one call: the tool as it is now, and every argument."""
    return f"{tool['print']}:{hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()}"


def written(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def card(connection, tool, arguments):
    """The question about one call, with what will really be sent."""
    fields = [{"label": CARD["service"], "value": connection["name"]}, {"label": CARD["tool"], "value": tool["title"]}]
    short = {name: value for name, value in arguments.items() if 0 < len(written(value)) <= VALUE_CHARS and "\n" not in written(value) and 0 < len(name) <= questions.FIELD_LABEL_CHARS}
    whole = len(short) == len(arguments) and len(arguments) <= FIELDS_MOST and len({name.lower() for name in arguments} | {f["label"].lower() for f in fields}) == len(arguments) + 2
    if whole:
        fields += [{"label": name, "value": written(value)} for name, value in arguments.items()]
    body = "" if whole else json.dumps(arguments, indent=1, ensure_ascii=False)
    if len(body) > questions.BODY_CHARS or body.count("\n") >= questions.BODY_LINES:
        fields.append({"label": CARD["size"], "value": CARD["characters"].format(count=len(body))})
    return {
        "header": connection["name"],
        "question": CARD["question"].format(tool=tool["title"], name=connection["name"]),
        "options": [{"label": CARD["once"]}, {"label": CARD["always"]}, {"label": CARD["no"]}],
        "allow_text": True,
        "approval": {"fields": fields, "body": body, "approve": YES + 1},
    }


def said_yes(connection, tool, digest_now):
    """Whether he said yes to exactly this call and no run has had it yet. It is used up by asking."""
    for question_id in store.calls(connection["id"], tool["tool"], digest_now):
        question = questions.get(question_id) or {}
        answer = question.get("answer") or {}
        if question.get("state") == "answered" and answer.get("choices") in ([YES], [ALWAYS]) and time.time() - float(answer.get("at") or 0) <= GOOD_S:
            return store.use_call(question_id)
    return False


def ask(connection, tool, arguments, digest_now, turn):
    """Asks him about one call. What the brain hears."""
    asking = turn.key or questions.turns.get(turn.conv)
    if asking and any(question.get("turn") == asking for question in questions.pending(turn.conv)):
        return ("Not run: another question of this turn already waits on him, and he gets one at a time. End your turn, and call this again after his answer.")
    try:
        asked = questions.ask(turn.conv, card(connection, tool, arguments), turn=turn.key or None, origin=turn.origin, persona=turn.persona)
    except ValueError as error:
        return f"Not run, and he cannot be asked about it: {error}"
    store.add_call(asked["id"], connection["id"], tool["tool"], digest_now)
    return (f"Not run yet: {questions.tool_text(asked)} When he says yes, call this tool again with exactly the same arguments, once. "
            "With any other arguments he is asked again. When he says no, do not call it.")


def settled(question):
    """He answered: Always counts from here on."""
    answer = question.get("answer") or {}
    if question.get("state") == "answered" and answer.get("choices") == [ALWAYS] and store.allow_as_asked(question["id"]):
        servers.changed_now()


def terms(connection):
    """What his yes to a connection covers."""
    return servers.command_print([connection["kind"], connection["address"], connection["auth"], connection["header"]])


def propose(connection, why="", turn=None):
    """Puts a connection in front of him that is not used until he says yes. A turn that proposed it carries the card."""
    program = connection["kind"] == store.STDIO
    shown_as = " ".join(connection["command"]) if program else connection["address"]
    if program and any(" " in part or not part for part in connection["command"]):
        shown_as = json.dumps(connection["command"], ensure_ascii=False)
    fields = [{"label": CARD["name"], "value": connection["name"]}]
    if len(shown_as) <= VALUE_CHARS:
        fields.append({"label": CARD["program"] if program else CARD["address"], "value": shown_as})
        body = why
    else:
        body = shown_as
    block = deliver.choice(
        f"connection-{connection['id']}", CARD["add_header"], (CARD["add_program"] if program else CARD["add"]).format(name=connection["name"]),
        [CARD["add_yes"], CARD["add_no"]],
        {"kind": "connection", "connection": connection["id"], "print": terms(connection),
         "decisions": ["add", "leave"]},
        approval={"fields": fields, "body": body, "approve": 1})
    store.change(connection["id"], question=block["id"])
    if turn is not None:
        with _lock:
            _proposed.append((turn.conv, turn.key, time.time(), block))
            del _proposed[:-20]
    return block


def shown(conv, since, turn=None):
    """The cards of what a turn proposed, each handed out once."""
    with _lock:
        mine = [each for each in _proposed if each[0] == conv and (each[1] == turn if each[1] else each[2] >= since - 1)]
        _proposed[:] = [each for each in _proposed if each not in mine]
    return [each[3] for each in mine]


def decided(question):
    """Carries out his answer about a connection. What he is told."""
    action = question["action"]
    connection = store.get(action.get("connection"))
    if connection is None or connection["question"] != question["id"]:
        raise questions.Refused(CARD["gone"])
    if questions.decision(question) != "add":
        servers.drop(connection["id"])
        store.remove(connection["id"])
        servers.changed_now()
        return CARD["left"]
    if action.get("print") != terms(connection):
        raise questions.Refused(CARD["other"])
    store.change(connection["id"], approved=servers.command_print(connection.get("command") or connection["address"]), question="", enabled=1, problem="", checked=None)
    servers.changed_now()
    threading.Thread(target=servers.check, args=(connection["id"], 30), daemon=True).start()
    return CARD["added"].format(name=connection["name"])
