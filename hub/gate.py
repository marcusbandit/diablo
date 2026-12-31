"""The one place that lets a tool of the hub do something, or asks him first.

Every tool says what a call of it does (Tool.does in hub/part.py). Looking something up and changing what is his
run as they always did. Speaking to somebody else, spending money, publishing and signing in wait for his yes on a
card that shows all of it, unless he said Always to exactly that tool and that one it reaches. Money has no Always.

His yes is bound to the call: the tool, every argument and everything the card showed, but for a command's description,
which only words the question. It is good for an hour after he gave it, and for one run. Any other arguments, or a card
that would read differently by now, ask him again. Such a call runs in the hub itself, also when a session made it
(toolcall.run), so nothing beside the hub can spend a yes or give one back.

A turn that read text from outside is held closer (hub/outside.py): a change waits for his yes too, unless it is an ordinary
step of the job he ordered (hub/jobs.py) or his own words ask for it, and the card says where the text came from. His yes to
a card is his yes to its job as well: the steps after it in the same window are ordinary. A yes with words around it that
limit nothing counts (only_yes), and asking again about a call whose card still waits never puts a new card in its place. What goes out with a key, a card number or a code in it is asked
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

from . import db, fleet, jobs, lockguard, outside, permissions, plainyes, questions, reading, rules, shellread, standing
from .part import ACT, DOES, MONEY, PUBLISH, READ, SIGN_IN, SPEAK, Tool

logger = logging.getLogger(__name__)

ASKED = (SPEAK, MONEY, PUBLISH, SIGN_IN)
PAIRED = (MONEY, PUBLISH, SIGN_IN)
GOOD_S = 3600
KEEP_S = 7 * 24 * 3600
FIELDS_MOST = questions.FIELDS_MAX - 2
LONGEST = ("text", "body", "message", "content", "command")
UNSEEN = re.compile(r"[\x00-\x1f\x7f-\xa0\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u206f\u2800\u3000\u3164\ufe00-\ufe0f\ufeff\uffa0"
                    r"\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
SHELL_ASKS = "Shall I {said} on {where}?"
SHELL_ASKS_THERE = "Shall I {said}?"
FILE_ASKS = {"Write": ("Shall I write the file {name} on {where}?", "write {name}"), "Edit": ("Shall I change the file {name} on {where}?", "change {name}"),
             "MultiEdit": ("Shall I change the file {name} on {where}?", "change {name}"), "NotebookEdit": ("Shall I change the notebook {name} on {where}?", "change {name}")}
A_FILE = {"Write": ("Shall I write a file on {where}?", "write the file"), "Edit": ("Shall I change a file on {where}?", "change the file"),
          "MultiEdit": ("Shall I change a file on {where}?", "change the file"), "NotebookEdit": ("Shall I change a notebook on {where}?", "change the notebook")}
PAGE_ASKS = ("Shall I open a page on {host}?", "open the page on {host}")
YES, NO = "Yes, {doing}", "No, don't {doing}"
SPEAKERS = {"i", "we", "let", "lets"}
AND = " and "
UNDESCRIBED = ("say in its description what this command does for him, in a few everyday words such as \"Play your Liked Songs in Spotify\", "
               "and call it again: he is asked in those words, and the command is only shown beside them")
TECHNICAL = ("its description reads like a command ({what}): say in everyday words what it does for him, such as \"Play your Liked Songs in Spotify\", "
             "and call it again")
LONG = ("its description is too long to name his options: say what it does for him in at most {most} characters, such as \"Play your Liked Songs in Spotify\", "
        "and call it again")
WORDLESS = ("he has to be asked about this first, and only you can say it in his words. Call plain_question with this tool's name, exactly these arguments, "
            "a question about what will happen for him in everyday words, such as \"Should I add a reminder to call the dentist at nine?\", and two options that "
            "each say what choosing it does, such as \"Yes, add the reminder\" and \"No, I will do it myself\". Then call this tool again with the same arguments")
UNNAMED = ("the question has to name whom or what this reaches, {to}, as it stands in the arguments. Call plain_question again with it in the question, "
           "then call this tool again")
# The brain's words last as long as a card about them may still be answered and its yes used.
WORDS_GOOD_S = KEEP_S
SAID_CHARS = 160
NAME_SAID = 40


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
    his: bool = False  # it runs on his own words or his yes, not only because it reads or moves the focus in a turn that read outside text
    job: bool = False  # it runs only as an ordinary step of his job: what it opens is no site of the job


def does(tool, arguments):
    """What this call does. A tool that has not said so counts as one that changes something."""
    kind = tool.does(arguments) if callable(tool.does) else tool.does
    if tool.shell and kind == ACT and reading.harmless(str(arguments.get("command") or "")):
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
        return bool(outside.marks(guard)) and kind != READ and not (kind == ACT and (tool.calm or jobs.calm(tool.job, arguments))) and not (tool.asks and kind in ASKED)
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
    if len(rest) == 1 and next(iter(rest)) in LONGEST and isinstance(next(iter(rest.values())), str) and next(iter(rest.values())).strip():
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


def doing_most():
    """How long what a call does may be, so that both options still fit on a button."""
    return questions.LABEL_CHARS - len(NO.format(doing=""))


def options(doing):
    """The two options about one action, each naming it."""
    return YES.format(doing=doing), NO.format(doing=doing)


def worded(tool, arguments):
    """The words the brain gave for exactly this call with plain_question, or nothing."""
    with db.read() as conn:
        row = conn.execute("SELECT question, yes, no FROM gate_words WHERE digest = ? AND created > ?",
                           (said_digest(tool.name, arguments), time.time() - WORDS_GOOD_S)).fetchone()
    return {"question": row["question"], "yes": row["yes"], "no": row["no"]} if row else {}


def said_digest(name, arguments):
    """Names one call by its tool and arguments, as the brain calls it and as the gate sees it: a hub tool by its own name,
    not the one a session calls it by, and a command by the command alone."""
    from . import tools

    own = tools.plain(name)
    name = own if own in tools.BY_NAME else str(name or "")
    arguments = arguments or {}
    if name == "Bash":
        arguments = {"command": str(arguments.get("command") or "")}
    return hashlib.sha256(json.dumps([name, arguments], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def asked(tool, arguments, kind):
    """The question about one call and its two options, in everyday words about what happens for him: (question, yes, no).
    Raises NotDone, with what to write, when only the brain can say it so."""
    if shell_act(tool, kind):
        where = machines(tool, arguments)
        said = said_by(arguments.get("description"))
        if not said:
            raise NotDone(UNDESCRIBED)
        what = questions.technical(said)
        if what:
            raise NotDone(TECHNICAL.format(what=what))
        if len(said) > doing_most():
            raise NotDone(LONG.format(most=doing_most()))
        left = [box for box in where if not re.search(rf"\b{re.escape(box)}\b", said, re.I)]
        return ((SHELL_ASKS if left else SHELL_ASKS_THERE).format(said=said, where=AND.join(left)), *options(said))
    path = str(arguments.get("file_path") or arguments.get("notebook_path") or "")
    if kind == ACT and tool.name in FILE_ASKS:
        name = path.rstrip("/").rpartition("/")[2]
        question, doing = FILE_ASKS[tool.name] if simple(name, NAME_SAID) and not questions.technical(name) else A_FILE[tool.name]
        return (question.format(name=name, where=here()), *options(doing.format(name=name)))
    host = box_of(arguments.get("url")) if tool.name == "WebFetch" else ""
    if kind == ACT and host:
        return (PAGE_ASKS[0].format(host=host), *options(PAGE_ASKS[1].format(host=host)))
    raise NotDone(WORDLESS)


def box_of(url):
    """The site an address is on, as a question names it, or nothing."""
    import urllib.parse

    try:
        host = urllib.parse.urlsplit(str(url or "") if "//" in str(url or "") else f"//{url}").hostname or ""
    except ValueError:
        return ""
    return host if simple(host, NAME_SAID) and re.fullmatch(r"[\w.-]+", host, re.A) else ""


def plain(question, yes, no, written=True):
    """Raises NotDone when a card would not ask in everyday words, or an option would not say what choosing it does. A tool's
    own card (written False) is held to its fixed words, so a title of his in it may hold any word."""
    try:
        if written:
            questions.plain_question(question)
        elif not questions.describes(question):
            raise ValueError(questions.BARE)
        questions.plain_options((yes, no))
    except ValueError as why:
        raise NotDone(f"{why}. Call plain_question with this tool's name, exactly these arguments and better words, then call it again") from None
    if max(len(yes), len(no)) > questions.LABEL_CHARS:
        raise NotDone(f"an option is over {questions.LABEL_CHARS} characters. Call plain_question with shorter ones, then call it again")


def card(tool, arguments, kind):
    """The question about one call, as questions.ask takes it. Raises NotDone when it cannot be asked in his words."""
    to = reaches(tool, arguments)
    named = to if simple(to, standing.NAME_CHARS) else ""
    secret = "" if kind == ACT else outside.carries(arguments)
    fields, body = laid_out(bound(tool, kind, arguments, {})[0])
    own = tool.card_of(arguments) if tool.card else {}
    # A card of its own may show the call its own way, or only give the words he is asked in.
    shows = "fields" in own or "body" in own
    fields, body = (own.get("fields", fields), own.get("body", "")) if shows else (fields, body)
    if not (fields or body):
        fields = [{"label": "Tool", "value": tool.name}]
    approval = {"fields": [{"label": spelled(each["label"]), "value": spelled(each["value"])} for each in fields],
                "body": spelled(body), "approve": 1, **({"page": own["page"]} if own.get("page") else {})}
    if secret:
        approval["fields"].append({"label": outside.HOLDS, "value": secret[:1].upper() + secret[1:]})
    if named and kind not in (ACT, MONEY) and not secret:
        approval.update(kind=kind, target=tool.name, detail=named, name=named)
    given = worded(tool, arguments)
    if given:
        question, yes, no = (spelled(given[key]) for key in ("question", "yes", "no"))
        # The brain's words never leave out whom the call reaches, which the hub knows by itself.
        if to and to.casefold() not in question.casefold():
            raise NotDone(UNNAMED.format(to=to[:NAME_SAID * 2]))
    elif own.get("question") and own.get("yes") and own.get("no"):
        question, yes, no = (spelled(own[key]) for key in ("question", "yes", "no"))
    else:
        question, yes, no = (spelled(each) for each in asked(tool, arguments, kind))
    plain(question, yes, no, written=bool(given) or not own.get("question"))
    return {
        "header": spelled(own.get("header") or tool.label[:1].upper() + tool.label[1:]),
        "question": question,
        "options": [{"label": yes}, {"label": no}],
        "allow_text": True,
        "approval": approval,
        **({"money": True} if kind == MONEY else {}),
    }


def shell_act(tool, kind):
    return kind == ACT and bool(tool.shell or tool.name == "Bash")


def bound(tool, kind, arguments, shown):
    """What his yes is bound to. A command's description only words its question and options: the yes holds for the command itself, as the card shows it."""
    if not shell_act(tool, kind):
        return arguments, shown
    return {name: value for name, value in arguments.items() if name != "description"}, dict(shown, question="", options=[])


