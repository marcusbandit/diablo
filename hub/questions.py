"""Questions Diablo asks the owner with choices: the ask_user tool.

A question has a short header, the question, two to four options (a label and a one line
description each), the option Diablo recommends, whether more than one may be picked, and
whether the owner may answer in his own words instead. It lives in the questions table with an
id, in one conversation, and is in one of these states:

    pending      shown and waiting; at most one per conversation, a new one supersedes it
    answered     he picked; the answer is kept on it
    expired      nobody answered within its time: questions.ttl_s (an hour by default), or waiting.KEEP_S
                 for a question asked with ask_user, which the hub keeps open and asks again (hub/parts/desktop/waiting.py)
    cancelled    Diablo withdrew it (cancel_question), or a client dismissed it
    superseded   Diablo asked a newer question in the same conversation. One of ask_user's that the new one
                 does not say again is parked: it still waits on him, and put_again brings it back

The turn that asked claims it (claim), so it rides in that reply's meta.objects as a block of
kind question, and the reply's message id and threads are kept on it (link). Every change
patches that stored block and publishes a question event, so every client sees the same state.

An answer is delivered to Diablo as a new turn in the same conversation, filed under the same
threads, that starts with a structured line (answer_line):

    [answer to question q1a2b3c4d: Ship it tonight]

Answers come from a tap (the desktop card, Telegram's keyboard, the phone and web cards) or
from a typed or spoken reply that names an option or its number (match_reply).

An approval is a question with an approval block: fields that show what will be done (To,
Subject, Repo, Pull request), the first lines of what will be sent, and which option says yes.
When it also names a kind and target that hub/standing.py knows, he may answer Always: the yes
option, and a standing rule for that kind on that target. A later approval that a rule covers is
never asked; ask() stores it answered by the rule, with the because line, so the record shows it.
An approval keeps its texts whole beside the shortened ones it shows (whole), so a long command can be
compared in full, and the reply that asked carries a shortened one in full under the card.

A question with a command is the other way to ask: a yes or no in plain words to one command as root, with
no options and no card anywhere (plain). Diablo says the question in his reply, which carries the whole
command as a code block, and the owner's next line settles it (heard): a clear yes lets that command run once,
anything else closes it. What counts as a clear yes is hub/plainyes.py; hub/approval.py reads the result.
"""

import hashlib
import json
import logging
import re
import secrets
import shlex
import time
from contextvars import ContextVar

from . import db, doors, events, fleet, localenv, money, owner, parts, personas, plainyes, settings, standing, tools

logger = logging.getLogger(__name__)

STATES = ("pending", "answered", "expired", "cancelled", "superseded")
TTL_S = 3600
MOOT_MAX_MIN = 36 * 60
QUESTION_CHARS = 300
HEADER_CHARS = 24
LABEL_CHARS = 60
DESCRIPTION_CHARS = 140
TEXT_CHARS = 1000
OPTIONS_MIN, OPTIONS_MAX = 2, 4
REPLY_WORDS = 8
FIELDS_MAX = 6
FIELD_LABEL_CHARS = 24
FIELD_VALUE_CHARS = 200
COMMAND_CHARS = 8000
WHOLE_CHARS = 20000
COMMAND_FIELDS = {"command", "commands", "command line", "run", "kommando"}
BODY_CHARS = 600
BODY_LINES = 12
EXACT_CHARS = 3000
EXACT_WITH_FIELDS = 3450
MAIN = "main"
ALIKE = 0.7
ASKED_ALIKE = 0.6
PARKED_LIMIT = 50
ALWAYS_SOURCE = "always"
WORDS_MIN = 3
UNSPACED = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
UNSPACED_MIN = 5
VAGUE = set("""a an the this that these those it its them they here there now then again so just please also yet
do does doing done did shall should will would can could may might must i we you me us yours mine ours
go ahead proceed continue confirm approve allow accept ok okay sure yes no really right fine good
run execute perform apply make take start try use send pay publish sign in on to for with of at by from into about
up out off over and or as is are be am was were what thing things stuff command commands action actions call
step steps change changes task request one ones want like need it's that's sir""".split())
BARE = ('the question does not say what it is about: write one full sentence that says what will happen, to what and where, '
        'like "Shall I uninstall Blender and Steam on the laptop?", and keep the short words for the option labels')
TECHNICAL = ('the question reads like a command or a tool call ({what}): ask in everyday words what will happen for him, like '
             '"Should I play your Liked Songs?", and put the exact command in the approval\'s fields')
BARE_OPTION = ('the option "{label}" does not say what choosing it does: name the action in every option, like "Yes, play the song" and '
               '"No, I will do it myself", never a bare Yes, No, OK, Do it or Cancel')
# Words that answer without saying what: an option made only of these is refused.
ANSWER_ONLY = set("""yes no ok okay yeah yep yup nope nah sure fine alright right good cancel cancelled approve approved deny denied allow allowed
confirm confirmed accept accepted reject rejected decline declined proceed continue go ahead do does don't dont not now stop skip done
submit agree agreed later never maybe yet wait hold leave keep let dismiss ignore close back ja nej jo it this that these the a an please
thanks thank you sir so just then all one them anyway""".split())
PROGRAMS = set("""sudo ssh scp rsync rm rmdir mv chmod chown chgrp systemctl journalctl pacman yay paru apt apt-get dnf pkill killall playerctl
pactl wpctl hyprctl curl wget sed awk grep xargs gh npm npx pnpm pip pip3 cargo python python3 bash zsh sh tmux adb xdg-open dd mkfs""".split())
LOOKS_TECHNICAL = (
    (re.compile(r"`|\$\(|\$\{|\$[A-Z_]{2,}|&&|\|\||\s\|\s|\s;\s|>>|\s>\s"), "a shell sign"),
    (re.compile(r"(?:^|\s)--?[A-Za-z][\w-]*"), "an option"),
    (re.compile(r"\bmcp__|\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b(?!\.\w)"), "a tool's name"),
    (re.compile(r"(?:^|[\s\"'(])(?:~|/(?:home|etc|usr|var|tmp|opt|root|srv|run|dev|proc|sys|bin|mnt))/[\w./-]+"), "a path"),
    (re.compile(r"\b(?:run|execute)\s+(?:the\s+|this\s+|a\s+)?(?:command|script|shell)\b|\b(?:use|call|calling)\s+(?:the\s+)?tool\b|\btool\s+called\b", re.I),
     "a tool call"),
)


listeners = []


