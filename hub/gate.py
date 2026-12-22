"""The one place that lets a tool of the hub do something, or asks him first.

Every tool says what a call of it does (Tool.does in hub/part.py). Looking something up and changing what is his
run as they always did. Speaking to somebody else, spending money, publishing and signing in wait for his yes on a
card that shows all of it, unless he said Always to exactly that tool and that one it reaches. Money has no Always.

His yes is bound to the call: the tool, every argument and everything the card showed. It is good for an hour after he
gave it, and for one run. Any other arguments, or a card that would read differently by now, ask him again. Such a call
runs in the hub itself, also when a session made it (toolcall.run), so nothing beside the hub can spend a yes or give
one back.

A turn that read text from outside is held closer (hub/outside.py): a change waits for his yes too, unless his own words
ask for it, and the card says where the text came from. What goes out with a key, a card number or a code in it is asked
about whatever he said Always to.
"""

import hashlib
import json
import logging
import re
import struct
import time
from dataclasses import dataclass

from . import db, lockguard, mailcode, outside, permissions, questions, reading, rules, sensitive, standing
from .part import ACT, DOES, MONEY, PUBLISH, READ, SIGN_IN, SPEAK, Tool

logger = logging.getLogger(__name__)

ASKED = (SPEAK, MONEY, PUBLISH, SIGN_IN)
PAIRED = (MONEY, PUBLISH, SIGN_IN)
GOOD_S = 3600
KEEP_S = 7 * 24 * 3600
FIELDS_MOST = questions.FIELDS_MAX - 2
LONG = ("text", "body", "message", "content", "command")
HOLDS, WHY = "Holds", "Why"
UNSEEN = re.compile(r"[\x00-\x1f\x7f-\xa0\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u206f\u2800\u3000\u3164\ufe00-\ufe0f\ufeff\uffa0"
                    r"\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
WORDS = {
    ACT: {"to": "Do this with {to}?", "question": "Do this?", "yes": "Do it", "no": "Don't"},
    SPEAK: {"to": "Send this to {to}?", "question": "Send this?", "yes": "Send it", "no": "Don't send"},
    MONEY: {"to": "Pay {to}?", "question": "Pay for this?", "yes": "Pay", "no": "Don't pay"},
    PUBLISH: {"to": "Publish this on {to}?", "question": "Publish this?", "yes": "Publish it", "no": "Don't publish"},
    SIGN_IN: {"to": "Sign in to {to}?", "question": "Sign in?", "yes": "Sign in", "no": "Don't sign in"},
}


class NotDone(Exception):
    """What a tool raises when it did nothing at all: his yes stays good for another try. A tool that may have done
    it all the same answers in text instead, and the yes is spent."""


@dataclass(frozen=True)
class Verdict:
    """Whether the call may run, the question whose yes lets it, and else what the brain hears."""

    run: bool
    yes: str = ""
    said: str = ""


def does(tool, arguments):
    """What this call does. A tool that has not said so counts as one that changes something."""
    kind = tool.does(arguments) if callable(tool.does) else tool.does
    if tool.shell and kind == ACT and reading.looks(str(arguments.get("command") or "")):
        return READ
    if kind and kind not in DOES:
        raise ValueError(f"{tool.name} says it does {kind!r}, which is none of {', '.join(DOES)}")
    return kind or ACT


def asks(tool, arguments):
    """Whether this call waits for his yes here. A tool that asks him by itself does not, and one that cannot say what it does, does."""
    try:
        kind = does(tool, arguments)
        return not tool.asks and (kind in ASKED or kind != READ and permissions.asks(tool))
    except Exception:
        return True


def waits(tool, arguments, guard):
    """Whether this call has to go by clear(): it speaks, pays, publishes or signs in, or it changes something in a turn that
    read text from outside."""
    if asks(tool, arguments):
        return True
    if tool.asks or not outside.marks(guard):
        return False
    try:
        return does(tool, arguments) != READ
    except Exception:
        return True


def reaches(tool, arguments):
    """Whom or what the call reaches, or nothing when the tool does not say."""
    found = tool.to(arguments) if callable(tool.to) else arguments.get(tool.to) if tool.to else ""
    return found.strip() if isinstance(found, str) else ""


def spelled(text):
    """A text with every sign that could not be seen, or would turn the text around it, written out."""
    def out(found):
        if found[0] in "\n ":
            return found[0]
        units = found[0].encode("utf-16-be")
        return "".join(f"\\u{unit:04x}" for unit in struct.unpack(">" + "H" * (len(units) // 2), units))
    return UNSEEN.sub(out, text)


def simple(text, limit):
    """Whether a text can be a line on a card just as it is."""
    return 0 < len(text) <= limit and " ".join(UNSEEN.sub(" ", text).split()) == text


def laid_out(arguments):
    """All of the arguments as the lines and the body of a card, with nothing left out."""
    texts = {name: value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) for name, value in arguments.items()}
    labels = {name: name.replace("_", " ").strip().capitalize() for name in texts}
    lines = [name for name, text in texts.items() if simple(labels[name], questions.FIELD_LABEL_CHARS) and simple(text, questions.FIELD_VALUE_CHARS)]
    rest = {name: value for name, value in arguments.items() if name not in lines}
    if len(lines) > FIELDS_MOST or len({label.lower() for label in labels.values()} - {HOLDS.lower(), WHY.lower()}) < len(labels):
        lines, rest = [], arguments
    fields = [{"label": labels[name], "value": texts[name]} for name in lines]
    if len(rest) == 1 and next(iter(rest)) in LONG and isinstance(next(iter(rest.values())), str) and next(iter(rest.values())).strip():
        return fields, spelled(next(iter(rest.values())))
    return fields, spelled(json.dumps(rest, indent=1, ensure_ascii=False)) if rest else ""


def carries(arguments):
    """What secret-looking thing would go out with this call, or nothing."""
    texts = [value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) for value in arguments.values()]
    return sensitive.problem("\n".join(texts)) or ("a login code" if any(mailcode.code("", text) for text in texts) else "")


def card(tool, arguments, kind):
    """The question about one call, as questions.ask takes it."""
    words, to = WORDS[kind], reaches(tool, arguments)
    named = to if simple(to, standing.NAME_CHARS) else ""
    secret = "" if kind == ACT else carries(arguments)
    fields, body = laid_out(arguments)
    own = tool.card_of(arguments) if tool.card else {}
    if not (own.get("fields") or own.get("body") if own else fields or body):
        own = dict(own, fields=[{"label": "Tool", "value": tool.name}])
    approval = {"fields": [{"label": spelled(each["label"]), "value": spelled(each["value"])} for each in own.get("fields", fields)],
                "body": spelled(own.get("body", "" if own else body)), "approve": 1}
    if secret:
        approval["fields"].append({"label": HOLDS, "value": secret[:1].upper() + secret[1:]})
    if named and kind not in (ACT, MONEY) and not secret:
        approval.update(kind=kind, target=tool.name, detail=named, name=named)
    return {
        "header": spelled(own.get("header") or tool.label[:1].upper() + tool.label[1:]),
        "question": spelled(own.get("question") or "") or (words["to"].format(to=named) if named else words["question"]),
        "options": [{"label": words["yes"]}, {"label": words["no"]}],
        "allow_text": True,
        "approval": approval,
    }


def noted(arguments, guard):
    """What the hub adds to a card the brain wrote itself (questions.ask): where the turn's text came from, and what secret-looking
    thing would go out, which no Always covers."""
    approval = arguments.get("approval")
    if isinstance(approval, str):
        try:
            approval = json.loads(approval)
        except ValueError:
            approval = None
    if not isinstance(approval, dict):
        return {}
    texts = {"body": approval.get("body"), "fields": [each.get("value") for each in approval.get("fields") or [] if isinstance(each, dict)]}
    secret, sources = carries({name: text for name, text in texts.items() if text}), outside.marks(guard)
    notes = [{"label": HOLDS, "value": secret[:1].upper() + secret[1:]}] if secret else []
    if sources:
        notes.append({"label": WHY, "value": outside.because(sources)[:questions.FIELD_VALUE_CHARS]})
    return {"notes": notes, "once": bool(secret)}


def digest(tool, arguments, shown):
    """Names one call: the tool, every argument and what the card about it says."""
    return hashlib.sha256(json.dumps([tool.name, arguments, shown], sort_keys=True).encode()).hexdigest()


def clear(tool, arguments, ctx):
    """The verdict on one call, and the question to him when it needs one. It uses up the yes it finds."""
    try:
        if not waits(tool, arguments, ctx.guard):
            return Verdict(True)
        kind, sources = does(tool, arguments), outside.marks(ctx.guard)
        strict = kind == ACT and permissions.asks(tool)
        if kind == ACT and not strict and tool.locked_for(arguments):
            return Verdict(True)
        shown = card(tool, arguments, kind)
        mark = digest(tool, arguments, shown)
    except Exception as error:
        logger.exception("the gate cannot tell what %s would do", tool.name)
        return Verdict(False, said=f"Not run: the hub cannot tell what this call would do ({type(error).__name__}: {error}).")
    yes = said_yes(mark)
    if yes:
        return Verdict(True, yes=yes)
    if kind == ACT and not strict:
        if outside.covers(ctx.guard, f"{tool.label} ({tool.name}): {json.dumps(arguments, ensure_ascii=False)}", sources):
            rules.log("outside", "his words", tool.name, "", "gate", ctx.guard)
            return Verdict(True)
        if tool.unasked:
            rules.log("outside", "left", tool.name, "", "gate", ctx.guard)
            return Verdict(False, said=f"Not done: he did not ask for this, and this turn read text from {' and '.join(sources)}. Leave it, and do not ask him about it.")
        rules.log("outside", "asked", tool.name, "", "gate", ctx.guard)
    if sources:
        shown["approval"]["fields"].append({"label": WHY, "value": outside.because(sources)[:questions.FIELD_VALUE_CHARS]})
    return ask(tool, kind, shown, mark, ctx)


LABELS = {"Bash": "a command", "Write": "a file", "Edit": "a file", "MultiEdit": "a file", "NotebookEdit": "a file", "WebFetch": "a web page"}


def check(name, arguments, ctx):
    """clear() for a tool that is not the hub's own: the CLI's, T3's or one of a claude.ai connector (hub/outside.py)."""
    kind, _ = outside.of_call(name, arguments)
    label = LABELS.get(name) or name.removeprefix("mcp__").replace("__", " ").replace("_", " ").strip()
    if name == "Bash":
        arguments = {"command": str(arguments.get("command") or "")}
    return clear(Tool(name=name, run="", label=label, private=False, locked=False, loaded=0, does=kind), arguments, ctx)


def said_yes(mark):
    """The question he said yes to exactly this call on, which no run has had yet, or nothing. Asking uses it up."""
    with db.read() as conn:
        rows = conn.execute("SELECT question FROM gate_calls WHERE digest = ? AND used IS NULL ORDER BY created DESC LIMIT 5", (mark,)).fetchall()
    for row in rows:
        question = questions.get(row["question"]) or {}
        answer = question.get("answer") or {}
        yes = (question.get("approval") or {}).get("approve")
        if question.get("state") == "answered" and answer.get("choices") == [yes] and not answer.get("text") and stands(question) and time.time() - float(answer.get("at") or 0) <= GOOD_S:
            return question["id"] if use(question["id"]) else ""
    return ""


def stands(question):
    """Whether the yes still holds: an Always he took back since holds for nothing, this call included."""
    approval = question["approval"]
    return not question["answer"].get("always") or standing.match(approval["kind"], approval["target"], approval.get("detail") or "") is not None


def use(question_id):
    with db.write() as conn:
        return conn.execute("UPDATE gate_calls SET used = ? WHERE question = ? AND used IS NULL", (time.time(), question_id)).rowcount == 1


def give_back(question_id):
    with db.write() as conn:
        conn.execute("UPDATE gate_calls SET used = NULL WHERE question = ?", (question_id,))


def ask(tool, kind, shown, mark, ctx):
    """Asks him about one call, or takes his Always for it."""
    turn = ctx.turn or questions.turns.get(ctx.conv)
    waiting = [question for question in questions.pending(ctx.conv) if turn and question.get("turn") == turn]
    if waiting:
        return Verdict(False, said="Not run: another question of this turn already waits on him, and he gets one at a time. End your turn, and call this again after his answer.")
    try:
        asked = questions.ask(ctx.conv, shown, turn=ctx.turn or None, origin=str(lockguard.armed(ctx.guard).get("origin") or ""),
                              persona=ctx.persona, kinds=standing.CALLS, paired=kind in PAIRED, gate=tool.name)
    except ValueError as error:
        return Verdict(False, said=f"Not run, and he cannot be asked about it: {error}. Send less at once.")
    if questions.answered_by_rule(asked):
        return Verdict(True)
    with db.write() as conn:
        conn.execute("DELETE FROM gate_calls WHERE created < ?", (time.time() - KEEP_S,))
        conn.execute("INSERT INTO gate_calls (question, digest, created) VALUES (?, ?, ?)", (asked["id"], mark, time.time()))
    where = " He answers this card on a device of his or in Telegram; a yes said at the desk does not count." if kind in PAIRED else ""
    return Verdict(False, said=f"Not run yet: {questions.tool_text(asked)} When he says yes, call {tool.name} again with exactly the same arguments, once. "
                               f"With any other arguments he is asked again. When he says no, do not call it.{where}")


__all__ = ["ACT", "MONEY", "PUBLISH", "READ", "SIGN_IN", "SPEAK", "NotDone", "Verdict", "clear"]
