"""Questions Diablo asks Marcus with choices: the ask_user tool.

A question has a short header, the question, two to four options (a label and a one line
description each), the option Diablo recommends, whether more than one may be picked, and
whether Marcus may answer in his own words instead. It lives in the questions table with an
id, in one conversation, and is in one of these states:

    pending      shown and waiting; at most one per conversation, a new one supersedes it
    answered     he picked; the answer is kept on it
    expired      nobody answered within its time: questions.ttl_s (an hour by default), or waiting.KEEP_S
                 for a question asked with ask_user, which the hub keeps open and asks again (hub/waiting.py)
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
"""

import hashlib
import json
import logging
import re
import secrets
import time

from . import db, events, personas, settings, standing

logger = logging.getLogger(__name__)

STATES = ("pending", "answered", "expired", "cancelled", "superseded")
TTL_S = 3600
MOOT_MAX_MIN = 36 * 60
QUESTION_CHARS = 300
HEADER_CHARS = 24
LABEL_CHARS = 48
DESCRIPTION_CHARS = 140
TEXT_CHARS = 1000
OPTIONS_MIN, OPTIONS_MAX = 2, 4
REPLY_WORDS = 8
FIELDS_MAX = 6
FIELD_LABEL_CHARS = 24
FIELD_VALUE_CHARS = 200
BODY_CHARS = 600
BODY_LINES = 12
MAIN = "main"
ALIKE = 0.7
PARKED_LIMIT = 50
ALWAYS_SOURCE = "always"

listeners = []


class Problem(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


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


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def clean(arguments, kinds=standing.ASKED):
    """The question as stored, from ask_user's arguments. Raises ValueError with a reason Diablo can act on."""
    arguments = arguments if isinstance(arguments, dict) else {}
    question = _flat(arguments.get("question"), QUESTION_CHARS)
    if not question:
        raise ValueError("the question is missing")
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
    recommended = recommended_index(arguments.get("recommended"), options)
    header = _flat(arguments.get("header"), HEADER_CHARS) or "Question"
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
    approval = clean_approval(arguments.get("approval"), options, multi, kinds)
    if approval:
        out["approval"] = approval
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


def clean_approval(raw, options, multi=False, kinds=standing.ASKED):
    """An approval block from ask_user's approval argument, or None. kinds are the standing kinds it may
    name; the brain may name only standing.ASKED, the hub's own mail handler any of standing.KINDS."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    if not isinstance(raw, dict):
        return None
    fields, seen = [], set()
    for entry in raw.get("fields") or []:
        if not isinstance(entry, dict) or len(fields) == FIELDS_MAX:
            continue
        label = _flat(entry.get("label"), FIELD_LABEL_CHARS)
        value = _flat(entry.get("value"), FIELD_VALUE_CHARS)
        if label and value and label.lower() not in seen:
            seen.add(label.lower())
            fields.append({"label": label, "value": value})
    body, cut = _body(raw.get("body"))
    approve = recommended_index(raw.get("approve"), options) if raw.get("approve") not in (None, "") else 0
    kind = str(raw.get("kind") or "").strip()
    found = standing.scope(kind, raw.get("target"), raw.get("detail") or "") if kind in kinds else None
    if kind == "send_mail" and not (found and body and "subject" in seen):
        raise ValueError("an approval to send a mail names one address as target, and shows its Subject in fields and "
                         "its whole text in body")
    if not (fields or body or found):
        return None
    out = {"fields": fields, "body": body, "cut": cut, "approve": approve, "always": bool(found and approve is not None and not multi)}
    if found:
        out.update(kind=found[0], target=found[1], detail=found[2],
                   name=_flat(raw.get("name"), standing.NAME_CHARS) or found[1])
    if kind == "send_mail":
        from . import mailtools

        out["digest"] = digest(raw.get("body"))
        out["fields"], out["account"] = mailtools.card_fields(fields, out["target"], out["name"])
    return out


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
    hangs on it, it stands for no task card, and nobody gave it a time of its own."""
    return question.get("conv") == MAIN and not any(question.get(key) for key in ("action", "about", "fixed"))


def stamp(question):
    """When he was last asked it."""
    return max(float(question.get("created") or 0), float(question.get("asked_at") or 0))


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
    approvals = [q.get("approval") or {} for q in (one, other)]
    return all(approvals[0].get(key) == approvals[1].get(key) for key in ("kind", "target", "fields", "body"))


def fits(labels):
    """Whether these options can be put on one question: two to four, still distinct once cut to length."""
    short = {_flat(label, LABEL_CHARS).lower() for label in labels} - {""}
    return len(short) == len(labels) and OPTIONS_MIN <= len(labels) <= OPTIONS_MAX


LET_GO = "Let it go"


def quiet_options(question):
    action = question.get("action") or {}
    options = question.get("options") or []
    every = list(range(len(options)))
    let_go = [i for i, option in enumerate(options) if isinstance(option, dict) and option.get("label") == LET_GO]
    if action.get("kind") == "reminder":
        return every
    if action.get("kind") == "proactive":
        checkin = action.get("checkin")
        if checkin in ("creatine", "t3_look"):
            return every
        if checkin == "t3_held":
            return let_go
        return every[1:2] if checkin in (None, "meal") else []
    return let_go if (question.get("about") or {}).get("let_go") else []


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
        }
    if question.get("answer"):
        out["answer"] = question["answer"]
    return out


