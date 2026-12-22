"""His yes: to one call of a tool that needs approval, and to a connection somebody else than he wants to add."""

import hashlib
import json
import struct
import threading
import time

from ... import deliver, doors, money, outside, questions
from . import keyring, servers, store
from .words import CARD

GOOD_S = 3600
KEEP_S = 7 * 24 * 3600
FIELDS_MOST = 4
YES, ALWAYS, NO = 0, 1, 2
_lock = threading.Lock()
_proposed = []


def digest(tool, arguments):
    """Names one call: the tool as it is now, and every argument."""
    return f"{tool['print']}:{hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()}"


def written(value):
    """A value as JSON, with every sign that could not be seen or would turn the text around written out."""
    return store.UNSEEN.sub(lambda found: found[0] if found[0] in "\n " else "".join(f"\\u{unit:04x}" for unit in struct.unpack(">" + "H" * (len(found[0].encode("utf-16-be")) // 2), found[0].encode("utf-16-be"))),
                            json.dumps(value, indent=1, ensure_ascii=False))


def simple(text, limit):
    """Whether a text can be a line on a card as it is."""
    return 0 < len(text) <= limit and store.plain(text, limit) == text


def card(connection, tool, arguments, secret="", why="", room=False):
    """The question about one call, with all of what will be sent. secret: what secret-looking thing it holds, which no Always
    covers. why: where the turn's text came from. In a room with several assistants it offers no Always either, since that holds
    for all of them. Raises ValueError when that does not fit on a card."""
    notes = [{"label": label, "value": value} for label, value in ((outside.HOLDS, secret[:1].upper() + secret[1:]), (outside.WHY, why)) if value]
    fields = [{"label": CARD["service"], "value": connection["name"]}, {"label": CARD["tool"], "value": tool["title"]}]
    texts = {name: value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) for name, value in arguments.items()}
    lines = len(texts) + len(notes) <= FIELDS_MOST and all(simple(name, questions.FIELD_LABEL_CHARS) and simple(text, questions.FIELD_VALUE_CHARS) for name, text in texts.items())
    if lines and len({name.lower() for name in texts} | {field["label"].lower() for field in fields + notes}) == len(texts) + len(fields) + len(notes):
        fields += [{"label": name, "value": text} for name, text in texts.items()]
        body = ""
    else:
        body = written(arguments)
    return {
        "header": connection["name"],
        "question": CARD["question"].format(tool=tool["title"], name=connection["name"]),
        "options": [{"label": CARD["once"]}, *([] if secret or room else [{"label": CARD["always"]}]), {"label": CARD["no"]}],
        "allow_text": True,
        "approval": {"fields": fields + notes, "body": body, "approve": YES + 1},
        "money": money.named(tool.get("tool"), tool["title"], *money.keys(arguments)) or bool(money.SUM.search(body or " ".join(texts.values()))),
    }


def always(question):
    """Whether his answer is the Always of a card that has one."""
    return len(question.get("options") or []) > NO and (question.get("answer") or {}).get("choices") == [ALWAYS] and not doors.room(question.get("conv"))


def said_yes(connection, tool, digest_now, turn):
    """The question he said yes to exactly this call on, when no run has had it yet and it counts for this turn, or None. It is used up by asking."""
    for question_id in store.calls(connection["id"], tool["tool"], digest_now):
        question = questions.get(question_id) or {}
        answer = question.get("answer") or {}
        if not questions.counts_for(question, turn.conv, turn.persona):
            continue
        if question.get("state") == "answered" and (answer.get("choices") == [YES] or always(question)) and time.time() - float(answer.get("at") or 0) <= GOOD_S:
            return question_id if store.use_call(question_id) else None
    return None


def ask(connection, tool, arguments, digest_now, turn, secret=""):
    """Asks him about one call. What the brain hears."""
    asking = turn.key or questions.turns.get(turn.conv)
    if asking and any(question.get("turn") == asking for question in questions.pending(turn.conv)):
        return ("Not run: another question of this turn already waits on him, and he gets one at a time. End your turn, and call this again after his answer.")
    sources = outside.marks(turn.guard)
    try:
        asked = questions.ask(turn.conv, card(connection, tool, arguments, secret, outside.because(sources) if sources else "", doors.room(turn.conv)), turn=turn.key or None, origin=turn.origin, persona=turn.persona, paired=True)
    except ValueError as error:
        return (f"Not run, and he cannot be asked about it: {error}. Send less at once, or tell him he can set this tool to Always allow "
                "under Connections.")
    store.add_call(asked["id"], connection["id"], tool["tool"], digest_now)
    return (f"Not run yet: {questions.tool_text(asked)} When he says yes, call this tool again with exactly the same arguments, once. "
            "With any other arguments he is asked again. When he says no, do not call it. He answers this card on his phone, in the web app or in "
            "Telegram; a yes said at the desk does not count.")


def settled(question):
    """He answered: Always counts from here on."""
    if question.get("state") == "answered" and always(question) and store.allow_as_asked(question["id"]):
        servers.changed_now()


def terms(connection):
    """What his yes to a connection covers."""
    return servers.command_print([connection["kind"], connection["address"], connection["auth"], connection["header"]])


def shown_whole(connection):
    """What a connection reaches or runs, with nothing left out: a command as its words, or as JSON when those would not tell it apart."""
    if connection["kind"] != store.STDIO:
        return connection["address"]
    command = connection["command"]
    if all(part and " " not in part and store.plain(part, len(part)) == part for part in command):
        return " ".join(command)
    return written(command)


def propose(connection, why="", turn=None):
    """Puts a connection in front of him that is not used until he says yes. A turn that proposed it carries the card.
    Raises ValueError when it does not fit on one."""
    program = connection["kind"] == store.STDIO
    shown_as = shown_whole(connection)
    fields = [{"label": CARD["name"], "value": connection["name"]}]
    if simple(shown_as, questions.FIELD_VALUE_CHARS):
        fields.append({"label": CARD["program"] if program else CARD["address"], "value": shown_as})
        body = why
    else:
        body = shown_as
    block = deliver.choice(
        f"connection-{connection['id']}", CARD["add_header"], (CARD["add_program"] if program else CARD["add"]).format(name=connection["name"]),
        [CARD["add_yes"], CARD["add_no"]],
        {"kind": "connection", "connection": connection["id"], "print": terms(connection),
         "decisions": ["add", "leave"]},
        approval={"fields": fields, "body": body, "approve": 1}, paired=True)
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
    with store.changing:
        return _decided(question)


def _decided(question):
    action = question["action"]
    connection = store.get(action.get("connection"))
    if connection is None or connection["question"] != question["id"]:
        raise questions.Refused(CARD["gone"])
    if questions.decision(question) != "add":
        servers.drop(connection["id"])
        keyring.drop(connection["id"])
        store.remove(connection["id"])
        servers.changed_now()
        return CARD["left"]
    if action.get("print") != terms(connection):
        raise questions.Refused(CARD["other"])
    store.change(connection["id"], approved=servers.command_print(connection.get("command") or connection["address"]), question="", enabled=1, problem="", checked=None)
    servers.changed_now()
    threading.Thread(target=servers.check, args=(connection["id"], 30), daemon=True).start()
    return CARD["added"].format(name=connection["name"])