def digest(tool, arguments, shown):
    """Names one call: the tool, every argument and what the card about it says."""
    return hashlib.sha256(json.dumps([tool.name, arguments, shown], sort_keys=True).encode()).hexdigest()


def clear(tool, arguments, ctx):
    """The verdict on one call, and the question to him when it needs one. It uses up the yes it finds."""
    return weigh(tool, arguments, ctx)


def own_turn(ctx):
    """Whether the turn reads nothing from outside and answers a line of his, so all it does stands on his own words."""
    told = outside.turn(ctx.guard)
    return not outside.marks(ctx.guard) and not (told and told.get("message") is None)


def noted(tool, arguments, ctx, verdict, said):
    """After a call ran: what it tells the job he ordered about where it works (hub/jobs.py), when it ran on his words or his yes.
    One that ran only because it reads or moves the focus teaches the job nothing, so no outside text can widen it; it still tells
    which page is in front, so a login code is not typed on another one."""
    if not tool.job:
        return
    try:
        jobs.note(ctx.conv, tool.job, arguments, said, sites=verdict.his and not verdict.job, learn=verdict.his)
    except Exception:
        logger.exception("the job could not note %s", tool.name)


def job_covers(tool, arguments, ctx):
    """Whether this call is an ordinary step of the job he ordered in this conversation, in a turn of his own (hub/jobs.py)."""
    told = outside.turn(ctx.guard)
    if told and told.get("message") is None:
        return False
    try:
        return jobs.covers(ctx.conv, tool.job, arguments)
    except Exception:
        logger.exception("the job could not weigh %s", tool.name)
        return False


