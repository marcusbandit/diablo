"""The one list of what waits on the owner: the count in his apps and on the orb and the head of list_tasks.

listed() reads it from the questions and the task cards:

    question  a question Diablo asked with ask_user, also one a newer ask_user pushed aside
    request   a T3 thread with a pending question or approval
    held      a T3 thread the hub will not carry further without his word
    card      an update_task card in waiting

Beside those it holds what has an asker of its own and is still his to decide: a mail or purchase approval, a device
asking to pair and which project a new thread goes in. An offer or a check-in ("shall I put music on?") is news,
never in the list. A part that asks him aloud says in the hook `asked aloud` how far it is with each item.
"""

import hashlib
import re
import time

from . import db, events, origin, parts, personas, questions, tasks, watchlist

T3, OWN = "t3", "asks"
LET_GO = "Let go"
LEAD = r"(?:(?:no|nope|ok|okay|maybe|please|sir|just|well|thanks|thank you) )*"
TAIL = r"(?: (?:please|thanks|thank you|sir|for now|then))*"
LET_GO_RE = re.compile(
    LEAD + r"(?:let (?:it|that|this) go|forget (?:about )?(?:it|that|this)|drop (?:it|that)|never ?mind(?: (?:it|that))?"
    r"|skip (?:it|that|this)|leave it(?: be)?)" + TAIL)

TOPIC_S = 300
WORD_RE = re.compile(r"[a-z0-9æøå']+")
COMMON = set("""about after also asks been before check does from have into it's just like more need needs next
only open please shall should some than that the them then there this through under update waiting waits want were
what when where which will with would your you""".split())

_shown = {"needs": None}


def is_let_go(text):
    return bool(LET_GO_RE.fullmatch(" ".join(personas.words(text))))


def digest(text):
    return hashlib.sha256(" ".join(str(text or "").lower().split()).encode()).hexdigest()[:10]


def card_key(card):
    ask = card.get("ask") or {}
    if ask.get("id") and str(card.get("source") or "").startswith("t3:"):
        return f"{card['id']}:{ask['id']}"
    return f"{card['id']}:{digest(ask['question']) if ask else 'bare'}"


def items(now=None):
    """Everything that waits on him, oldest first, read fresh from the stores."""
    now = time.time() if now is None else now
    out = [{"key": f"question:{q['id']}", "id": q["id"], "kind": "question", "switch": OWN, "title": q.get("header") or "",
            "text": q.get("question") or "", "since": q["created"], "question": q} for q in questions.unanswered(now)]
    asked = list(out)
    for card in db.list_tasks(("waiting",), limit=200):
        ask = card.get("ask") or {}
        kind = "card"
        if str(card.get("source") or "").startswith("t3:"):
            kind = {"asking": "request", "held": "held"}.get(watchlist.state(card["id"]))
            if kind is None or (kind == "held" and not ask):
                continue
        else:
            same = next((q for q in asked if ask and questions.repeats(ask, q["question"])), None)
            if same is not None:
                same.setdefault("cards", []).append(card["id"])
                continue
        out.append({"key": card_key(card), "id": card["id"], "kind": kind, "switch": OWN if kind == "card" else T3,
                    "title": card.get("title") or "", "text": ask.get("question") or card.get("step") or "",
                    "since": float(card.get("updated_at") or now), "card": card})
    return sorted(out, key=lambda item: (item["since"], item["id"]))


def aloud():
    """What became of the items asked aloud, by their key: when each was first seen, its question and whether that is over."""
    return {key: record for found in parts.hooks("asked aloud") for key, record in found().items()}


def others(now=None):
    for question in questions.pending(None, now):
        if questions.waits(question) or question.get("plain") or question.get("about") or str(question.get("conv") or "").startswith("web-"):
            continue
        if not any(offer(question) for offer in parts.hooks("only an offer")):
            yield question


def block(question):
    return dict(questions.public(question), state="pending", conv=question.get("conv"), section=question.get("section"),
                message=question.get("message"))


def listed(now=None):
    """Everything with an action or a decision still open for him: {id, kind, title, text, since} per item,
    and the question itself for a question. One he just answered is off it while the turn that carries his
    answer runs, and back when that turn fails."""
    records = aloud()
    out = []
    for item in items(now):
        record = records.get(item["key"]) or {}
        if not record.get("settled") and (questions.get(record.get("question") or "", now) or {}).get("state") == "answered":
            continue
        since = min(item["since"], float(record.get("first_at") or item["since"]))
        need = {"id": item["id"], "kind": "question" if item["kind"] == "question" else "task",
                "title": item["title"], "text": item["text"], "since": since}
        if item["kind"] == "question":
            need["question"] = block(item["question"])
            if item.get("cards"):
                need["cards"] = item["cards"]
        out.append(need)
    out += [{"id": q["id"], "kind": "question", "title": q.get("header") or "", "text": q.get("question") or "",
             "since": q["created"], "question": block(q)} for q in others(now)]
    return sorted(out, key=lambda need: (need["since"], need["id"]))


def announce(now=None):
    """Publishes the list when it changed, and returns it."""
    found = listed(now)
    if found != _shown["needs"]:
        _shown["needs"] = found
        events.publish({"kind": "needs", "needs": found})
    return found


def asked(now=None):
    """Whether a question is already in front of him, on a card or aloud."""
    return any(hook(now) for hook in parts.hooks("asking him"))


def on_question(question):
    announce()


def let_go(task_id, now=None):
    card = db.get_task(task_id)
    if card is None:
        raise questions.Problem(404, "no such task")
    if card.get("state") != "waiting":
        raise questions.Problem(409, "This is no longer waiting on you.")
    if not str(card.get("source") or "").startswith("t3:"):
        tasks.save(task_id, {"state": "done", "step": LET_GO}, now)
    elif not parts.ask("let go", task_id, now):
        raise questions.Problem(409, "This can only be answered in T3.")
    announce()


def significant(text):
    return {w for w in WORD_RE.findall(str(text or "").lower()) if len(w) > 3 and w not in COMMON}


def just_talked(item, now, within=TOPIC_S):
    """Whether a turn in the last TOPIC_S, or within, was about this very thing: it carried the question, or most of the
    words that name it."""
    named = significant(item["title"] if item.get("card") else item["text"])
    enough = max(min(2, len(named)), -(-len(named) // 2))
    for message in db.messages_since(now - within):
        if message.get("ts") is None or message["ts"] > now or not origin.is_turn(message):
            continue
        carried = (message.get("meta") or {}).get("objects") or []
        if any(isinstance(o, dict) and o.get("id") == item["id"] for o in carried):
            return True
        if named and len(named & significant(message.get("text"))) >= enough:
            return True
    return False