class Problem(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


# Whether the request this runs in came from anyone but him on a device of his (devices.his).
by_machine = ContextVar("by_machine", default=False)


def barred(question):
    """Whether whoever is asking now may not answer this one: it takes a device that counts as his or his Telegram, and
    the hub's own token, which his brain can reach, is neither. Nor is a device he has not approved yet."""
    return bool(question.get("paired")) and by_machine.get()


in_chat_app = ContextVar("in_chat_app", default=False)
"""Set while an answer from a chat app is recorded (hub/chatapps.py): none of those may say yes to spending money."""


def unspendable(question):
    """Whether this answer comes from a chat app to a question that spends money."""
    return in_chat_app.get() and money.spends(question)


def there():
    """What an answer from a chat app of his carries, so it counts as his (hub/approval.py)."""
    return {"chat_app": True} if in_chat_app.get() else {}


def _conn():
    return db._conn


def ttl():
    try:
        return max(60.0, float(settings.get("questions.ttl_s") or TTL_S))
    except (TypeError, ValueError):
        return float(TTL_S)


def new_id():
    return "q" + secrets.token_hex(4)


def _flat(value, limit):
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def describes(text):
    """Whether a question says what it is about, rather than a bare "Do this?": three words or more, and one of them
    names something. Writing that puts no spaces between words counts its letters instead."""
    text = str(text or "")
    if UNSPACED.search(text):
        return len(re.findall(r"\w", text)) >= UNSPACED_MIN
    words = re.findall(r"[\w']+", text.lower().replace("\u2019", "'"))
    return len(words) >= WORDS_MIN and any(word not in VAGUE for word in words)


def technical(text):
    """What makes a question read like a command or a tool call rather than everyday words, or nothing."""
    text = " ".join(str(text or "").split())
    for pattern, what in LOOKS_TECHNICAL:
        if pattern.search(text):
            return what
    if PROGRAMS.intersection(re.findall(r"(?<![\w'-])[a-z][\w-]*(?![\w'-])", text)):
        return "a program's name"
    return ""


def bare_option(label):
    """Whether an option only answers, like Yes, OK or Do it, without saying what choosing it does."""
    words = re.findall(r"[\w']+", str(label or "").lower().replace("\u2019", "'"))
    return all(word in ANSWER_ONLY for word in words)


def plain_options(labels):
    """Raises ValueError when an option does not say what choosing it does."""
    for label in labels:
        if bare_option(label):
            raise ValueError(BARE_OPTION.format(label=" ".join(str(label or "").split())))


def plain_question(text):
    """Raises ValueError when a question is bare or reads like a command or a tool call."""
    if not describes(text):
        raise ValueError(BARE)
    what = technical(text)
    if what:
        raise ValueError(TECHNICAL.format(what=what))


def framed(question, title):
    """A question somebody else wrote, with what it comes from in front of it when it does not say that itself."""
    question = " ".join(str(question or "").split())
    return question if describes(question) else f'{" ".join(str(title or "").split()) or "A task"} asks: {question}'


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def clean(arguments, kinds=standing.ASKED, exact=False, written=False):
    """The question as stored, from ask_user's arguments; exact as in clean_approval. Raises ValueError with a reason Diablo can act on.

    written is a question the brain wrote itself, which also may not read like a command or a tool call. The hub's own cards
    are held to that by their fixed words, so a title of his with an odd word in it never stops one."""
    arguments = arguments if isinstance(arguments, dict) else {}
    if str(arguments.get("command") or "").strip():
        return {**clean_command(arguments), **({"money": True} if _truthy(arguments.get("money")) else {})}
    question = _flat(arguments.get("question"), QUESTION_CHARS)
    if not question:
        raise ValueError("the question is missing")
    if written:
        plain_question(question)
    elif not describes(question):
        raise ValueError(BARE)
    raw = arguments.get("options")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    if not isinstance(raw, list):
        raise ValueError("options must be a list of two to four {label, description}")
    options, seen = [], set()
    for entry in raw:
        if isinstance(entry, str):
            entry = {"label": entry}
        if not isinstance(entry, dict):
            continue
        label = _flat(entry.get("label"), LABEL_CHARS)
        if not label or label.lower() in seen:
            continue
        seen.add(label.lower())
        options.append({"label": label, "description": _flat(entry.get("description"), DESCRIPTION_CHARS)})
    if not OPTIONS_MIN <= len(options) <= OPTIONS_MAX:
        raise ValueError(f"give two to four options with distinct labels, not {len(options)}")
    plain_options(option["label"] for option in options)
    recommended = recommended_index(arguments.get("recommended"), options)
    header = _flat(arguments.get("header"), HEADER_CHARS) or "Question"
    if exact and (question != str(arguments.get("question")) or header != str(arguments.get("header") or "Question")):
        raise ValueError("the card would not show its whole question")
    multi = _truthy(arguments.get("multi_select") or arguments.get("multi"))
    out = {
        "header": header,
        "question": question,
        "options": options,
        "recommended": recommended,
        "multi": multi,
        "allow_text": _truthy(arguments.get("allow_text", True)),
        "harmless": _truthy(arguments.get("harmless")),
    }
    approval = clean_approval(arguments.get("approval"), options, multi, kinds, " ".join(str(arguments.get("question")).split()), exact)
    if approval:
        out["approval"] = approval
        out["harmless"] = False
    if _truthy(arguments.get("money")) or money.spends(out):
        out["money"] = True
        out["harmless"] = False
    moot = moot_s(arguments.get("moot_after_min"))
    if moot:
        out["moot_s"] = moot
    return out


def moot_s(minutes):
    try:
        value = float(minutes)
    except (TypeError, ValueError):
        return None
    return min(value, MOOT_MAX_MIN) * 60 if value >= 1 else None


def _body(value):
    """The first lines of what will be sent, blank runs closed up: (text, cut)."""
    lines = []
    for raw in str(value or "").replace("\r", "").split("\n"):
        line = " ".join(raw.split())
        if line or (lines and lines[-1]):
            lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    kept, size, cut = [], 0, False
    for line in lines:
        if len(kept) == BODY_LINES or size + len(line) > BODY_CHARS:
            cut = True
            room = BODY_CHARS - size
            if len(kept) < BODY_LINES and room > 40:
                kept.append(line[:room].rsplit(" ", 1)[0])
            break
        kept.append(line)
        size += len(line) + 1
    text = "\n".join(kept).strip()
    if cut and text:
        text = text.rstrip(" .,;:") + "..."
    return text, cut


def digest(text):
    """What a text to approve says, whatever its line breaks and spacing, so a mail can be held against the one he read."""
    return hashlib.sha256(" ".join(str(text or "").split()).encode()).hexdigest()


def clean_command(arguments):
    """A yes or no question in plain words about one command as root, as stored. Raises ValueError with what
    stands in the way, so nothing he cannot approve is ever asked."""
    from . import fleet, risky, shellread

    question = " ".join(str(arguments.get("question") or "").split())
    if not question:
        raise ValueError("the question is missing")
    if len(question) > QUESTION_CHARS:
        raise ValueError(f"the question is over {QUESTION_CHARS} characters; ask it in one ordinary sentence, the command itself is kept beside it")
    plain_question(question)
    if arguments.get("options") or arguments.get("approval"):
        raise ValueError("a question with a command is a plain yes or no: leave options and approval out. When he really has a choice to "
                         "make, ask that first without command")
    command = str(arguments["command"]).replace("\r\n", "\n").strip()
    if len(command) > COMMAND_CHARS:
        raise ValueError(f"the command is {len(command)} characters and at most {COMMAND_CHARS} can be asked about; put it in a script file, "
                         "or split it and ask about one part at a time")
    machine = str(arguments.get("machine") or "").strip().split(".")[0].lower()
    if machine in {name.lower() for name in fleet.LOCAL}:
        machine = ""
    try:
        actions = list(dict.fromkeys(risky.in_shell(command, machine)))
    except (risky.Unclear, shellread.Unreadable) as error:
        raise ValueError(f"the command cannot be followed ({error}), so no yes could cover it; write it as a plain command")
    if any(action.kind != "root" for action in actions):
        raise ValueError("the command also merges a pull request or deletes a T3 project, thread or worktree; ask for that by itself, with options "
                         "and an approval")
    if not actions:
        raise ValueError("nothing in this command runs as root, so it needs no yes here; run it, or ask with options when the choice is his")
    if any(action.folder and not action.folder.startswith(("/", "~")) for action in actions):
        raise ValueError("the command names a file by the folder it happens to run in, so a yes could not cover it; write the whole path, "
                         "or start the line with cd /the/folder &&")
    question = question if question.endswith("?") else question.rstrip(" .!,;:") + "?"
    return {"header": "Question", "question": question, "options": [], "recommended": None, "multi": False, "allow_text": True,
            "harmless": False, "plain": True, "command": command, "machine": machine, "runs": [action.key for action in actions]}


def is_command(label):
    return " ".join(str(label or "").lower().split()) in COMMAND_FIELDS


def whole_texts(question, fields, body):
    """The texts of an approval as they were given when they show something as root, for the check and for him
    to read; None for any other. Raises ValueError when the command they show could never be approved."""
    from . import risky, shellread

    out = {"question": question, "fields": fields, "body": body}
    texts = [question, *(field["value"] for field in fields), body]
    if not any(risky.AS_ROOT.search(text) for text in texts):
        return None
    if sum(map(len, texts)) > WHOLE_CHARS:
        raise ValueError(f"the approval is over {WHOLE_CHARS} characters, too long to compare a command as root with; put the command in a script "
                         "file, or split it")
    placed = any(field["label"].lower() == "folder" and field["value"].startswith(("/", "~")) for field in fields)
    for text in [field["value"] for field in fields if is_command(field["label"])]:
        try:
            actions = [action for action in risky.in_shell(text) if action.kind == "root"]
        except (risky.Unclear, shellread.Unreadable) as error:
            raise ValueError(f"the command in the approval cannot be followed ({error}), so no yes could cover it; write it as a plain command")
        if not placed and any(action.folder and not action.folder.startswith(("/", "~")) for action in actions):
            raise ValueError("the command in the approval names a file by the folder it runs in; write the whole path, or add a field Folder")
    return out


def clean_approval(raw, options, multi=False, kinds=standing.ASKED, question="", exact=False):
    """An approval block from ask_user's approval argument, or None. kinds are the standing kinds it may
    name; the brain may name only standing.ASKED, the hub's own mail handler any of standing.KINDS.
    exact is the hub's own word that the card shows all of it just as it is, or is refused; never the brain's."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    if not isinstance(raw, dict):
        return None
    fields, seen, given = [], set(), []
    for entry in raw.get("fields") or []:
        if not isinstance(entry, dict):
            continue
        label = _flat(entry.get("label"), FIELD_LABEL_CHARS)
        value = _flat(entry.get("value"), FIELD_VALUE_CHARS)
        if label and value and label.lower() not in seen and len(fields) < FIELDS_MAX:
            seen.add(label.lower())
            fields.append({"label": label, "value": value})
            given.append({"label": label, "value": str(entry["value"]).strip()})
        elif value and is_command(label):
            raise ValueError(f"a command in the approval would not be shown: give each field its own label, at most {FIELDS_MAX} of them")
    body, cut = (str(raw.get("body") or ""), False) if exact else _body(raw.get("body"))
    if exact:
        shown_whole(raw, fields, body)
    approve = recommended_index(raw.get("approve"), options) if raw.get("approve") not in (None, "") else 0
    kind = str(raw.get("kind") or "").strip()
    found = standing.scope(kind, raw.get("target"), raw.get("detail") or "") if kind in kinds else None
    if kind == "send_mail" and not (found and body and "subject" in seen):
        raise ValueError("an approval to send a mail names one address as target, and shows its Subject in fields and "
                         "its whole text in body")
    if not (fields or body or found):
        return None
    out = {"fields": fields, "body": body, "cut": cut, "approve": approve, "always": bool(found and approve is not None and not multi)}
    whole = whole_texts(question, given, str(raw.get("body") or "").strip()) if not found and not exact else None
    if whole:
        out["whole"] = whole
    page = raw.get("page")
    if exact and isinstance(page, dict) and re.fullmatch(r"[0-9a-f]{12}", str(page.get("artifact") or "")) and isinstance(page.get("version"), int):
        # What would go online, for the apps that can open it whole. Only the hub's own card may name one.
        out["page"] = {"artifact": page["artifact"], "version": page["version"]}
    if found:
        out.update(kind=found[0], target=found[1], detail=found[2],
                   name=_flat(raw.get("name"), standing.NAME_CHARS) or found[1])
    if kind == "send_mail":
        out["digest"] = digest(raw.get("body"))
        out["fields"], out["account"] = parts.ask("mail fields", fields, out["target"], out["name"]) or (fields, "")
    return out


def shown_whole(raw, fields, body):
    """Raises ValueError when a card that has to show everything as it is would leave out or change any of it."""
    if len(body) > EXACT_CHARS:
        raise ValueError(f"it is {len(body)} characters and he can be shown at most {EXACT_CHARS}")
    if len(body) + sum(len(field["label"]) + len(field["value"]) for field in fields) > EXACT_WITH_FIELDS:
        raise ValueError(f"with all of its fields it is over the {EXACT_WITH_FIELDS} characters he can be shown")
    if fields != [{"label": entry["label"], "value": entry["value"]} for entry in raw.get("fields") or []]:
        raise ValueError("the card would not show all of it")


def scope_label(approval):
    if not approval or not approval.get("kind"):
        return ""
    return standing.label(approval["kind"], approval["target"], approval.get("detail") or "", approval.get("name") or "")


def always_label(approval):
    """The Always answer with what it covers in its own words: Always merge pull requests in owner/name."""
    scope = scope_label(approval)
    if not scope or not (approval or {}).get("always"):
        return WORDS["always"]
    return WORDS["always_for"].format(scope=scope[:1].lower() + scope[1:])


def recommended_index(value, options):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) or str(value).strip().isdigit():
        number = int(value)
        return number - 1 if 1 <= number <= len(options) else None
    wanted = str(value).strip().lower()
    for index, option in enumerate(options):
        if option["label"].lower() == wanted:
            return index
    return None


def _row(row):
    if row is None:
        return None
    data = json.loads(row["data"] or "{}")
    data.update(id=row["id"], conv=row["conv"], state=row["state"], created=row["created"], updated=row["updated"])
    return data


def _put(question, now=None, expect=None):
    """Store a question. With expect, only when its stored state is still that one; then whether it was."""
    question["updated"] = time.time() if now is None else now
    data = {k: v for k, v in question.items() if k not in ("id", "conv", "state", "created", "updated")}
    conn = _conn()
    with db._lock:
        if expect is not None:
            done = conn.execute(
                "UPDATE questions SET state = ?, updated = ?, data = ? WHERE id = ? AND state = ?",
                (question["state"], question["updated"], json.dumps(data), question["id"], expect),
            ).rowcount
            conn.commit()
            return done > 0
        conn.execute(
            "INSERT INTO questions (id, conv, state, created, updated, data) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET state = excluded.state, updated = excluded.updated, data = excluded.data",
            (question["id"], question["conv"], question["state"], question["created"], question["updated"], json.dumps(data)),
        )
        conn.commit()
    return question


def get(question_id, now=None):
    conn = _conn()
    with db._lock:
        row = conn.execute("SELECT * FROM questions WHERE id = ?", (str(question_id or ""),)).fetchone()
    question = _row(row)
    if question is not None and question["state"] == "pending" and is_stale(question, now):
        question = _change(question, "expired", now)
    return question


def is_stale(question, now=None):
    return (time.time() if now is None else now) >= question.get("expires", float("inf"))


def listed(state=None, conv=None, limit=50):
    query, args = "SELECT * FROM questions", []
    where = []
    if state:
        where.append(f"state IN ({','.join('?' for _ in state)})")
        args.extend(state)
    if conv:
        where.append("conv = ?")
        args.append(conv)
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY created DESC LIMIT ?"
    args.append(limit)
    conn = _conn()
    with db._lock:
        rows = conn.execute(query, args).fetchall()
    return [_row(r) for r in rows]


def pending(conv=None, now=None):
    """The pending questions, newest first, with any that ran out of time expired on the way."""
    found = []
    for question in listed(("pending",), conv):
        if is_stale(question, now):
            _change(question, "expired", now)
        else:
            found.append(question)
    return found


def waits(question):
    """Whether this is a question ask_user put to him in the main conversation: no action of the hub's own
    hangs on it, it stands for no task card, nobody gave it a time of its own, and it is no yes or no in plain
    words, which only his next line answers."""
    return question.get("conv") == MAIN and not any(question.get(key) for key in ("action", "about", "fixed", "plain"))


def stamp(question):
    """When he was last asked it."""
    return max(float(question.get("created") or 0), float(question.get("asked_at") or 0))


def seen_at(question):
    """When he could first read it. One in plain words has no card and stands only in the reply that ends with it."""
    if not question.get("plain"):
        return stamp(question)
    reply = db.get_message(question["message"]) if question.get("message") else None
    return max(stamp(question), float(reply["ts"])) if reply else float("inf")


def live(conv=None, now=None):
    """The pending questions a plain line of his may still answer, newest ask first: one the hub only keeps
    open needs a fresh ask, or his tap, so a yes hours later never lands on it."""
    now = time.time() if now is None else now
    found = [q for q in pending(conv, now) if not q.get("kept") or now - stamp(q) < ttl()]
    return sorted(found, key=stamp, reverse=True)


def unanswered(now=None):
    """Every question of ask_user's that still waits on him, also the parked ones."""
    now = time.time() if now is None else now
    parked = [q for q in listed(("superseded",), MAIN, PARKED_LIMIT) if q.get("parked") and not is_stale(q, now)]
    return [q for q in pending(MAIN, now) + parked if waits(q)]


def keep(question, until, now=None):
    """Holds a question open until then, once. The question as it stands."""
    if question.get("kept") or not waits(question):
        return question
    kept = dict(question, kept=True, expires=capped(question, max(float(question.get("expires") or 0), until)))
    if not _put(kept, now, expect=question["state"]):
        return get(question["id"], now) or question
    if kept["state"] == "pending":
        _patch_message(kept)
        _publish(kept)
    return kept


def capped(question, expires):
    return min(expires, float(question.get("until") or expires))


def put_again(question, now=None):
    """He is asked this question anew: a parked one is pending again. The question, or None once it was
    settled meanwhile."""
    now = time.time() if now is None else now
    fresh = get(question["id"], now)
    if fresh is None:
        return None
    if fresh["state"] == "pending":
        fresh["asked_at"] = now
        return fresh if _put(fresh, now, expect="pending") else None
    if fresh["state"] != "superseded" or not fresh.get("parked"):
        return None
    return _change(fresh, "pending", now, expect="superseded", parked=False, asked_at=now,
                   expires=capped(fresh, max(float(fresh.get("expires") or 0), now + ttl())))


def _said(text):
    return set(_words(text)) - FILLER


def _marks(text):
    """The numbers and names in a question, which make it another question however alike the rest is."""
    out = set()
    for sentence in re.split(r"[.!?:]\s+", str(text or "")):
        for index, word in enumerate(re.findall(r"[\w'-]+", sentence)):
            if any(c.isdigit() for c in word) or (index and word[0].isupper() and word.lower() != "i"):
                out.add(word.lower())
    return out


def alike(one, other):
    """Whether two questions say the same thing, by the words they share and every number and name in them."""
    a, b = _said(one), _said(other)
    return bool(a and b) and len(a & b) / len(a | b) >= ALIKE and _marks(one) == _marks(other)


def _labels(question):
    return {str(o.get("label") if isinstance(o, dict) else o).lower() for o in question.get("options") or []}


def repeats(one, other):
    """Whether one question asks what the other does: the same words, choices and thing to approve."""
    if not alike(one.get("question"), other.get("question")):
        return False
    labels = [_labels(q) for q in (one, other)]
    if all(labels) and labels[0] != labels[1]:
        return False
    if one.get("plain") or other.get("plain"):
        return one.get("runs") == other.get("runs")
    approvals = [q.get("approval") or {} for q in (one, other)]
    return all(approvals[0].get(key) == approvals[1].get(key) for key in ("kind", "target", "fields", "body"))


def fits(labels):
    """Whether these options can be put on one question: two to four, still distinct once cut to length, each saying what it does."""
    short = {_flat(label, LABEL_CHARS).lower() for label in labels} - {""}
    return len(short) == len(labels) and OPTIONS_MIN <= len(labels) <= OPTIONS_MAX and not any(bare_option(label) and not lets_go(label) for label in labels)


LET_GO = "Drop it and stop asking"
LET_GO_BEFORE = ("Let it go",)


def lets_go(label):
    """Whether an option is the one that lets the thing rest, in its words now or those of a card asked before."""
    return label == LET_GO or label in LET_GO_BEFORE


def let_go(question):
    """The places of the options that let the thing rest."""
    return [i for i, option in enumerate(question.get("options") or []) if isinstance(option, dict) and lets_go(option.get("label"))]


def goes(question):
    """How a part's card goes when it is not like any other question (the "card goes" hook), or an empty dict."""
    return parts.ask("card goes", question) or {}


def quiet_options(question):
    """The places of the options that settle it with no line in the chat."""
    return goes(question).get("quiet", let_go(question) if (question.get("about") or {}).get("let_go") else [])


def public(question):
    """The block clients draw: kind question."""
    out = {
        "kind": "question",
        "id": question["id"],
        "header": question.get("header") or "Question",
        "question": question.get("question") or "",
        "options": list(question.get("options") or []),
        "recommended": question.get("recommended"),
        "multi": bool(question.get("multi")),
        "allow_text": bool(question.get("allow_text")),
        "harmless": bool(question.get("harmless")),
        "state": question.get("state") or "pending",
        "created": question.get("created"),
        "expires": question.get("expires"),
    }
    if question.get("plain"):
        out["plain"] = True
    if question.get("paired"):
        out["paired"] = True
    if money.spends(question):
        out["money"] = True
    if question.get("paired") or question.get("gate") or question.get("exact"):
        out["exact"] = True
    if question.get("page"):
        out.update(page=question["page"], conv=question["conv"])
    quiet = quiet_options(question)
    if quiet:
        out["quiet"] = quiet
    approval = question.get("approval")
    if approval:
        out["approval"] = {
            "fields": list(approval.get("fields") or []),
            "body": approval.get("body") or "",
            "cut": bool(approval.get("cut")),
            "approve": approval.get("approve"),
            "always": bool(approval.get("always")),
            "kind": approval.get("kind") or "",
            "target": approval.get("target") or "",
            "scope": scope_label(approval),
            "always_label": always_label(approval),
            **({"page": approval["page"]} if approval.get("page") else {}),
        }
    if question.get("answer"):
        out["answer"] = question["answer"]
    return out


turns = {}


def ask(conv, arguments, now=None, turn=None, ttl_s=None, action=None, origin="", kinds=standing.ASKED, persona=None,
        about=None, paired=False, gate="", notes=(), once=False, exact=False, page="", written=False, ordinary=False):
    """Store a new pending question in conv; the pending ones there are superseded, except those the other
    persona asked. Raises ValueError.

    turn names the brain turn that asked, so only that turn's reply carries it; in the hub process it
    comes from turns, which the brain fills while a turn holds the conversation. ttl_s overrides
    questions.ttl_s. action, like {"kind": "mail", "id": 4, "decisions": ["approve", "deny"]}, makes an
    answer run that action (hub/deliver.py) instead of a brain turn. origin is where the turn that asked
    came from, as its turn file says, so a listener can tell a question asked at his desk. kinds are the
    standing approval kinds its approval block may name. about, {"task", "title"}, names the task card this
    question stands for (hub/parts/desktop/waiting.py). paired makes it one the hub's own token cannot answer (barred()),
    and one that shows everything as it is. gate names the tool whose call this is about (hub/gate.py): it shows everything
    too, and its yes covers that call and nothing else. notes are fields the hub itself puts under the approval, and once
    takes Always off it, for what holds a key or a code (outside.noted). exact alone only shows everything
    as it is. page is the id of a part's page (hub/part.py Screen) he answers it on, and the card has a button that opens it.
    written is a question the brain wrote itself (clean()). ordinary marks a gate card about an ordinary step on his desktop, which a
    short yes said at his desk may answer (answering.costly).

    In a room with several assistants no card offers Always, since that holds for all of them.

    An approval with no action that a standing rule covers is not asked: it comes back answered by the
    rule (answered_by_rule()), and nothing pending is touched."""
    now = time.time() if now is None else now
    body = clean(arguments, kinds, written=written)
    conv = str(conv or "main")
    turn = turn if turn is not None else turns.get(conv)
    if once and body.get("approval"):
        body["approval"]["always"] = False
    approval = body.get("approval") or {}
    if doors.room(conv) and not (paired or gate) and (approval or body.get("plain")):
        raise ValueError(doors.ELSEWHERE)
    if approval.get("always") and not action:
        rule = standing.match(approval["kind"], approval["target"], approval.get("detail") or "")
        if rule is not None:
            return record(conv, body, rule, now=now, turn=turn, origin=origin)
    if paired or gate or exact:
        body = clean(arguments, kinds, exact=True, written=written)
    if notes and body.get("approval"):
        body["approval"]["fields"] += notes
    if doors.room(conv) and body.get("approval"):
        body["approval"]["always"] = False
    persona = personas.valid(persona)
    for old in pending(conv, now):
        if not (persona and old.get("persona") and old["persona"] != persona):
            parked = waits(old) and not repeats(old, body)
            _change(old, "superseded", now, expect="pending", **({"parked": True} if parked else {}))
    question = dict(body, id=new_id(), conv=conv, state="pending", created=now, updated=now, turn=turn,
                    expires=now + (ttl_s or ttl()), claimed=False, message=None, section=None, threads=[])
    if persona:
        question["persona"] = persona
    if action:
        question["action"] = action
    if about:
        question["about"] = about
    if paired:
        question["paired"] = True
    if gate:
        question["gate"] = gate
    if gate and ordinary:
        question["ordinary"] = True
    if exact:
        question["exact"] = True
    if page:
        question["page"] = page
    if ttl_s:
        question["fixed"] = True
    moot = question.pop("moot_s", None)
    if moot:
        question["expires"] = question["until"] = now + moot
    if origin:
        question["origin"] = str(origin)[:160]
    _put(question, now)
    _announce(question)
    return question


def record(conv, body, rule, now=None, turn=None, origin="", action=None):
    """Store an approval a standing rule answered, so the record shows it: answered, by the yes option,
    with source always and the rule's because line. body is clean()'s question. The question."""
    now = time.time() if now is None else now
    if not isinstance(body, dict) or "options" not in body or "question" not in body:
        raise ValueError("record takes a cleaned question")
    approval = body.get("approval") or {}
    yes = approval.get("approve") if isinstance(approval.get("approve"), int) else 0
    rule = standing.use(rule, now) or rule
    answer = {"choices": [yes], "labels": [body["options"][yes]["label"]], "text": "", "source": ALWAYS_SOURCE,
              "at": now, "rule": rule["id"], "because": standing.because(rule)}
    question = dict(body, id=new_id(), conv=str(conv or "main"), state="answered", created=now, updated=now, turn=turn,
                    expires=now, claimed=True, message=None, section=None, threads=[], answer=answer)
    if action:
        question["action"] = action
    if origin:
        question["origin"] = str(origin)[:160]
    _put(question, now)
    _announce(question)
    return question


def answered_by_rule(question):
    """Whether a standing rule answered this question, with no ask."""
    return (question.get("answer") or {}).get("source") == ALWAYS_SOURCE


def note(question_id, **fields):
    """Keep client bookkeeping on a question, like the Telegram message that shows it, without an event."""
    question = get(question_id)
    if question is None:
        return None
    question.update(fields)
    return question if _put(question, expect=question["state"]) else get(question_id)


def unsent(conv, surface, within=900, now=None):
    """Pending questions in conv asked in the last `within` seconds that `surface` has not shown yet."""
    now = time.time() if now is None else now
    return [q for q in pending(conv, now) if not q.get(surface) and not q.get("plain") and now - q["created"] <= within]


def unlinked(conv, within=900, now=None):
    """Pending questions in conv asked in the last `within` seconds that hang under no stored reply yet."""
    now = time.time() if now is None else now
    return [q for q in pending(conv, now) if not q.get("message") and now - q["created"] <= within]


def claim(conv, since, turn=None):
    """The question blocks a turn asked, each handed to one turn only: the ones tagged with its turn, or,
    for an untagged question, any asked in conv since the turn began."""
    blocks = []
    for question in listed(("pending",), str(conv or "main"), limit=10):
        if question.get("claimed"):
            continue
        mine = question.get("turn") == turn if question.get("turn") else question["created"] >= since - 1
        if not mine:
            continue
        question["claimed"] = True
        if not _put(question, expect="pending"):
            continue
        blocks += reversed(blocks_of(question))
    return list(reversed(blocks))


def blocks_of(question):
    """What the reply that asked carries: the card, or for a question in plain words only its command, and
    under a card that shows a command as root shortened, the whole of it."""
    if question.get("plain"):
        return [code_block(question, full_line(question))]
    approval = question.get("approval") or {}
    whole = approval.get("whole") or {}
    shown = {field["label"]: field["value"] for field in approval.get("fields") or []}
    texts = [field["value"] for field in whole.get("fields") or [] if is_command(field["label"]) and shown.get(field["label"]) != field["value"]]
    if approval.get("cut") and whole.get("body"):
        texts.append(whole["body"])
    return [public(question), *(code_block(question, text) for text in texts)]


def code_block(question, text):
    return {"kind": "code", "title": WORDS["whole"], "lang": "bash", "code": text, "question": question["id"]}


def full_line(question):
    """The command of a plain question as one line that says which machine it runs on."""
    return f"ssh {question['machine']} {shlex.quote(question['command'])}" if question.get("machine") else question["command"]


def asks(block):
    """Whether a block in a reply belongs to a question: its card, or the command asked about."""
    return isinstance(block, dict) and (block.get("kind") == "question" or block.get("kind") == "code" and bool(block.get("question")))


def put(reply, blocks):
    """The reply with the sentence of a plain question at its end, unless the last thing it asks is that."""
    for block in blocks or []:
        question = get(block["question"]) if asks(block) and block.get("question") else None
        if not question or not question.get("plain") or asks_it(reply, question):
            continue
        reply = (reply or "") + (" " if reply else "") + question["question"]
    return reply


def asks_it(text, question):
    """Whether the last question in a text is this one, in about the same words."""
    asked = [part for part in re.split(r"(?<=[.!?])\s+|\n+", str(text or "")) if part.rstrip(" \"'*)]").endswith("?")]
    wanted = set(_words(question.get("question")))
    return bool(asked and wanted) and len(wanted & set(_words(asked[-1]))) / len(wanted) >= ASKED_ALIKE


def link(message_id, source, meta):
    """db listener: a stored reply that carries a question block names the message the card hangs under."""
    if not isinstance(meta, dict):
        return
    for obj in meta.get("objects") or []:
        if not asks(obj):
            continue
        question = get(obj.get("question") if obj["kind"] == "code" else obj.get("id"))
        if question is None or question.get("message"):
            continue
        question["message"] = message_id
        question["source"] = source
        question["section"] = meta.get("section") or "diablo"
        question["threads"] = [t for t in meta.get("threads") or [] if isinstance(t, str)]
        question["persona"] = personas.of(meta.get("persona"))
        _put(question, expect=question["state"])


def asked_by(question):
    """The persona whose turn asked a question, from the question or the reply it hangs under; None
    when neither says, so the line is routed as usual."""
    if not question:
        return None
    found = personas.valid(question.get("persona"))
    if found is None and question.get("message"):
        stored = db.get_message(question["message"])
        found = personas.of_message(stored) if stored is not None else None
    return found


def whose(question):
    """The persona a question is from: whoever asked it, or the one its check-in is said by."""
    return asked_by(question) or parts.ask("persona asking", question) or personas.DIABLO


def counts_for(question, conv, persona):
    """Whether a yes on this question may be used by this assistant in this conversation. In a room with several assistants it is
    for the one that asked alone, and a yes from anywhere else is none there."""
    if not doors.room(conv) and not doors.room(question.get("conv")):
        return True
    return question.get("conv") == conv and whose(question) == personas.of(persona)


def theirs(question, window):
    """Whether a line heard in the window after a question of window's may answer this one. window None: the
    line came some other way, so it may."""
    return window is None or whose(question) == window


def answer_persona(question, text, addressed=None, spoken=False):
    """Who answers a line that answers a question: the one he addressed or named, else the persona
    who asked, so a "yes, dim the lights" minutes later still reaches whoever asked, whatever the
    subject; then the usual routing. spoken: the line came after a wake word or in a spoken
    follow-up, so the wake word in addressed decides whatever the subject."""
    if not addressed and not personas.named(text):
        asked = asked_by(question)
        if asked:
            return asked
    return personas.route(text, addressed, spoken=spoken)


def _change(question, state, now=None, expect=None, **fields):
    """Move a question to state and tell everyone. With expect, a question no longer in that state is left
    alone and None comes back."""
    question = dict(question, state=state, **fields)
    if expect is not None:
        if not _put(question, now, expect=expect):
            return None
    else:
        _put(question, now)
    _patch_message(question)
    _announce(question)
    return question


def _patch_message(question):
    def patched(meta):
        objects = meta.get("objects") or []
        found = [index for index, obj in enumerate(objects)
                 if isinstance(obj, dict) and obj.get("kind") == "question" and obj.get("id") == question["id"]]
        for index in found:
            objects[index] = public(question)
        return {**meta, "objects": objects} if found else None

    if question.get("message"):
        db.change_message_meta(question["message"], patched)


def _publish(question):
    if question.get("plain"):
        return
    event = {"kind": "question", "question": public(question)}
    if question.get("message"):
        event["message"] = question["message"]
        event["section"] = question.get("section") or "diablo"
    try:
        events.publish(event)
    except Exception:
        logger.exception("could not publish the question event")


def _announce(question):
    if question.get("plain"):
        return
    _publish(question)
    for listener in list(listeners):
        try:
            listener(question)
        except Exception:
            logger.exception("question listener failed")


class Refused(Exception):
    """The action would not take the answer, and nothing was written: the line to show him."""


def decision(question):
    """The decision behind the option he picked on a question that runs one."""
    picked, decisions = (question.get("answer") or {}).get("choices") or [], (question.get("action") or {}).get("decisions") or []
    if not picked or not 0 <= picked[0] < len(decisions):
        raise Refused("That did nothing.")
    return decisions[picked[0]]


def tell_parts(question):
    """A listener for the parts that are on (the "question" hook)."""
    for hook in parts.hooks("question"):
        try:
            hook(question)
        except Exception:
            logger.exception("question listener failed")


def cancel(conv=None, question_id=None, now=None, persona=None):
    """Withdraw one pending or parked question, or the newest pending one in conv. The question, or None. In a room with several
    assistants persona withdraws only what it asked itself."""
    mine = (lambda question: whose(question) == persona) if persona and doors.room(conv) else (lambda question: True)
    if question_id:
        question = get(question_id, now)
        if question is None or not (question["state"] == "pending" or question["state"] == "superseded" and question.get("parked")):
            return None
        if conv and question["conv"] != conv and not goes(question).get("anywhere") or not mine(question):
            return None
    else:
        found = [question for question in pending(conv, now) if mine(question)]
        if not found:
            return None
        question = found[0]
    return _change(question, "cancelled", now, parked=False) if question.get("parked") else _change(question, "cancelled", now)


def sweep(now=None):
    """Expire every pending question past its time. The expired ones."""
    now = time.time() if now is None else now
    gone = []
    for question in listed(("pending",), limit=200):
        if is_stale(question, now):
            gone.append(_change(question, "expired", now))
    return gone


def given(question, choices=None, text="", always=False):
    options = question.get("options") or []
    approval = question.get("approval") or {}
    if always:
        if not approval.get("always"):
            raise Problem(400, "this question cannot be answered always")
        try:
            said = [int(c) for c in choices or []]
        except (TypeError, ValueError):
            raise Problem(400, "choices are option numbers from 0")
        if said and said != [approval["approve"]]:
            raise Problem(400, "always goes with the option that says yes")
        if question.get("gate") and str(text or "").strip():
            raise Problem(400, "always goes with no words beside it")
        choices = [approval["approve"]]
    picked = []
    for value in choices or []:
        try:
            index = int(value)
        except (TypeError, ValueError):
            raise Problem(400, "choices are option numbers from 0")
        if not 0 <= index < len(options):
            raise Problem(400, f"there is no option {index}")
        if index not in picked:
            picked.append(index)
    text = _flat(text, TEXT_CHARS)
    if text and not question.get("allow_text"):
        raise Problem(400, "this question takes one of its options only")
    if len(picked) > 1 and not question.get("multi"):
        raise Problem(400, "this question takes one option")
    if not picked and not text:
        raise Problem(400, "pick an option or write an answer")
    return only_a_yes(question, picked, text) if question.get("gate") and text else (picked, text)


def only_a_yes(question, picked, text):
    """The answer to a card of hub/gate.py without its words when they say no more than its yes: "yes please" beside or
    instead of the pick. Any other word stays, and then the call does not run."""
    options, yes = question["options"], (question.get("approval") or {}).get("approve")
    if picked and picked != [yes]:
        return picked, text
    asked = " ".join([question["question"], options[yes]["label"]])
    if parse_reply(question, text) == [yes] or plainyes.read(text, asked=asked).said == "yes":
        return [yes], ""
    return picked, text


def choose(question, choices=None, text="", source="", now=None, always=False):
    """Record an answer on a pending question. Raises Problem with an HTTP status when it cannot count.

    always answers an approval that allows it with its yes option and keeps a standing rule for its
    kind and target, so the same approval is never asked again."""
    now = time.time() if now is None else now
    if question is None:
        raise Problem(404, "no such question")
    if barred(question):
        raise Problem(403, WORDS["paired"])
    if unspendable(question):
        raise Problem(403, WORDS["money"])
    if question["state"] == "pending" and is_stale(question, now):
        question = _change(question, "expired", now)
    if question["state"] != "pending":
        raise Problem(410 if question["state"] == "expired" else 409, f"that question is {question['state']}")
    options = question.get("options") or []
    approval = question.get("approval") or {}
    picked, text = given(question, choices, text, always)
    answer = {"choices": picked, "labels": [options[i]["label"] for i in picked], "text": text,
              "source": str(source or ""), "at": now, **there()}
    if always:
        answer["always"] = True
    fresh = get(question["id"], now) or question
    answered = _change(dict(fresh, picked=[]), "answered", now, expect="pending", answer=answer)
    if answered is None:
        current = get(question["id"], now) or question
        raise Problem(410 if current["state"] == "expired" else 409, f"that question is {current['state']}")
    if always:
        try:
            standing.add(approval["kind"], approval["target"], approval.get("detail") or "", approval.get("name") or "",
                         source=f"question {answered['id']}", now=now)
        except ValueError:
            logger.exception("could not keep the standing approval for %s", answered["id"])
    return answered


def heard(question, text, source="", now=None):
    """His next line after a plain question settles it: a clear yes or no answers it, any other line closes
    it with the reason, so no later yes can land on it. The question as it stands then, or None once it was settled meanwhile
    or when a yes from there may not count."""
    now = time.time() if now is None else now
    found = hears(question, text)
    answer = {"choices": [], "labels": [], "text": _flat(text, TEXT_CHARS), "source": str(source or ""), "at": now, "yes": found.said == "yes", **there()}
    if found.said == "yes" and unspendable(question):
        return None
    if found.said:
        return _change(question, "answered", now, expect="pending", answer=answer, **({"why": found.why} if found.why else {}))
    return _change(question, "cancelled", now, expect="pending", why=found.why)


def hears(question, text):
    """What a line of his says to a plain question (hub/plainyes.py), held against what its command touches."""
    from . import approval

    return approval.reads(text, [json.loads(key) for key in question.get("runs") or []], question["question"])


def astray(question, about="", to=None, skip=None, unheard=(), spoken=False):
    """Why a line of his cannot be meant for this plain question, or "". about is the text it replies to or
    the question it was heard after, to the persona he spoke to, skip the id the line is already stored under,
    unheard the ids of replies that are stored but not said to him yet. A spoken line answers a message the
    hub sent by itself only when that was said aloud or the line was heard right after it."""
    from . import approval, followup, heard as listening, origin

    asker = asked_by(question)
    reply = db.get_message(question["message"]) if question.get("message") else None
    if reply is None or not asks_it(reply["text"], question):
        return "he spoke before the question had reached him"
    cut = (reply.get("meta") or {}).get("cut_off")
    if reply["id"] in unheard or isinstance(cut, dict) and not asks_it(" ".join(cut.get("heard") or []), question):
        return "he spoke before he had heard the question to its end"
    meta = reply.get("meta") or {}
    place = meta.get("voice_place") or {}
    if spoken and listening.aloud(meta) == "part" and place.get("word") and \
            not asks_it(followup.first_words(reply["text"], int(place["word"])), question):
        return "only part of that reply was said, and the question was not in it"
    if spoken and not about and reply.get("source") not in approval.HIS and listening.aloud(reply.get("meta")) in (None, "none"):
        return "the question was written to him and not said, so his spoken line may be about something else"
    if to and asker and personas.valid(to) not in (None, asker):
        return "he was talking to the other one of you"
    if about and not asks_it(about, question) and " ".join(about.split()) not in " ".join(full_line(question).split()):
        return "he was answering something else"
    for message in db.messages_since(float(question["created"])):
        chat = (message.get("meta") or {}).get("chat")
        place = f"web-{chat}" if chat and chat not in ("scratch", MAIN) else MAIN
        if message["id"] <= reply["id"] or message["id"] == skip or place.startswith("web-") and place != question["conv"]:
            continue
        if origin.is_turn(message) or message.get("role") == "assistant" and "?" in str(message.get("text") or ""):
            return "something else was said after the question, so his line may be about that"
    return ""


def take_back(conv, text, now=None):
    """A no or a stop of his after he said yes to a plain question takes back what has not run yet."""
    from . import plainyes

    now = time.time() if now is None else now
    if not plainyes.takes_back(text):
        return
    for question in listed(("answered",), conv):
        answer = question.get("answer") or {}
        if question.get("plain") and answer.get("yes") and now - float(answer.get("at") or 0) <= TTL_S:
            _change(question, "answered", now, expect="answered", answer=dict(answer, yes=False), why=f"he took it back: {plainyes.quoted(text)}")


def close(question, why, now=None):
    """A plain question his line passed by: it is over, and why says so when Diablo tries the command."""
    return _change(question, "cancelled", now, expect="pending", why=why)


def reopen(question, now=None):
    """Put an answer back to pending when the turn that carried it failed, unless its time ran out. An
    Always that came with it is taken back too. A question in plain words is over then, since only the line
    right after it counts."""
    current = get(question["id"], now)
    if current is None or current["state"] != "answered":
        return current
    approval = current.get("approval") or {}
    if (current.get("answer") or {}).get("always") and approval.get("kind"):
        rule = standing.match(approval["kind"], approval["target"], approval.get("detail") or "")
        if rule is not None and rule.get("source") == f"question {current['id']}":
            standing.revoke(rule["id"], now)
    current.pop("answer", None)
    current.pop("why", None)
    forget_answer(current["id"])
    if current.get("plain"):
        return _change(current, "cancelled", now, expect="answered", why="the turn that carried his yes failed, so he has to be asked again") or get(question["id"], now)
    state = "expired" if is_stale(current, now) else "pending"
    return _change(current, state, now, expect="answered") or get(question["id"], now)


ANSWERS = "[answer to question "


def answer_line(question):
    """The structured line Diablo gets as the answer turn. One for a task card says which, since the hub
    asked it and not he."""
    about = question.get("about") or {}
    if not about:
        return _answer_line(question)
    return (f"{_answer_line(question)} The hub asked him this about the waiting task card \"{about.get('title') or ''}\" "
            f"({about.get('task')}): {question.get('question') or ''} Act on his answer and move the card on with update_task.")


def run_note(question):
    """A note for the turn that carries his yes to a plain question, with the command it covers. It goes beside
    the line and not into it, since the line is also read by the quick router."""
    if not question or not question.get("plain") or not (question.get("answer") or {}).get("yes"):
        return []
    where = f" on {question['machine']}" if question.get("machine") else ""
    return [f"[his yes covers one run of exactly this command{where}:\n{question['command']}\n]"]


def _answer_line(question):
    answer = question.get("answer") or {}
    labels = "; ".join(answer.get("labels") or [])
    text = answer.get("text") or ""
    if question.get("plain"):
        if not answer.get("yes"):
            return f"[answer to question {question['id']}: no, he said: {text}] Do not run that command."
        return f"[answer to question {question['id']}: yes, he said: {text}] Run that command now, once and unchanged, without asking again."
    if answer.get("always"):
        scope = scope_label(question.get("approval")) or "this"
        again = f" Call {question['gate']} again now with exactly the same arguments, once." if question.get("gate") else ""
        return (f"[answer to question {question['id']}: {labels}, always] He said yes for good: from now on the hub "
                f"approves this itself without asking him ({scope}).{again}")
    if question.get("gate") and labels and not text:
        yes = answer.get("choices") == [(question.get("approval") or {}).get("approve")]
        told = f"Call {question['gate']} again now with exactly the same arguments, once." if yes else f"Do not call {question['gate']} for this."
        return f"[answer to question {question['id']}: {labels}] {told}"
    if labels and text:
        return f"[answer to question {question['id']}: {labels}] He added: {text}"
    if labels:
        return f"[answer to question {question['id']}: {labels}]"
    return f"[answer to question {question['id']}, in his own words: {text}]"


def choice_block(question):
    """The block an answer message carries: the question, the options he picked, the ones he passed
    on and his own words. Each client draws it as it likes; clients skip kinds they do not know."""
    answer = question.get("answer") or {}
    chosen = set(answer.get("choices") or [])
    recommended = question.get("recommended")

    def option(index, raw):
        out = {"index": index, "label": raw.get("label") or ""}
        if raw.get("description"):
            out["description"] = raw["description"]
        if recommended == index:
            out["recommended"] = True
        return out

    options = [option(i, o) for i, o in enumerate(question.get("options") or []) if isinstance(o, dict)]
    block = {
        "kind": "choice",
        "question_id": question["id"],
        "header": question.get("header") or "Question",
        "question": question.get("question") or "",
        "picked": [o for o in options if o["index"] in chosen],
        "passed": [o for o in options if o["index"] not in chosen],
        "text": answer.get("text") or "",
        "source": answer.get("source") or "",
        "at": answer.get("at"),
    }
    if answer.get("always"):
        block["always"] = True
    return block


def forget_answer(question_id):
    """A message that answered a question that went back to pending no longer says what he picked."""
    def without(meta):
        objects = meta.get("objects") or []
        kept = [o for o in objects if not (isinstance(o, dict) and o.get("kind") == "choice"
                                            and o.get("question_id") == question_id)]
        return {**meta, "objects": kept} if len(kept) != len(objects) else None

    try:
        for message in db.answers_to(question_id):
            db.change_message_meta(message["id"], without)
    except Exception:
        logger.exception("could not take the choice block off the answers to %s", question_id)


def attach_answer(message_id, question):
    """Marks a stored message as the answer to a question, with its choice block."""
    def answered(meta):
        added = answer_meta(question)
        others = [o for o in meta.get("objects") or [] if not (isinstance(o, dict) and o.get("kind") == "choice")]
        return {**meta, "answers": added["answers"], "objects": others + added["objects"]}

    if question:
        db.change_message_meta(message_id, answered)


def answer_meta(question):
    """What a message that answers a question adds to its meta: the link and the choice block."""
    if not question:
        return {}
    if question.get("plain"):
        return {"answers": question["id"], "objects": []}
    return {"answers": question["id"], "objects": [choice_block(question)]}


def shown_text(question):
    """What the chat shows as his message for a tapped answer."""
    answer = question.get("answer") or {}
    labels = ", ".join(answer.get("labels") or [])
    if answer.get("always"):
        labels = WORDS["always_said"].format(labels=labels) if labels else WORDS["always"]
    text = answer.get("text") or ""
    if labels and text:
        return f"{labels}. {text}"
    return labels or text


WORDS = {
    "always": "Yes, and always allow it",
    "always_for": "Always {scope}",
    "picked": "Send my choices",
    "always_said": "{labels}, always",
    "whole": "The whole command",
    "paired": "Answer this one in Telegram or on an approved device.",
    "money": "This spends money. Answer it in the Diablo app.",
}
ALWAYS_WORDS = {"always", "altid"}
ALWAYS_WITH = set("""approve approved approves allow allowed do that this from now on for good ja go ahead""".split())
NOT_WORDS = {"not", "never", "no", "don't", "dont", "ikke", "aldrig", "nej", "ask", "asking", "but", "except", "only", "once"}


NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "first": 1, "second": 2, "third": 3, "fourth": 4,
    "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "en": 1, "to": 2, "tre": 3, "fire": 4,
}
FILLER = set("""the a an option number choice pick go with i'll ill take let's lets do say
choose please it one thanks thank you that's thats is yes ok okay sure and or i want would like
diablo sir answer""".split())
# A reply that is only a yes or a no picks the one option that begins with Yes or No, like "Yes, play the song", but for money.
SAYS = {"yes": {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "ja", "jo", "do it", "go ahead", "yes do it", "yes go ahead", "yes please"},
        "no": {"no", "nope", "nah", "nej", "don't", "dont", "no don't", "no dont", "don't do it", "dont do it"}}
