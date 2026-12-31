"""Whether he said yes to one risky action, read from the hub's own records, and used up once.

A yes is one of three things, and nothing the model says is any of them:

    his words     the message this turn answers, and any he sent since, stored as his by the hub. It has
                  to be an order that names the action: "merge 12 in lamp", "restart nginx with sudo".
                  A question, a condition or a no in it makes it no order.
    his answer    an ask_user question in this conversation, at most an hour old: one in plain words about
                  this very command that his next line said yes to, or a card whose approval showed the
                  action and whose yes he picked. A card the hub answered by a standing rule is not one.
    a standing    merge_pr for that repo (hub/standing.py), which is his own Always.
    approval

For a command as root the words he adds to a yes are read by hub/plainyes.py, and why() says what stood in
the way of it. For a merge or a delete any added word that could limit the yes voids it.

A yes covers one action once. What was used is a file in STATE/approvals-used, made with O_EXCL, so two
calls at once cannot both have it. A yes that cannot be marked as used does not count. The hub's database
is opened read only here, so this stays quick in a hook and cannot change a record. The one write is the count
of a standing approval, which gets a connection of its own (count).
"""

import contextlib
import hashlib
import json
import os
import re
import shlex
import sqlite3
import sys
import time
from pathlib import Path

from . import lockguard, plainyes, risky, shellread

HOUR_S = 3600
COUNT_WAIT_S = 0.2
KEEP_S = 2 * 24 * 3600
WHY_S = 3 * HOUR_S
SHOWN_CHARS = 300
WORDS_MAX = 600
HIS = ("voice", "phone", "web", "app", "desktop", "presence", "telegram")
MERGE = {"merge", "squash", "flet", "merg"}
DELETE = {"delete", "remove", "slet", "fjern"}
NOTHING = re.compile(
    r"\b(?:not|never|don'?t|doesn'?t|shouldn'?t|won'?t|can'?t|cannot|no|nope|stop|wait|hold|without|except|unless|if|when|whenever|once"
    r"|after|until|till|before|later|tomorrow|tonight|maybe|perhaps|almost|said|says|ask|asks"
    r"|ikke|aldrig|nej|vent|uden|undtagen|medmindre|hvis|når|efter|indtil|før|senere|måske|spørg)\b", re.I)
ALL = re.compile(r"\b(?:all|every|everything|both|any|alle|alt|begge)\b", re.I)
OPENERS = re.compile(
    r"^(?:(?:yes|yeah|yep|ok|okay|sure|please|now|then|so|and|just|go ahead and|go on and|go ahead|can you|could you|will you|would you|you can|you may"
    r"|i want you to|i'?d like you to|ja|jo|okay|så|og|bare|nu|kan du|vil du|du må|du kan|gerne|venligst|lige)\b[\s,:.!]*)+", re.I)
ASKING = re.compile(r"^(?:should|shall|do|does|did|is|are|was|were|has|have|what|why|how|who|where|which|skal|er|har|hvad|hvorfor|hvordan|hvem|hvor)\b", re.I)
REFUSING = re.compile(r"^\W*(?:no|nope|not|don'?t|never|wait|later|nej|ikke|aldrig|vent|senere)\b|\b(?:not now|ikke nu|later|senere)\b", re.I)
HOLDING = re.compile(r"^\W*(cancel|stop|skip|leave|keep|abort|deny|decline|reject|dismiss|annuller|lad|behold|afvis|afbryd)\b", re.I)
BETWEEN = {"pull", "request", "requests", "pr", "prs", "number", "no", "nr", "nummer", "s", "the", "repo", "repository", "its"}
IN = {"in", "on", "for", "from", "of", "i", "på", "til", "fra"}
FEEDS = re.compile(r"[$`<(]|\{\}|(?<!\|)\|(?!\|)|\bxargs\b|\bparallel\b")
HARMLESS = re.compile(r"^(?:-y|--yes|--noconfirm|--no-pager|--now|--no-ask-password|-n|-q|--quiet|-v|--verbose|-f|-r|-rf|-fr|-h)$")


def database(mode="ro", wait_s=3):
    """A connection of its own to the hub's database, which may not be open in this process."""
    opened = getattr(sys.modules.get("hub.db"), "_path", None)
    path = Path(opened or os.environ.get("DIABLO_HUB_DB") or Path(__file__).resolve().parent.parent / "diablo.db")
    conn = sqlite3.connect(f"file:{path}?mode={mode}", uri=True, timeout=wait_s)
    conn.row_factory = sqlite3.Row
    return conn