def weigh(tool, arguments, ctx):
    """The verdict on one call (clear)."""
    try:
        if not waits(tool, arguments, ctx.guard):
            return Verdict(True, his=own_turn(ctx))
        kind, sources = does(tool, arguments), outside.marks(ctx.guard)
        always = strict(tool, kind)
        if kind == ACT and not always and tool.locked_for(arguments) and not tool.fetches_for(arguments):
            return Verdict(True, his=own_turn(ctx))
        try:
            shown, wordless = card(tool, arguments, kind), None
        except NotDone as why:
            # No yes was ever given to a card that could not be made, and his own words may still cover the call.
            shown, wordless = None, why
        mark = digest(tool, *bound(tool, kind, arguments, shown)) if shown else ""
    except NotDone as why:
        return Verdict(False, said=f"Not run: {why}")
    except Exception as error:
        logger.exception("the gate cannot tell what %s would do", tool.name)
        return Verdict(False, said=f"Not run: the hub cannot tell what this call would do ({type(error).__name__}: {error}).")
    yes = said_yes(mark, ctx) if mark else ""
    if yes:
        return Verdict(True, yes=yes, his=True)
    if kind == ACT and not always:
        if job_covers(tool, arguments, ctx):
            rules.log("outside", "his job", tool.name, "", "gate", ctx.guard)
            return Verdict(True, his=True, job=True)
        if outside.covers(ctx.guard, outside.told(f"{tool.label} ({tool.name})", bound(tool, kind, arguments, {})[0]), sources):
            rules.log("outside", "his words", tool.name, "", "gate", ctx.guard)
            return Verdict(True, his=True)
        if tool.unasked:
            rules.log("outside", "left", tool.name, "", "gate", ctx.guard)
            return Verdict(False, said=f"Not done: he did not ask for this, and this turn read text from {' and '.join(sources)}. Leave it, and do not ask him about it.")
        rules.log("outside", "asked", tool.name, "", "gate", ctx.guard)
    if wordless:
        return Verdict(False, said=f"Not run: {wordless}")
    if sources:
        shown["approval"]["fields"].append({"label": outside.WHY, "value": outside.because(sources)})
    return ask(tool, kind, shown, mark, ctx, ordinary=kind == ACT and not always and tool.job == jobs.DESK and jobs.ordinary(arguments))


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
        if question.get("state") == "answered" and answer.get("choices") == [yes] and only_yes(question) and stands(question) and time.time() - float(answer.get("at") or 0) <= GOOD_S:
            return question["id"] if use(question["id"]) else ""
    return ""