NEGATIONS = plainyes.NEGATIONS
POLITE = {"please", "thanks", "thank", "you", "sir", "diablo", "milim", "then", "just", "oh", "well"}


_words = plainyes.split


def _action(label):
    """The word of an option that names what choosing it does: its first after a leading yes, like "send" in "Yes, send it"."""
    words = _words(label)
    return words[1] if words[:1] == ["yes"] and len(words) > 1 else (words[0] if words else "")


def parse_reply(question, text):
    """The option indices a short typed or spoken reply names, or None when it is not an answer."""
    options = question.get("options") or []
    words = _words(text)
    if not words or len(words) > REPLY_WORDS:
        return None
    normal = " ".join(words)
    for index, option in enumerate(options):
        if " ".join(_words(option["label"])) == normal:
            return [index]
    numbers = []
    counted = [w for w in words if w != "one"] if any(w.isdigit() or (w in NUMBER_WORDS and w != "one") for w in words) else words
    for word in counted:
        value = int(word) if word.isdigit() else NUMBER_WORDS.get(word)
        if word in ("to", "en", "fire") and len(words) > 1:
            value = None
        if value is not None:
            if not 1 <= value <= len(options):
                return None
            if value - 1 not in numbers:
                numbers.append(value - 1)
    rest = [w for w in words if not (w.isdigit() or w in NUMBER_WORDS or w in FILLER)]
    if numbers and not rest:
        if len(numbers) > 1 and not question.get("multi"):
            return None
        return numbers
    core = " ".join(w for w in words if w not in POLITE)
    for lead, said in SAYS.items():
        # Money is never spent on a bare yes: he says what he buys.
        if core in said and not (lead == "yes" and question.get("money")):
            named = [index for index, option in enumerate(options) if _words(option["label"])[:1] == [lead]]
            if len(named) == 1:
                return named
    said = [w for w in words if w not in FILLER]
    for index, option in enumerate(options):
        label = [w for w in _words(option["label"]) if w not in FILLER]
        if label and said == label:
            return [index]
    # A few words out of one option that keep its action, like "send it" for "Yes, send the message": never with a no in it,
    # never for an option that says no, and never without the word that names what it does, so "tonight" is no answer.
    said = [w for w in said if w not in POLITE]
    if said and not NEGATIONS.intersection(words):
        named = [index for index, option in enumerate(options)
                 if set(said) <= set(_words(option["label"])) and not NEGATIONS.intersection(_words(option["label"]))
                 and _action(option["label"]) in said]
        if len(named) == 1:
            return named
    return None