turns = {}


def ask(conv, arguments, now=None, turn=None, ttl_s=None, action=None, origin="", kinds=standing.ASKED, persona=None,
        about=None):
    """Store a new pending question in conv; the pending ones there are superseded, except those the other
    persona asked. Raises ValueError.

    turn names the brain turn that asked, so only that turn's reply carries it; in the hub process it
    comes from turns, which the brain fills while a turn holds the conversation. ttl_s overrides
    questions.ttl_s. action, like {"kind": "mail", "id": 4, "decisions": ["approve", "deny"]}, makes an
    answer run that action (hub/deliver.py) instead of a brain turn. origin is where the turn that asked
    came from, as its turn file says, so a listener can tell a question asked at his desk. kinds are the
    standing approval kinds its approval block may name. about, {"task", "title"}, names the task card this
    question stands for (hub/waiting.py).

    An approval with no action that a standing rule covers is not asked: it comes back answered by the
    rule (answered_by_rule()), and nothing pending is touched."""
    now = time.time() if now is None else now
    body = clean(arguments, kinds)
    conv = str(conv or "main")
    turn = turn if turn is not None else turns.get(conv)
    approval = body.get("approval") or {}
    if approval.get("always") and not action:
        rule = standing.match(approval["kind"], approval["target"], approval.get("detail") or "")
        if rule is not None:
            return record(conv, body, rule, now=now, turn=turn, origin=origin)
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
    return [q for q in pending(conv, now) if not q.get(surface) and now - q["created"] <= within]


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
        blocks.append(public(question))
    return list(reversed(blocks))


def link(message_id, source, meta):
    """db listener: a stored reply that carries a question block names the message the card hangs under."""
    if not isinstance(meta, dict):
        return
    for obj in meta.get("objects") or []:
        if not isinstance(obj, dict) or obj.get("kind") != "question" or not obj.get("id"):
            continue
        question = get(obj["id"])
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
    from . import checkins

    return asked_by(question) or checkins.persona_of(question)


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
    message_id = question.get("message")
    if not message_id:
        return
    stored = db.get_message(message_id)
    if stored is None:
        return
    meta = stored.get("meta") or {}
    objects = meta.get("objects") or []
    changed = False
    for index, obj in enumerate(objects):
        if isinstance(obj, dict) and obj.get("kind") == "question" and obj.get("id") == question["id"]:
            objects[index] = public(question)
            changed = True
    if not changed:
        return
    meta["objects"] = objects
    with db._lock:
        db._conn.execute("UPDATE messages SET meta = ? WHERE id = ?", (json.dumps(meta), message_id))
        db._conn.commit()


def _publish(question):
    event = {"kind": "question", "question": public(question)}
    if question.get("message"):
        event["message"] = question["message"]
        event["section"] = question.get("section") or "diablo"
    try:
        events.publish(event)
    except Exception:
        logger.exception("could not publish the question event")


def _announce(question):
    _publish(question)
    for listener in list(listeners):
        try:
            listener(question)
        except Exception:
            logger.exception("question listener failed")


def cancel(conv=None, question_id=None, now=None):
    """Withdraw one pending or parked question, or the newest pending one in conv. The question, or None."""
    if question_id:
        question = get(question_id, now)
        if question is None or not (question["state"] == "pending" or question["state"] == "superseded" and question.get("parked")):
            return None
        if conv and question["conv"] != conv and (question.get("action") or {}).get("kind") != "reminder":
            return None
    else:
        found = pending(conv, now)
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
    return picked, text