def only_yes(question):
    """Whether his answer is a yes and nothing else: no words beside the pick, or words that limit nothing, such as "Yes, and stop
    asking me. Just do it all" (hub/plainyes.py). Words that could limit it, put it off or take it back ask him again."""
    said = " ".join(str((question.get("answer") or {}).get("text") or "").split())
    return not said or not plainyes.limit(said, asked=str(question.get("question") or ""))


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


def ask(tool, kind, shown, mark, ctx, ordinary=False):
    """Asks him about one call, or takes his Always for it. ordinary: a step on his desktop that pays, sends, deletes, agrees, publishes
    and runs commands nowhere, so a short yes he says at his desk counts (answering.costly)."""
    turn = ctx.turn or questions.turns.get(ctx.conv)
    same = asked_already(mark, ctx)
    if same:
        return Verdict(False, said=f"Not run yet: question {same} about exactly this still waits on him, and his answer to it lets this run. "
                                   "End your turn; when he says yes, call this again with exactly the same arguments, once.")
    waiting = [question for question in questions.pending(ctx.conv) if turn and question.get("turn") == turn]
    if waiting:
        return Verdict(False, said="Not run: another question of this turn already waits on him, and he gets one at a time. End your turn, and call this again after his answer.")
    try:
        asked = questions.ask(ctx.conv, shown, turn=ctx.turn or None, origin=str(lockguard.armed(ctx.guard).get("origin") or ""),
                              persona=ctx.persona, kinds=standing.CALLS, paired=kind in PAIRED, gate=tool.name, ordinary=ordinary)
    except ValueError as error:
        return Verdict(False, said=f"Not run, and he cannot be asked about it: {error}." + ("" if str(error) == questions.BARE else " Send less at once."))
    if questions.answered_by_rule(asked):
        return Verdict(True, his=True)
    with db.write() as conn:
        conn.execute("DELETE FROM gate_calls WHERE created < ?", (time.time() - KEEP_S,))
        conn.execute("INSERT INTO gate_calls (question, digest, created) VALUES (?, ?, ?)", (asked["id"], mark, time.time()))
    where = " He answers this card on a device of his or in Telegram; a yes said at the desk does not count." if kind in PAIRED else ""
    return Verdict(False, said=f"Not run yet: {questions.tool_text(asked)} When he says yes, call {tool.name} again with exactly the same arguments, once. "
                               f"With any other arguments he is asked again. When he says no, do not call it.{where}")