def says_always(question, text):
    """Whether a short typed or spoken reply answers this approval Always: "always", "yes, always",
    "always approve", "merge it, always". Never with a no or a limit in it, never past a few words."""
    approval = (question or {}).get("approval") or {}
    if not approval.get("always"):
        return False
    words = _words(text)
    if not words or len(words) > REPLY_WORDS or not ALWAYS_WORDS.intersection(words) or NOT_WORDS.intersection(words):
        return False
    options = question.get("options") or []
    yes = approval.get("approve")
    label = set(_words(options[yes]["label"])) if isinstance(yes, int) and 0 <= yes < len(options) else set()
    return all(w in FILLER or w in ALWAYS_WORDS or w in ALWAYS_WITH or w in label for w in words)


def parse_answer(question, text):
    """(option indices, always) a short reply names, or (None, False) when it is not an answer."""
    if says_always(question, text):
        return [question["approval"]["approve"]], True
    return parse_reply(question, text), False


def match_reply(conv, text, now=None):
    """The newest pending question in conv and the options this reply names, or (None, None)."""
    found = pending(conv, now)
    if not found:
        return None, None
    choices, _ = parse_answer(found[0], text)
    if choices is None:
        return None, None
    return found[0], choices


def spoken_text(question):
    """The question alone, to say aloud: the card shows the options, and a reply still names them by number or label."""
    return (question.get("question") or "").strip()