def given(action, conv, now=None, line=None):
    """The yes that covers this action and is not used yet, as a short name for it, or None. line is the whole
    command line it is part of and its machine (risky.line_of)."""
    now = time.time() if now is None else now
    talk, _, key = str(conv or "main").partition("|")
    conn = database()
    try:
        if action.kind == "merge" and standing(conn, action.where):
            return "standing"
        for source in his_words(conn, talk, key or "main", action, now) if not loose(action, line) else ():
            if not used(source, action):
                return source
        for source in his_answers(conn, talk, action, now, line):
            if not used(source, action):
                return source
    finally:
        conn.close()
    return None


def standing(conn, repo):
    return conn.execute("SELECT 1 FROM approval_rules WHERE kind = 'merge_pr' AND target = ? AND revoked IS NULL",
                        (repo.lower(),)).fetchone() is not None


def folder():
    return lockguard.STATE / "approvals-used"


def mark(source, action):
    """The name of the file that says this yes was used on this action. A message or a card may name several
    actions, and each of them is covered once."""
    return folder() / hashlib.sha256(f"{source}\n{action.key}".encode()).hexdigest()[:40]


def used(source, action):
    return mark(source, action).exists()


def spend(source, action, now=None):
    """Use the yes up. False when someone else just did."""
    if source == "standing":
        count(action.where)
        return True
    now = time.time() if now is None else now
    folder().mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(mark(source, action), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        return False
    for old in folder().iterdir():
        try:
            if now - old.stat().st_mtime > KEEP_S:
                old.unlink()
        except OSError:
            pass
    return True


def count(repo):
    """The standing rule's own count of what it allowed. The rule holds whether or not the count is kept, so a
    merge waits no longer than COUNT_WAIT_S for it."""
    try:
        with contextlib.closing(database("rw", COUNT_WAIT_S)) as conn, conn:
            conn.execute("UPDATE approval_rules SET uses = uses + 1, last_used = ? WHERE kind = 'merge_pr' AND target = ? AND revoked IS NULL",
                         (time.time(), repo.lower()))
    except Exception as error:
        print(f"diablo.approval could not count a standing approval: {error}", file=sys.stderr, flush=True)


def his_words(conn, talk, key, action, now):
    """The messages that order this action: the one this turn answers and those he sent since."""
    try:
        turn = json.loads(lockguard.turn_path(talk, key).read_text())
    except (OSError, ValueError):
        return
    first = turn.get("message") if isinstance(turn, dict) else None
    if not isinstance(first, int) or isinstance(first, bool):
        return
    rows = conn.execute("SELECT id, ts, source, role, text, meta FROM messages WHERE id = ? OR (id > ? AND ? = 'main' AND ts > ?) ORDER BY id",
                        (first, first, key if talk == "main" else "", now - HOUR_S)).fetchall()
    for row in rows:
        if row["role"] != "user" or not 0 <= now - row["ts"] + 5 <= HOUR_S:
            continue
        try:
            meta = json.loads(row["meta"] or "{}") or {}
        except ValueError:
            continue
        if row["source"] not in HIS and not in_chat_app(meta):
            continue
        if meta.get("answers") or meta.get("superseded_by") or meta.get("forwarded") or meta.get("voice") == "unchecked":
            continue
        if said_locked(meta):
            continue
        if orders(row["text"], action):
            yield f"message {row['id']}"


def in_chat_app(meta):
    """Whether he wrote it in a chat app of his, as only the hub says of a line (hub/origin.py, chat_app and posted)."""
    came = meta.get("origin")
    return isinstance(came, dict) and bool(came.get("app"))


def said_locked(meta):
    """Whether the screen he said it to was locked, as his line keeps it (hub/origin.py, with_screen)."""
    came = meta.get("origin")
    items = (came.get("attached") if isinstance(came, dict) else None) or ()
    return any(isinstance(each, dict) and each.get("kind") == "lock" and str(each.get("value") or "").startswith("Locked") for each in items)


def words(text):
    return re.findall(r"[a-z0-9æøåäöü]+", str(text or "").lower().replace("'s ", " ").replace("’s ", " "))


def sentences(text):
    return [part.strip() for part in re.split(r"(?<=[.!?;])\s+|\n+", str(text or "")) if part.strip()]


def orders(text, action):
    """Whether these words of his are an order for exactly this action."""
    from . import personas

    text = str(text or "").strip()
    if not text or len(text) > WORDS_MAX or NOTHING.search(text):
        return False
    for sentence in sentences(personas.strip_name(text)):
        plain = OPENERS.sub("", personas.strip_name(sentence)).strip()
        polite = len(plain) < len(sentence)
        if ASKING.match(plain) or sentence.endswith("?") and not polite:
            continue
        if action.kind == "merge" and merges(words(plain), action):
            return True
        if action.kind == "delete" and deletes(words(plain), action):
            return True
        if action.kind == "root" and runs(plain, action):
            return True
    return False


def spells(said, name):
    """The index right after name when these words start with it ("banner shell" is bannershell too), else 0."""
    wanted, joined = "".join(words(name)), ""
    for at, word in enumerate(said):
        joined += word
        if joined == wanted:
            return at + 1
        if not wanted.startswith(joined):
            return 0
    return 0


def merges(said, action):
    if not said or said[0] not in MERGE or ALL.search(" ".join(said)):
        return False
    names = (action.where, action.where.partition("/")[2])
    for at, word in enumerate(said):
        if word != action.what:
            continue
        rest = said[at + 1:]
        place = next((i for i, later in enumerate(rest) if later in IN), None)
        if place is not None:
            after = [later for later in rest[place + 1:] if later not in ("the", "repo")]
            if any(spells(after, name) for name in names):
                return True
            continue
        before = said[1:at]
        while before and before[-1] in BETWEEN:
            before = before[:-1]
        if any(before[start:] and spells(before[start:], name) == len(before[start:]) for start in range(len(before)) for name in names):
            return True
    return False


def deletes(said, action):
    things = {"project": ("project", "projektet", "projekt"), "thread": ("thread", "tråd", "tråden"),
              "worktree": ("worktree", "worktrees")}[action.thing]
    if not said or said[0] not in DELETE or ALL.search(" ".join(said)) or not any(thing in said for thing in things):
        return False
    rest = [word for word in said[1:] if word not in (*things, "the", "t3", "called", "named", "my", "den", "det", "der", "hedder")]
    names = [name for name in (action.title, action.what) if words(name)]
    return any(spells(rest[at:], name) for at in range(len(rest)) for name in names) and elsewhere(said, action.where) is None


def runs(sentence, action):
    said = words(sentence)
    if not {"sudo", "root"} & set(said) and "as admin" not in sentence.lower():
        return False
    wanted = [word for word in action.words if not HARMLESS.match(word)]
    if not wanted or any(mark in " ".join(wanted) for mark in (";", "|", "&", "$(", "\n", ">", "<")):
        return False
    missing = [word for word in wanted if not spoken(word, said)]
    if missing and not (missing == wanted[:1] and len(wanted) >= 3):
        return False
    if action.folder or action.where and not spoken(action.where, said):
        return False
    return elsewhere(said, action.where, action.words) is None


def spoken(word, said):
    return any(spells(said[at:], word) for at in range(len(said))) if words(word) else False


def elsewhere(said, host, command=()):
    """A machine of his that is named here and is not the one the action is on, or None. One the command
    itself names, such as the target of a ping, says nothing about where it runs."""
    from . import fleet

    for other in fleet.hosts():
        if other.lower() not in (host.lower(), *(() if host else {name.lower() for name in fleet.LOCAL})) and spoken(other, said):
            if not spoken(other, words(" ".join(command))):
                return other
    return None


def his_answers(conn, talk, action, now, line=None):
    """The cards he said yes to that showed this action."""
    rows = conn.execute("SELECT id, data FROM questions WHERE conv = ? AND state = 'answered' AND updated > ? ORDER BY updated DESC LIMIT 40",
                        (talk, now - HOUR_S)).fetchall()
    for row in rows:
        try:
            card = json.loads(row["data"])
        except ValueError:
            continue
        if not no_yes(card, action, now) and asked_for(card, action, line):
            yield f"question {row['id']}"


def asked_for(card, action, line=None):
    """Whether this question was about exactly this action. A question in plain words covers only the whole
    line it kept, so what a loop or a pipe feeds the command is held against it too. A card has to show the
    whole line when the command gets its words from elsewhere in it."""
    if card.get("plain"):
        return action.key in (card.get("runs") or []) and line is not None and tuple(line) == (card.get("command"), card.get("machine") or "")
    if not isinstance(card.get("approval"), dict) or not shows(card, action):
        return False
    return not loose(action, line) or line is not None and line[0] in shown_texts(card)


def loose(action, line=None):
    """Whether a command as root takes words or input from the rest of its line: a variable, a loop, a pipe,
    a file or xargs, which its own words do not tell."""
    return action.kind == "root" and bool(FEEDS.search(line[0] if line else " ".join(action.words)))


def shown_texts(card):
    approval = card["approval"]
    full = approval.get("whole") or approval
    texts = [str(text or "").strip() for text in (full.get("body"), *(field.get("value") for field in full.get("fields") or []))]
    return {text.strip().strip("`") for given in texts for text in (given, *given.splitlines(), *re.findall(r"`([^`]+)`", given))}


def no_yes(card, action, now):
    """Why a question he answered holds no yes of his that still counts for this action, or "". On a card his
    own pick has to be its yes. A button such as Stop nginx is a yes to a command that stops it, and a no to
    anything else."""
    approval, answer = card.get("approval"), card.get("answer")
    if not isinstance(answer, dict) or card.get("action") or card.get("about") or card.get("fixed") or card.get("paired") or card.get("gate"):
        return "that question did not ask for it"
    if card.get("plain"):
        if answer.get("source") not in HIS and not answer.get("chat_app"):
            return "that answer did not come from him"
    elif not isinstance(approval, dict) or approval.get("kind") not in (None, "", "merge_pr"):
        return "that question did not ask for it"
    elif answer.get("source") in ("", None, "always"):
        return "that answer did not come from him"
    if not 0 <= now - float(answer.get("at") or 0) + 5 <= HOUR_S:
        return "his answer is more than an hour old"
    if card.get("plain"):
        return "" if answer.get("yes") is True else card.get("why") or "he said no"
    yes = approval.get("approve")
    if not isinstance(yes, int) or answer.get("choices") != [yes]:
        return "he did not pick the option that says yes"
    label, added = " ".join(answer.get("labels") or []), str(answer.get("text") or "")
    holding = HOLDING.match(label)
    if not label or REFUSING.search(label) or holding and holding[1].lower() not in words(" ".join(action.words)):
        return f"the option he picked, {plainyes.quoted(label)}, is no yes to it"
    if action.kind != "root":
        return f"his answer has more to it: {plainyes.quoted(added)}" if NOTHING.search(added) else ""
    runs = [json.loads(action.key)]
    return plainyes.limit(added, asked_words(card, runs), " ".join([str(card.get("question") or ""), label]), machines()) or strange(added, runs)


def asked_words(card, runs):
    """The words of every command as root a card showed, so naming one of them alone is seen as a limit."""
    whole = (card.get("approval") or {}).get("whole") or {}
    texts = [*(field["value"] for field in whole.get("fields") or []), whole.get("body") or ""]
    out = []
    for text in texts:
        try:
            out += [one.words for one in risky.in_shell(text) if one.kind == "root"]
        except (shellread.Unreadable, risky.Unclear):
            continue
    return out or [shlex.split(run[3]) for run in runs]


def reads(text, runs, asked=""):
    """hub/plainyes.py on a whole line of his about these commands, each as its action's key holds it."""
    found = plainyes.read(text, [shlex.split(run[3]) for run in runs], asked, machines())
    other = strange(text, runs) if found.said == "yes" else ""
    return plainyes.Heard("", other) if other else found


def machines():
    from . import fleet

    return (*fleet.hosts(), *fleet.LOCAL)


def strange(text, runs):
    """A reason when his words name a machine of his that the commands neither run on nor name, or ""."""
    said = words(text)
    for run in runs:
        other = elsewhere(said, run[2], shlex.split(run[3]))
        if other:
            return f"he named another machine, {other}: {plainyes.quoted(text)}"
    return ""


ENDED = {"pending": "he has not answered yet", "expired": "the question ran out before he answered",
         "superseded": "a newer question took its place before he answered", "cancelled": "that question was withdrawn"}


def why(action, conv, now=None, line=None):
    """What stands between his last answers and this command as root, in a few words, or "" when nothing like it was asked."""
    now = time.time() if now is None else now
    conn = database()
    try:
        rows = conn.execute("SELECT id, state, data FROM questions WHERE conv = ? AND updated > ? ORDER BY updated DESC LIMIT 40",
                            (str(conv or "main").partition("|")[0], now - WHY_S)).fetchall()
    finally:
        conn.close()
    other = ""
    for row in rows:
        try:
            card = json.loads(row["data"])
        except ValueError:
            continue
        if not asked_for(card, action, line):
            other = other or differs(card, action, row["state"], now)
        elif row["state"] != "answered":
            return card.get("why") or ENDED.get(row["state"], "")
        else:
            return no_yes(card, action, now) or "his yes is used up, since one yes covers one run"
    return other


def differs(card, action, state, now):
    """What sets a command as root he did say yes to apart from this one, or ""."""
    if state != "answered" or no_yes(card, action, now):
        return ""
    here = action.where.lower()
    if card.get("plain"):
        runs = [json.loads(key) for key in card.get("runs") or []]
        places = {run[2] for run in runs if run[3] == json.loads(action.key)[3]}
        if places and here not in places:
            return f"his yes was for {' and '.join(sorted(place or 'this machine' for place in places))}, not for {here or 'this machine'}"
        return f"his yes was for another command, {shortened(card.get('command'))}, and this one differs"
    approval = card["approval"]
    whole = approval.get("whole") or {}
    if approval.get("cut") and not whole:
        return "the card held only the first part of its text, so the command in it could not be compared"
    shown = next((text for text in [*(field["value"] for field in whole.get("fields") or []), whole.get("body") or ""] if risky.AS_ROOT.search(text)), "")
    return f"his yes was for what the card showed, {shortened(shown)}, and this command, its machine or its folder differs" if shown else ""


def shortened(text):
    text = " ".join(str(text or "").split())
    return f"`{text}`" if len(text) <= SHOWN_CHARS else f"`{text[:SHOWN_CHARS]}...`"


def shows(card, action):
    approval = card["approval"]
    values = [str(field.get("value") or "") for field in approval.get("fields") or []]
    body = str(approval.get("body") or "")
    asked = str(card.get("question") or "")
    whole = "\n".join([asked, *values, body])
    if action.kind == "merge":
        if approval.get("kind") != "merge_pr" and not MERGE & set(words(" ".join([whole, *(card["answer"].get("labels") or [])]))):
            return False
        target = str(approval.get("target") or "").lower()
        names = {slug.lower() for slug in re.findall(r"(?<![\w/.-])[\w.-]+/[\w.-]+(?![\w/-])", whole)}
        repos = {target} if target else names
        numbers = set(re.findall(r"(?:#|\bpr\s+|\brequest\s+|/pull/)(\d+)\b", whole, re.I)) | {value.strip() for value in values if value.strip().isdigit()}
        if action.what not in numbers:
            return False
        if repos:
            return action.where in {repo.rstrip(".") for repo in repos}
        return spoken(action.where.partition("/")[2], words(whole))
    if action.kind == "delete":
        told = set(words(" ".join([whole, *(str(field.get("label") or "") for field in approval.get("fields") or []), str(card.get("header") or ""),
                                   *(card["answer"].get("labels") or [])])))
        if action.thing not in told or not told & DELETE:
            return False
        return re.search(rf"(?<![\w/~.-]){re.escape(action.what)}(?![\w/-])", whole) is not None and elsewhere(words(whole), action.where) is None
    full = approval.get("whole")
    if full:
        asked, values, body = full["question"], [field["value"] for field in full["fields"]], full["body"]
        whole = "\n".join([asked, *values, body])
    lines = [] if approval.get("cut") and not full else body.splitlines() + [body]
    ticked = re.findall(r"`([^`]+)`", asked + "\n" + body)
    for line in [*values, *lines, *ticked]:
        line = line.strip().strip("`")
        try:
            listed = [one for one in risky.in_shell(line) if one.kind == "root"]
        except (shellread.Unreadable, risky.Unclear):
            continue
        for one in listed:
            if [" ".join(word.split()) for word in one.words] != [" ".join(word.split()) for word in action.words]:
                continue
            if action.folder and one.folder != action.folder and not re.search(rf"(?<![\w/.-]){re.escape(action.folder)}(?![\w/.-])", whole):
                continue
            if one.where == action.where or not one.where and action.where and spoken(action.where, words(whole)):
                if elsewhere(words(whole), action.where, action.words) is None:
                    return True
    return False
