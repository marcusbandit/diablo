"""A question that waits on him in T3, asked at his desk: read there, put to him as a card, and answered there."""

import logging

from ... import parts, questions, tasks, watchlist
from .deskcards import CONV, KIND, OFFER_TTL_S, short

logger = logging.getLogger(__name__)

LINES = {
    "t3_asks": "It asks: {question}",
    "t3_option": "Option {number}, {label}",
    "t3_recommended": "{option}, recommended",
    "t3_which": "Which shall it be?",
}
TITLED = "{title} in T3"
NUMBERS = ("one", "two", "three", "four", "five", "six")


def still_waiting(thread_id):
    return any(w["thread_id"] == thread_id and w["state"] == "asking" for w in watchlist.running())


def read_request(env, thread_id):
    """The first pending question request of a thread: (request id, questions), or (None, reason)."""
    t3link = parts.other("t3", "t3link")
    if t3link is None:
        return None, "gone"
    listed = t3link.call_tool(env, "t3_pending_request", {"action": "list", "threadId": thread_id}, 15)
    ids = [str(i) for i in (listed or {}).get("requestIds") or []] if isinstance(listed, dict) else []
    if not ids:
        return None, "approval" if still_waiting(thread_id) else "gone"
    body = t3link.call_tool(env, "t3_pending_request", {"action": "read", "threadId": thread_id, "requestId": ids[0]}, 15)
    if isinstance(body, dict) and isinstance(body.get("request"), dict):
        body = body["request"]
    raw = (body or {}).get("questions") if isinstance(body, dict) else None
    out = []
    for question in raw if isinstance(raw, list) else []:
        if not isinstance(question, dict):
            continue
        clean = tasks.clean_ask(dict(question, options=[]))
        options = [o if isinstance(o, dict) else {"label": o} for o in question.get("options") or []]
        raw = [str(o.get("label") or "") for o in options if str(o.get("label") or "").strip()]
        if not clean or not raw:
            return None, "unread"
        if question.get("multiSelect") is True or question.get("multi") is True:
            return None, "multi"
        if len(raw) > len(NUMBERS):
            return None, "many"
        marked = [i for i, label in enumerate(raw) if tasks.RECOMMENDED.search(label)]
        out.append({"id": str(question.get("id") or question.get("question") or ""), "question": clean["question"],
                    "header": clean["header"], "raw": raw,
                    "labels": [short(tasks.RECOMMENDED.sub("", label), 60) for label in raw],
                    "recommended": marked[0] if marked else None})
    return (ids[0], out) if out else (None, "unread")


def read_out(question, asks=None):
    """The question with its options, numbered, to say aloud. asks opens it in place of LINES["t3_asks"]."""
    options = []
    for index, label in enumerate(question["labels"]):
        number = NUMBERS[index] if index < len(NUMBERS) else str(index + 1)
        option = LINES["t3_option"].format(number=number, label=label)
        options.append(LINES["t3_recommended"].format(option=option) if index == question.get("recommended") else option)
    asks = (asks or LINES["t3_asks"].format(question=question["question"])).rstrip()
    if not asks.endswith((".", "?", "!")):
        asks += "."
    return " ".join([asks] + [o + "." for o in options] + [LINES["t3_which"]])


def pick_block(action, index, now=None):
    """The card for question number index of the request, and the line that reads it out."""
    question = action["questions"][index]
    framed = questions.framed(question["question"], TITLED.format(title=action.get("title") or "A thread"))
    asked = questions.ask(CONV, {
        "header": question.get("header") or "T3", "question": framed, "allow_text": False,
        "options": [{"label": label} for label in question["labels"]], "recommended": question.get("recommended"),
    }, now=now, ttl_s=OFFER_TTL_S, action=dict(action, kind=KIND, checkin="t3_pick", index=index,
                                      recommended=question.get("recommended")), origin="checkin")
    return read_out(question, None if framed == question["question"] else framed), questions.public(asked)


def respond(env, thread_id, request_id, answers):
    t3link = parts.other("t3", "t3link")
    if t3link is None:
        return False
    try:
        t3link.call_tool(env, "t3_pending_request", {"action": "respond", "threadId": thread_id, "requestId": request_id,
                                                      "answers": answers}, 30)
    except Exception as error:
        logger.warning("check-in: answering %s on %s failed: %s", thread_id, env, error)
        return False
    return True