def numbered_text(question):
    """The question as plain text, for a client that cannot draw the card."""
    lines = [question.get("question") or ""]
    recommended = question.get("recommended")
    for index, option in enumerate(question.get("options") or []):
        mark = " (recommended)" if index == recommended else ""
        detail = f": {option['description']}" if option.get("description") else ""
        lines.append(f"{index + 1}. {option['label']}{mark}{detail}")
    lines.append("Reply with the number" + (", or in your own words." if question.get("allow_text") else "."))
    return "\n".join(lines)


def tool_text(question):
    if question.get("plain"):
        return (f"Kept as question {question['id']}, and nothing is shown to him but the whole command under your reply. Now ask him: end this turn with "
                f"a short reply whose last sentence is the question itself: {question['question']} Ask nothing after it. Only his very next line "
                "counts. A clear yes comes as a new turn that tells you to run the command, once and unchanged; after anything else it "
                "stays refused, and you ask again this way when he still wants it.")
    if answered_by_rule(question):
        scope = (question.get("approval") or {}).get("scope") or scope_label(question.get("approval")) or "this"
        return (f"Not asked: he already said always to this ({scope}), so the hub approved it: "
                f"{(question.get('answer') or {}).get('because') or ''} Go ahead with it now, without asking him, "
                "and say in a few words that his standing yes covered it.")
    return (f"Asked as question {question['id']}. The hub shows it to him with its options: a card in the apps, "
            "a keyboard on Telegram, the question alone read aloud on a spoken turn. End your turn now with at most one "
            "short line; do not repeat the question or the options. His answer comes as a new turn starting "
            f"[answer to question {question['id']}: ...]. It stays open until he answers: when he is away the hub asks him "
            "again once he is back, so never ask it again yourself. Withdraw it with cancel_question when it no longer matters.")