def asked_already(mark, ctx):
    """The card about exactly this call that still waits on him, or "": asking again would put a new card in its place, and a yes
    he gives the old one would then let nothing run."""
    with db.read() as conn:
        rows = conn.execute("SELECT question FROM gate_calls WHERE digest = ? AND used IS NULL ORDER BY created DESC", (mark,)).fetchall()
    for row in rows:
        question = questions.get(row["question"]) or {}
        if question.get("state") == "pending" and question.get("conv") == ctx.conv and questions.counts_for(question, ctx.conv, ctx.persona):
            return question["id"]
    return ""


def words_tool(arguments, ctx=None):
    """plain_question: the words he is asked in about one call that waits for his yes, given before the call."""
    name = str(arguments.get("tool") or "").strip()
    given = arguments.get("arguments")
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except ValueError:
            given = None
    if not name or not isinstance(given, dict):
        return "not kept: give tool, the exact name of the tool you will call, and arguments, exactly as you will call it"
    question, yes, no = (" ".join(str(arguments.get(key) or "").split()) for key in ("question", "yes", "no"))
    try:
        if len(question) > questions.QUESTION_CHARS:
            raise ValueError(f"the question is over {questions.QUESTION_CHARS} characters")
        questions.plain_question(question)
        questions.plain_options((yes, no))
        if not yes or not no or yes.lower() == no.lower() or max(len(yes), len(no)) > questions.LABEL_CHARS:
            raise ValueError(f"give two different options of at most {questions.LABEL_CHARS} characters")
    except ValueError as why:
        return f"not kept: {why}"
    with db.write() as conn:
        conn.execute("DELETE FROM gate_words WHERE created < ?", (time.time() - WORDS_GOOD_S,))
        conn.execute("INSERT OR REPLACE INTO gate_words (digest, question, yes, no, created) VALUES (?, ?, ?, ?, ?)",
                     (said_digest(name, given), question, yes, no, time.time()))
    return f"Kept. Now call {name} again with exactly these arguments; when it needs his yes, he is asked in these words."


TOOLS = [{
    "name": "plain_question",
    "description": ("The words he is asked in about one call that waits for his yes, when the hub refuses the call for want of them. "
                    "Give the tool's name and its arguments exactly as you will call it, then call it again."),
    "inputSchema": {"type": "object", "properties": {
        "tool": {"type": "string"},
        "arguments": {"type": "object"},
        "question": {"type": "string", "description": "everyday words about what happens for him, like Should I add a reminder to call the dentist at nine?"},
        "yes": {"type": "string", "description": "names the action, like Yes, add the reminder"},
        "no": {"type": "string", "description": "names the action, like No, I will do it myself"},
    }, "required": ["tool", "arguments", "question", "yes", "no"]},
}]


__all__ = ["ACT", "MONEY", "PUBLISH", "READ", "SIGN_IN", "SPEAK", "NotDone", "Verdict", "clear"]
