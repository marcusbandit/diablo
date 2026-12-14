"""Whether he said yes to one risky action, read from the hub's own records, and used up once.

A yes is one of three things, and nothing the model says is any of them:

    his words     the message this turn answers, and any he sent since, stored as his by the hub. It has
                  to be an order that names the action: "merge 12 in lamp", "restart nginx with sudo".
                  A question, a condition or a no in it makes it no order.
    his answer    an ask_user card in this conversation, at most an hour old, whose approval showed the
                  action and whose yes he picked. A card the hub answered by a standing rule is not one.
    a standing    merge_pr for that repo (hub/standing.py), which is his own Always.
    approval

A yes covers one action once. What was used is a file in STATE/approvals-used, made with O_EXCL, so two
calls at once cannot both have it. A yes that cannot be marked as used does not count. The hub's database
is opened read only here, so this stays quick in a hook and cannot change a record.
"""

import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from . import lockguard, risky, shellread

HOUR_S = 3600
KEEP_S = 2 * 24 * 3600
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
HARMLESS = re.compile(r"^(?:-y|--yes|--noconfirm|--no-pager|--now|--no-ask-password|-n|-q|--quiet|-v|--verbose|-f|-r|-rf|-fr|-h)$")


def database():
    opened = getattr(sys.modules.get("hub.db"), "_path", None)
    path = Path(opened or os.environ.get("DIABLO_HUB_DB") or Path(__file__).resolve().parent.parent / "diablo.db")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
    conn.row_factory = sqlite3.Row
    return conn


def given(action, conv, now=None):
    """The yes that covers this action and is not used yet, as a short name for it, or None."""
    now = time.time() if now is None else now
    talk, _, key = str(conv or "main").partition("|")
    conn = database()
    try:
        if action.kind == "merge" and standing(conn, action.where):
            return "standing"
        for source in his_words(conn, talk, key or "main", action, now):
            if not used(source, action):
                return source
        for source in his_answers(conn, talk, action, now):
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
    """The standing rule's own count of what it allowed. The rule holds whether or not the count is kept."""
    try:
        from . import db, standing as rules

        db.init() if db._conn is None else None
        rule = rules.match("merge_pr", repo)
        if rule:
            rules.use(rule)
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
        if row["role"] != "user" or row["source"] not in HIS or not 0 <= now - row["ts"] + 5 <= HOUR_S:
            continue
        try:
            meta = json.loads(row["meta"] or "{}") or {}
        except ValueError:
            continue
        if meta.get("answers") or meta.get("superseded_by"):
            continue
        if orders(row["text"], action):
            yield f"message {row['id']}"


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

    for other in fleet.FLEET:
        if other.lower() not in (host.lower(), *(() if host else {name.lower() for name in fleet.LOCAL})) and spoken(other, said):
            if not spoken(other, words(" ".join(command))):
                return other
    return None


def his_answers(conn, talk, action, now):
    """The cards he said yes to that showed this action."""
    rows = conn.execute("SELECT id, data FROM questions WHERE conv = ? AND state = 'answered' AND updated > ? ORDER BY updated DESC LIMIT 40",
                        (talk, now - HOUR_S)).fetchall()
    for row in rows:
        try:
            card = json.loads(row["data"])
        except ValueError:
            continue
        if said_yes(card, action, now) and shows(card, action):
            yield f"question {row['id']}"


def said_yes(card, action, now):
    """Whether this is an approval the model asked, and his own pick was its yes. A button such as Stop nginx
    is a yes to a command that stops it, and a no to anything else."""
    approval, answer = card.get("approval"), card.get("answer")
    if not isinstance(approval, dict) or not isinstance(answer, dict) or card.get("action") or card.get("about") or card.get("fixed"):
        return False
    if approval.get("kind") not in (None, "", "merge_pr") or answer.get("source") in ("", None, "always"):
        return False
    if not 0 <= now - float(answer.get("at") or 0) + 5 <= HOUR_S:
        return False
    yes = approval.get("approve")
    if not isinstance(yes, int) or answer.get("choices") != [yes]:
        return False
    label = " ".join(answer.get("labels") or [])
    holding = HOLDING.match(label)
    if holding and holding[1].lower() not in words(" ".join(action.words)):
        return False
    return bool(label) and not REFUSING.search(label) and not NOTHING.search(str(answer.get("text") or ""))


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
    lines = [] if approval.get("cut") else body.splitlines() + [body]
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