def call(name, arguments, conv, turn=None, persona=None, guard=""):
    """ask_user and cancel_question, for the api brain and for the MCP server when the hub is away."""
    if name == "ask_user":
        from .outside import noted

        try:
            return tool_text(ask(conv, arguments, turn=turn, persona=persona, written=True, **noted(arguments, guard or conv)))
        except ValueError as error:
            return f"not asked: {error}"
    if name == "cancel_question":
        done = cancel(conv, str(arguments.get("id") or "").strip() or None, persona=persona)
        return f"question {done['id']} withdrawn" if done else "no pending question to withdraw"
    return f"unknown tool {name}"


MAIL_TOOL = next((tool.name for tool in tools.LISTED if tool.approved), "")
HOST_TOOL = next((tool.name for tool in tools.LISTED if tool.shell == "host"), "ssh")

TOOLS = owner.fill_all([{
    "name": "ask_user",
    "description": (
        "Ask {owner} one question with two to four choices and wait for his pick, instead of "
        "asking in prose. Use it when a choice is genuinely his. The hub shows it wherever he is and reads it aloud on "
        "a spoken turn; his answer comes back as a new turn "
        "[answer to question <id>: <label>]. It stays open until he answers, and the hub asks him again when he is back, "
        "so never repeat it yourself. A new question goes first and an older one waits its turn: withdraw what no "
        "longer matters with cancel_question. "
        "For a command as root give only question and command: no card shows, you end your reply with the question and his next line answers it. "
        "The question says in everyday words what will happen for him, to what and where; a bare \"Do this?\", a command line or a tool's name is refused. "
        "Every option says what choosing it does, like \"Yes, play the song\" and \"No, I will do it myself\"; a bare Yes, No, OK, Do it or Cancel is refused."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "one sentence in everyday words, like Should I play your Liked Songs?"},
            "command": {"type": "string", "description": "a command as root, the whole line as you will run it, with full paths"},
            "machine": {"type": "string", "description": f"with command, the host {HOST_TOOL} gets"},
            "header": {"type": "string", "description": "a label of one to three words, like Ship it"},
            "options": {
                "type": "array",
                "minItems": 2,
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "description": "a few words naming what choosing it does, like Yes, play the song"},
                        "description": {"type": "string", "description": "one line on what this choice does"},
                    },
                    "required": ["label"],
                },
            },
            "recommended": {"type": "integer", "description": "the number of the option you would pick, from 1"},
            "multi_select": {"type": "boolean", "description": "he may pick more than one"},
            "allow_text": {"type": "boolean", "description": "false when only the options make sense"},
            "harmless": {"type": "boolean", "description": f"true only when every option is safe to take from a locked {fleet.by_role('desktop') or 'desktop'}, like which colour or which song; never for anything that spends, sends, deletes, ships or runs work"},
            "money": {"type": "boolean", "description": "his yes spends money"},
            "moot_after_min": {"type": "integer", "description": "only when the answer stops mattering by itself, like what time to wake him: minutes until then"},
            "approval": {
                "type": "object",
                "description": (
                    "When the question asks his yes to an action: what will be done, shown above the options. With kind "
                    "and target he may also answer Always, and from then on the hub approves that kind of action on that "
                    "one target itself: ask_user then answers at once that it is approved, and you go ahead."
                ),
                "properties": {
                    "kind": {"type": "string", "enum": list(standing.ASKED),
                             "description": "merge_pr: merging pull requests in one repo. send_mail: sending mail to one address. Leave it out for anything else"},
                    "target": {"type": "string", "description": "the one thing it acts on: the repo as owner/name, or the mail address"},
                    "name": {"type": "string", "description": "how he knows the target, like the person's name"},
                    "approve": {"type": "integer", "description": "the number of the option that says yes, from 1; the first when left out"},
                    "fields": {
                        "type": "array",
                        "maxItems": FIELDS_MAX,
                        "description": (f"what will be done, label and value: From ({' or '.join(localenv.mail_accounts()) or 'his account'}), "
                                        "To, Subject for a mail; Repo, Pull request, Title for a merge"),
                        "items": {"type": "object", "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
                                  "required": ["label", "value"]},
                    },
                    "body": {"type": "string",
                             "description": "the whole text that will be sent, word for word"
                                            + (f" as {MAIL_TOOL} gets it" if MAIL_TOOL else "") + "; he sees its first lines"},
                },
            },
        },
        "required": ["question"],
    },
}, {
    "name": "cancel_question",
    "description": "Withdraw a question of yours, or a due reminder's card he has dealt with, once it no longer matters, like when he answered or did it in other words. list_tasks gives the ids. Leave id out for your newest question.",
    "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}},
}])


def ask_tool(name, arguments, ctx):
    if ctx.ask is not None:
        return ctx.ask(name, arguments, ctx.conv)
    return call(name, arguments, ctx.conv, turn=ctx.turn, persona=ctx.persona, guard=ctx.guard)
