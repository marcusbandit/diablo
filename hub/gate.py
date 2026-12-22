"""The one place that lets a tool of the hub do something, or asks him first.

Every tool says what a call of it does (Tool.does in hub/part.py). Looking something up and changing what is his
run as they always did. Speaking to somebody else, spending money, publishing and signing in wait for his yes on a
card that shows all of it, unless he said Always to exactly that tool and that one it reaches. Money has no Always.

His yes is bound to the call: the tool, every argument and everything the card showed, but for a command's description,
which only words the question. It is good for an hour after he gave it, and for one run. Any other arguments, or a card
that would read differently by now, ask him again. Such a call runs in the hub itself, also when a session made it
(toolcall.run), so nothing beside the hub can spend a yes or give one back.

A turn that read text from outside is held closer (hub/outside.py): a change waits for his yes too, unless his own words
ask for it, and the card says where the text came from. What goes out with a key, a card number or a code in it is asked
about whatever he said Always to.

Every question says what is about to happen, to what and where (asked()), never a bare "Do this?".
"""

import hashlib
import json
import logging
import re
import struct
import time
from dataclasses import dataclass

from . import db, fleet, lockguard, outside, permissions, questions, reading, rules, shellread, standing
from .part import ACT, DOES, MONEY, PUBLISH, READ, SIGN_IN, SPEAK, Tool

logger = logging.getLogger(__name__)