def choose(question, choices=None, text="", source="", now=None, always=False):
    """Record an answer on a pending question. Raises Problem with an HTTP status when it cannot count.

    always answers an approval that allows it with its yes option and keeps a standing rule for its
    kind and target, so the same approval is never asked again."""
    now = time.time() if now is None else now
    if question is None:
        raise Problem(404, "no such question")
    if question["state"] == "pending" and is_stale(question, now):
        question = _change(question, "expired", now)
    if question["state"] != "pending":
        raise Problem(410 if question["state"] == "expired" else 409, f"that question is {question['state']}")
    options = question.get("options") or []
    approval = question.get("approval") or {}
    picked, text = given(question, choices, text, always)
    answer = {"choices": picked, "labels": [options[i]["label"] for i in picked], "text": text,
              "source": str(source or ""), "at": now}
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


def reopen(question, now=None):
    """Put an answer back to pending when the turn that carried it failed, unless its time ran out. An
    Always that came with it is taken back too."""
    current = get(question["id"], now)
    if current is None or current["state"] != "answered":
        return current
    approval = current.get("approval") or {}
    if (current.get("answer") or {}).get("always") and approval.get("kind"):
        rule = standing.match(approval["kind"], approval["target"], approval.get("detail") or "")
        if rule is not None and rule.get("source") == f"question {current['id']}":
            standing.revoke(rule["id"], now)
    current.pop("answer", None)
    forget_answer(current["id"])
    state = "expired" if is_stale(current, now) else "pending"
    return _change(current, state, now, expect="answered") or get(question["id"], now)


def answer_line(question):
    """The structured line Diablo gets as the answer turn. One for a task card says which, since the hub
    asked it and not he."""
    about = question.get("about") or {}
    if not about:
        return _answer_line(question)
    return (f"{_answer_line(question)} The hub asked him this about the waiting task card \"{about.get('title') or ''}\" "
            f"({about.get('task')}): {question.get('question') or ''} Act on his answer and move the card on with update_task.")


def _answer_line(question):
    answer = question.get("answer") or {}
    labels = "; ".join(answer.get("labels") or [])
    text = answer.get("text") or ""
    if answer.get("always"):
        scope = scope_label(question.get("approval")) or "this"
        return (f"[answer to question {question['id']}: {labels}, always] He said yes for good: from now on the hub "
                f"approves this itself without asking him ({scope}).")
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
    try:
        for message in db.answers_to(question_id):
            meta = message["meta"]
            objects = meta.get("objects") or []
            kept = [o for o in objects if not (isinstance(o, dict) and o.get("kind") == "choice"
                                                and o.get("question_id") == question_id)]
            if len(kept) != len(objects):
                meta["objects"] = kept
                db.set_message_meta(message["id"], meta)
    except Exception:
        logger.exception("could not take the choice block off the answers to %s", question_id)


def attach_answer(message_id, question):
    """Marks a stored message as the answer to a question, with its choice block."""
    stored = db.get_message(message_id)
    if stored is None or not question:
        return
    meta = dict(stored.get("meta") or {})
    added = answer_meta(question)
    meta["answers"] = added["answers"]
    meta["objects"] = [o for o in meta.get("objects") or [] if not (isinstance(o, dict) and o.get("kind") == "choice")] \
        + added["objects"]
    db.set_message_meta(message_id, meta)


def answer_meta(question):
    """What a message that answers a question adds to its meta: the link and the choice block."""
    if not question:
        return {}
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
    "always": "Always",
    "always_for": "Always {scope}",
    "always_said": "{labels}, always",
    "say_always": "Or say always, and I won't ask again.",
}
ALWAYS_WORDS = {"always", "altid"}
ALWAYS_WITH = set("""approve approved approves allow allowed do that this from now on for good ja go ahead""".split())
NOT_WORDS = {"not", "never", "no", "don't", "dont", "ikke", "aldrig", "nej", "ask", "asking", "but", "except", "only", "once"}


NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "first": 1, "second": 2, "third": 3, "fourth": 4,
    "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "en": 1, "to": 2, "tre": 3, "fire": 4,
}
SPOKEN_NUMBERS = ("One", "Two", "Three", "Four")
FILLER = set("""the a an option number choice pick go with i'll ill take let's lets do say
choose please it one thanks thank you that's thats is yes ok okay sure and or i want would like
diablo sir answer""".split())
WORD_RE = re.compile(r"[a-z0-9æøå']+")