ASKED = (SPEAK, MONEY, PUBLISH, SIGN_IN)
PAIRED = (MONEY, PUBLISH, SIGN_IN)
GOOD_S = 3600
KEEP_S = 7 * 24 * 3600
FIELDS_MOST = questions.FIELDS_MAX - 2
LONG = ("text", "body", "message", "content", "command")
UNSEEN = re.compile(r"[\x00-\x1f\x7f-\xa0\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u206f\u2800\u3000\u3164\ufe00-\ufe0f\ufeff\uffa0"
                    r"\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
WORDS = {
    ACT: {"yes": "Do it", "no": "Don't do it"},
    SPEAK: {"yes": "Send it", "no": "Don't send"},
    MONEY: {"yes": "Pay", "no": "Don't pay"},
    PUBLISH: {"yes": "Publish it", "no": "Don't publish"},
    SIGN_IN: {"yes": "Sign in", "no": "Don't sign in"},
}
ASKS = {
    ACT: "Shall I {doing}{details}?",
    SPEAK: "Shall I send this with {what}{details}?",
    MONEY: "Shall I spend money with {what}{details}?",
    PUBLISH: "Shall I publish this with {what}{details}?",
    SIGN_IN: "Shall I sign in with {what}{details}?",
}
ASKS_TO = {
    ACT: "Shall I {doing} for {to}?",
    SPEAK: "Shall I send this to {to} with {what}?",
    MONEY: "Shall I pay {to} with {what}?",
    PUBLISH: "Shall I publish this on {to} with {what}?",
    SIGN_IN: "Shall I sign in to {to} with {what}?",
}
OWN_ASKS = "Shall I {what}{details}?"
OWN_ASKS_TO = "Shall I {what} for {to}?"
SHELL_ASKS = "Shall I {said} on {where}?"
SHELL_ASKS_THERE = "Shall I {said}?"
COMMAND_ASKS = 'Shall I run the command "{command}" on {where}?'
FILE_ASKS = {"Write": "Shall I write the file {path} on {where}?", "Edit": "Shall I edit the file {path} on {where}?",
             "MultiEdit": "Shall I edit the file {path} on {where}?", "NotebookEdit": "Shall I edit the notebook {path} on {where}?"}
PAGE_ASKS = "Shall I open the web page {address}?"
NAMED_ASKS = "Shall I use the tool called {name}?"
SPEAKERS = {"i", "we", "let", "lets"}
USE = "use {what}"
DETAILS = ", with {pairs}"
AND = " and "
UNDESCRIBED = ("say in its description what this command does, to what and where, in a few plain words such as \"Uninstall Blender and Steam\", "
               "and call it again: he is never asked a bare question")
SAID_CHARS = 160
COMMAND_SAID = 100
PATH_SAID = 120
VALUE_SAID = 60
PAIRS_MOST = 2


class NotDone(Exception):
    """What a tool raises when it did nothing at all: his yes stays good for another try. Its card raises it when there is
    nothing to ask him about. A tool that may have done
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
        return not tool.asks and does(tool, arguments) in ASKED
    except Exception:
        return True


def strict(tool, kind):
    """Whether he wants to be asked about a change that needs no yes by itself (hub/permissions.py)."""
    return kind == ACT and permissions.asks(tool)


def waits(tool, arguments, guard):
    """Whether this call has to go by clear(): it speaks, pays, publishes or signs in, or it changes something in a turn that
    read text from outside."""
    if asks(tool, arguments):
        return True
    try:
        kind = does(tool, arguments)
        if strict(tool, kind):
            return True
        return bool(outside.marks(guard)) and kind != READ and not (tool.asks and kind in ASKED)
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
    if len(lines) > FIELDS_MOST or len({label.lower() for label in labels.values()} - {outside.HOLDS.lower(), outside.WHY.lower()}) < len(labels):
        lines, rest = [], arguments
    fields = [{"label": labels[name], "value": texts[name]} for name in lines]
    if len(rest) == 1 and next(iter(rest)) in LONG and isinstance(next(iter(rest.values())), str) and next(iter(rest.values())).strip():
        return fields, spelled(next(iter(rest.values())))
    return fields, spelled(json.dumps(rest, indent=1, ensure_ascii=False)) if rest else ""


def here():
    """The machine the hub and its sessions run on."""
    return sorted(fleet.LOCAL)[0] if fleet.LOCAL else "this machine"


def machines(tool, arguments):
    """Where a shell call runs: the machines its ssh reaches, and this one when anything runs here."""
    command = str(arguments.get("command") or "")
    if tool.shell == "host":
        return [str(arguments.get("host") or "").strip() or here()]
    try:
        hosts = [each.host for each in shellread.read(command)]
    except Exception:
        hosts = re.findall(r"\bssh\s+(?:-\w+\s+)*(?:[\w.-]+@)?([\w.:-]+)", command) or [""]
    return list(dict.fromkeys(box(host) or here() for host in hosts or [""]))


def box(host):
    """A machine as a question names it: its short name, or its whole address when it is one."""
    host = str(host or "").rpartition("@")[2]
    return host if re.fullmatch(r"[\d.]+|.*:.*", host) else host.split(".")[0]


def said_by(text):
    """What a call says it does in its own description, as the middle of a question, or nothing when it does not say."""
    text = " ".join(str(text or "").split()).rstrip(" .!?;:,")
    first, _, rest = text.partition(" ")
    if first.replace("\u2019", "'").lower().split("'")[0] in SPEAKERS:
        return ""
    if first[:1].isupper() and first[1:] == first[1:].lower():
        text = " ".join(filter(None, (first.lower(), rest)))
    return text if len(text) <= SAID_CHARS and questions.describes(text) else ""


def named_as(tool):
    """A tool's name as the question says it."""
    if tool.name.startswith("mcp__"):
        server, _, short = tool.name.removeprefix("mcp__").rpartition("__")
        server, short = ("T3", short.removeprefix("t3_")) if server.startswith("t3-") else (server.removeprefix("claude_ai_"), short)
        return f"{short.replace('_', ' ')} in {server.replace('_', ' ')}".strip()
    words = tool.name.replace("_", " ")
    return words if not tool.label or tool.label.lower() in words.lower() else f"{words} ({tool.label})"


def details(arguments):
    """The first few short arguments of a call, as the end of a question."""
    pairs = [f"{name.replace('_', ' ')} {value}" for name, value in arguments.items()
             if name not in LONG and isinstance(value, (str, int, float)) and not isinstance(value, bool) and simple(str(value), VALUE_SAID)][:PAIRS_MOST]
    return DETAILS.format(pairs=AND.join(pairs)) if pairs else ""


def asked(tool, arguments, kind, named):
    """The question about one call: one sentence that says what is about to happen, to what and where, never a bare "Do this?"."""
    if shell_act(tool, kind):
        where = machines(tool, arguments)
        said = said_by(arguments.get("description"))
        if said:
            left = [box for box in where if not re.search(rf"\b{re.escape(box)}\b", said, re.I)]
            return (SHELL_ASKS if left else SHELL_ASKS_THERE).format(said=said, where=AND.join(left))
        command = str(arguments.get("command") or "").strip()
        if "\n" in command or len(command) > COMMAND_SAID or not simple(command, COMMAND_SAID):
            raise NotDone(UNDESCRIBED)
        return COMMAND_ASKS.format(command=command, where=AND.join(where))
    path = str(arguments.get("file_path") or arguments.get("notebook_path") or "")
    if kind == ACT and tool.name in FILE_ASKS and simple(path, PATH_SAID):
        return FILE_ASKS[tool.name].format(path=path, where=here())
    address = str(arguments.get("url") or "")
    if kind == ACT and tool.name == "WebFetch" and simple(address, PATH_SAID):
        return PAGE_ASKS.format(address=address)
    what = named_as(tool)
    if tool.name.startswith("mcp__"):
        return (OWN_ASKS_TO if named else OWN_ASKS).format(what=what, to=named, details=details(arguments))
    if named:
        return ASKS_TO[kind].format(doing=USE.format(what=what), what=what, to=named)
    return ASKS[kind].format(doing=USE.format(what=what), what=what, details=details(arguments))


def sure(question, tool):
    """A question the gate made, or one that names the tool when the made one says too little to pass questions.describes."""
    return question if questions.describes(question) else NAMED_ASKS.format(name=tool.name)


def card(tool, arguments, kind):
    """The question about one call, as questions.ask takes it."""
    words, to = WORDS[kind], reaches(tool, arguments)
    named = to if simple(to, standing.NAME_CHARS) else ""
    secret = "" if kind == ACT else outside.carries(arguments)
    fields, body = laid_out(bound(tool, kind, arguments, {})[0])
    own = tool.card_of(arguments) if tool.card else {}
    if not (own.get("fields") or own.get("body") if own else fields or body):
        own = dict(own, fields=[{"label": "Tool", "value": tool.name}])
    approval = {"fields": [{"label": spelled(each["label"]), "value": spelled(each["value"])} for each in own.get("fields", fields)],
                "body": spelled(own.get("body", "" if own else body)), "approve": 1,
                **({"page": own["page"]} if own.get("page") else {})}
    if secret:
        approval["fields"].append({"label": outside.HOLDS, "value": secret[:1].upper() + secret[1:]})
    if named and kind not in (ACT, MONEY) and not secret:
        approval.update(kind=kind, target=tool.name, detail=named, name=named)
    question = spelled(own.get("question") or "")
    return {
        "header": spelled(own.get("header") or tool.label[:1].upper() + tool.label[1:]),
        "question": question if questions.describes(question) else sure(spelled(asked(tool, arguments, kind, named))[:questions.QUESTION_CHARS], tool),
        "options": [{"label": own.get("yes") or words["yes"]}, {"label": own.get("no") or words["no"]}],
        "allow_text": True,
        "approval": approval,
        **({"money": True} if kind == MONEY else {}),
    }


def shell_act(tool, kind):
    return kind == ACT and bool(tool.shell or tool.name == "Bash")


def bound(tool, kind, arguments, shown):
    """What his yes is bound to. A command's description only words its question: the yes holds for the command itself, as the card shows it."""
    if not shell_act(tool, kind):
        return arguments, shown
    return {name: value for name, value in arguments.items() if name != "description"}, dict(shown, question="")


def digest(tool, arguments, shown):
    """Names one call: the tool, every argument and what the card about it says."""
    return hashlib.sha256(json.dumps([tool.name, arguments, shown], sort_keys=True).encode()).hexdigest()


def clear(tool, arguments, ctx):
    """The verdict on one call, and the question to him when it needs one. It uses up the yes it finds."""
    try:
        if not waits(tool, arguments, ctx.guard):
            return Verdict(True)
        kind, sources = does(tool, arguments), outside.marks(ctx.guard)
        always = strict(tool, kind)
        if kind == ACT and not always and tool.locked_for(arguments):
            return Verdict(True)
        shown = card(tool, arguments, kind)
        mark = digest(tool, *bound(tool, kind, arguments, shown))
    except NotDone as why:
        return Verdict(False, said=f"Not run: {why}")
    except Exception as error:
        logger.exception("the gate cannot tell what %s would do", tool.name)
        return Verdict(False, said=f"Not run: the hub cannot tell what this call would do ({type(error).__name__}: {error}).")
    yes = said_yes(mark, ctx)
    if yes:
        return Verdict(True, yes=yes)
    if kind == ACT and not always:
        if outside.covers(ctx.guard, outside.told(f"{tool.label} ({tool.name})", bound(tool, kind, arguments, {})[0]), sources):
            rules.log("outside", "his words", tool.name, "", "gate", ctx.guard)
            return Verdict(True)
        if tool.unasked:
            rules.log("outside", "left", tool.name, "", "gate", ctx.guard)
            return Verdict(False, said=f"Not done: he did not ask for this, and this turn read text from {' and '.join(sources)}. Leave it, and do not ask him about it.")
        rules.log("outside", "asked", tool.name, "", "gate", ctx.guard)
    if sources:
        shown["approval"]["fields"].append({"label": outside.WHY, "value": outside.because(sources)})
    return ask(tool, kind, shown, mark, ctx)


LABELS = {"Bash": "a command", "Write": "a file", "Edit": "a file", "MultiEdit": "a file", "NotebookEdit": "a file", "WebFetch": "a web page"}


def check(name, arguments, ctx, cwd=""):
    """clear() for a tool that is not the hub's own: the CLI's, T3's or one of a claude.ai connector (hub/outside.py)."""
    kind, _ = outside.of_call(name, arguments, cwd)
    label = LABELS.get(name) or name.removeprefix("mcp__").replace("__", " ").replace("_", " ").strip()
    if name == "Bash":
        said = " ".join(str(arguments.get("description") or "").split())
        arguments = {"command": str(arguments.get("command") or ""), **({"description": said} if said else {}), **({"folder": cwd} if cwd else {})}
    return clear(Tool(name=name, run="", label=label, private=False, locked=False, loaded=0, does=kind), arguments, ctx)


def said_of(name, arguments, ctx, cwd=""):
    """What the brain hears of a call in a session that may not run, or nothing when it may."""
    from . import tools

    own = tools.BY_NAME.get(name)
    verdict = clear(own, arguments, ctx) if own else check(name, arguments, ctx, cwd)
    return "" if verdict.run else verdict.said or "refused"


def said_yes(mark, ctx):
    """The question he said yes to exactly this call on, which no run has had yet, or nothing. Asking uses it up."""
    with db.read() as conn:
        rows = conn.execute("SELECT question FROM gate_calls WHERE digest = ? AND used IS NULL ORDER BY created DESC", (mark,)).fetchall()
    for row in rows:
        question = questions.get(row["question"]) or {}
        if not questions.counts_for(question, ctx.conv, ctx.persona):
            continue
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
        return Verdict(False, said=f"Not run, and he cannot be asked about it: {error}." + ("" if str(error) == questions.BARE else " Send less at once."))
    if questions.answered_by_rule(asked):
        return Verdict(True)
    with db.write() as conn:
        conn.execute("DELETE FROM gate_calls WHERE created < ?", (time.time() - KEEP_S,))
        conn.execute("INSERT INTO gate_calls (question, digest, created) VALUES (?, ?, ?)", (asked["id"], mark, time.time()))
    where = " He answers this card on a device of his or in Telegram; a yes said at the desk does not count." if kind in PAIRED else ""
    return Verdict(False, said=f"Not run yet: {questions.tool_text(asked)} When he says yes, call {tool.name} again with exactly the same arguments, once. "
                               f"With any other arguments he is asked again. When he says no, do not call it.{where}")


__all__ = ["ACT", "MONEY", "PUBLISH", "READ", "SIGN_IN", "SPEAK", "NotDone", "Verdict", "clear"]