def _words(text):
    return WORD_RE.findall(str(text or "").lower())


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
    said = [w for w in words if w not in FILLER]
    for index, option in enumerate(options):
        label = [w for w in _words(option["label"]) if w not in FILLER]
        if label and said == label:
            return [index]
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
    """The question with numbered options, to say aloud."""
    parts = [question.get("question") or ""]
    options = question.get("options") or []
    for index, option in enumerate(options):
        parts.append(f"{SPOKEN_NUMBERS[index]}, {option['label']}.")
    recommended = question.get("recommended")
    if isinstance(recommended, int) and 0 <= recommended < len(options):
        parts.append(f"I would pick {SPOKEN_NUMBERS[recommended].lower()}.")
    if (question.get("approval") or {}).get("always"):
        parts.append(WORDS["say_always"])
    return " ".join(p.strip() for p in parts if p.strip())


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
    if answered_by_rule(question):
        scope = (question.get("approval") or {}).get("scope") or scope_label(question.get("approval")) or "this"
        return (f"Not asked: he already said always to this ({scope}), so the hub approved it: "
                f"{(question.get('answer') or {}).get('because') or ''} Go ahead with it now, without asking him, "
                "and say in a few words that his standing yes covered it.")
    return (f"Asked as question {question['id']}. The hub shows it to him with its options: a card in the apps, "
            "a keyboard on Telegram, read aloud with numbers on a spoken turn. End your turn now with at most one "
            "short line; do not repeat the question or the options. His answer comes as a new turn starting "
            f"[answer to question {question['id']}: ...]. It stays open until he answers: when he is away the hub asks him "
            "again once he is back, so never ask it again yourself. Withdraw it with cancel_question when it no longer matters.")


def call(name, arguments, conv, turn=None, persona=None):
    """ask_user and cancel_question, for the api brain and for the MCP server when the hub is away."""
    if name == "ask_user":
        try:
            return tool_text(ask(conv, arguments, turn=turn, persona=persona))
        except ValueError as error:
            return f"not asked: {error}"
    if name == "cancel_question":
        done = cancel(conv, str(arguments.get("id") or "").strip() or None)
        return f"question {done['id']} withdrawn" if done else "no pending question to withdraw"
    return f"unknown tool {name}"


ASK_TOOL = {
    "name": "ask_user",
    "description": (
        "Ask Marcus one question with two to four choices and wait for his pick, the way a form does, instead of "
        "asking in prose. Use it when a choice is genuinely his. The hub shows it wherever he is and reads it aloud on "
        "a spoken turn; his answer comes back as a new turn "
        "[answer to question <id>: <label>]. It stays open until he answers, and the hub asks him again when he is back, "
        "so never repeat it yourself. A new question goes first and an older open one waits its turn: withdraw what no "
        "longer matters with cancel_question. After calling it, end your turn with at most one short line."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "one sentence ending in a question mark"},
            "header": {"type": "string", "description": "a label of one to three words, like Ship it or Model"},
            "options": {
                "type": "array",
                "minItems": 2,
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "description": "one to five words he can tap"},
                        "description": {"type": "string", "description": "one line on what this choice does"},
                    },
                    "required": ["label"],
                },
            },
            "recommended": {"type": "integer", "description": "the number of the option you would pick, from 1"},
            "multi_select": {"type": "boolean", "description": "true when he may pick more than one"},
            "allow_text": {"type": "boolean", "description": "false when only the options make sense; by default he may also answer in his own words"},
            "harmless": {"type": "boolean", "description": "true only when every option is safe to take from a locked banditbox, like which colour or which song; never for anything that spends, sends, deletes, ships or runs work"},
            "moot_after_min": {"type": "integer", "description": "only when the answer stops mattering by itself, like what time to wake him: minutes until then. The question leaves him then"},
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
                        "description": "what will be done, label and value: From (gmail or rosado), To, Subject for a mail; Repo, Pull request, Title for a merge",
                        "items": {"type": "object", "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
                                  "required": ["label", "value"]},
                    },
                    "body": {"type": "string", "description": "the whole text that will be sent, word for word as mail_send gets it; he sees its first lines"},
                },
            },
        },
        "required": ["question", "header", "options", "recommended"],
    },
}
CANCEL_TOOL = {
    "name": "cancel_question",
    "description": "Withdraw a question of yours, or a due reminder's card he has dealt with, once it no longer matters, like when he answered or did it in other words. list_tasks gives the ids. Leave id out for your newest question.",
    "parameters": {"type": "object", "properties": {"id": {"type": "string"}}},
}
