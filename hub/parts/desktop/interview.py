"""Questions another agent wants the owner to answer aloud, asked by Diablo one at a time at his desk.

The owner asked on 2026-12-09, after a T3 thread sent its questions to /v1/chat and nothing reached him:
"make Diablo ask me the questions so I can respond in natural language", and "that should be a
skill, that any bot should be able to use".

An agent posts an interview (POST /v1/interviews): who it is from, what it is about, the questions,
and optionally a file on the desktop box to save the answers in and a T3 thread to tell when done.
The loop (run) waits until he is free at his desk, the way new mail does (deskbox.free), then hands
the first question to the ears through voice.quiet say, so the question window opens after it. His
next line in the main conversation, spoken or typed, is the answer: run_chat hands it to answer()
before any brain sees it, and the reply says the next question with the window open again. Short
lines steer it: skip, later, repeat, cancel, and "also ..." adds to the last answer. A question
left unanswered for answer_s pauses the interview; it is asked again after retry_s. When every
question is settled the answers go to the file, the app gets a note, and the calling thread a message.

Settings: interview.enabled, interview.answer_s (600), interview.retry_s (600), interview.later_s
(1800), interview.expires_s (two days).
"""

import asyncio
import base64
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path

from ... import deskbox, gatekeeper, loops, parts, settings

log = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_INTERVIEW_STATE") or Path.home() / ".local" / "state" / "diablo" / "interviews.json")
KIND = "interview"
TICK_S = 5
MAX_QUESTIONS = 20
MAX_QUESTION_CHARS = 400
MAX_CONTEXT_CHARS = 4000
KEEP_DONE = 30
DEFAULTS = {"answer_s": 600, "retry_s": 600, "later_s": 1800, "expires_s": 2 * 86400}
OPEN = ("queued", "asking")
MAX_ANSWER_CHARS = 4000
SHORT = 7

ACKS = ("Noted.", "Got it.", "Thank you, sir.", "Understood.")
SKIP = re.compile(r"^(skip( (it|this|that)( one)?)?|next( question| one)?|pass|no idea|i (don't|do not) know|"
                  r"no answer|nothing( to say)?)$")
LATER = re.compile(r"^((ask( me)? )?(again )?later|not now|pause|stop( (the|these) (questions|interview))?( for now)?|"
                   r"enough( for now)?|let's stop|that's enough( for now)?|i'm busy|i am busy)$")
REPEAT = re.compile(r"^(repeat( (it|that|the question))?|again|say (it|that) again|what( was (it|the question))?|"
                    r"come again|pardon|sorry|what did you say|one more time)$")
CANCEL = re.compile(r"^(cancel( (it|the (questions|interview)))?|forget it|forget (the|these) questions|"
                    r"never mind the questions|drop (it|the (questions|interview)))$")
ADD = re.compile(r"^(and also|oh and|also|one more thing|and another thing)\b[\s,:.]*", re.IGNORECASE)

_lock = threading.Lock()
_finishing = set()


class Problem(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


def number(key):
    try:
        return max(float(settings.get(f"interview.{key}") or DEFAULTS[key]), 0.0)
    except (TypeError, ValueError):
        return float(DEFAULTS[key])


def enabled():
    return str(settings.get("interview.enabled") or "on").strip().lower() not in ("off", "false", "0", "no")


def load(path=None):
    try:
        found = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        return {"interviews": []}
    if not isinstance(found, dict) or not isinstance(found.get("interviews"), list):
        return {"interviews": []}
    return found


def save(state, path=None):
    path = Path(path or STATE)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)
    except OSError:
        log.exception("could not keep the interviews")


def update(change, path=None):
    """change(state) under one lock, written back. What change returns."""
    with _lock:
        state = load(path)
        out = change(state)
        save(state, path)
        return out


def plain(text, limit):
    return " ".join(str(text or "").split())[:limit]


def words(text):
    return " ".join(re.findall(r"[a-z0-9']+", str(text or "").lower().replace("’", "'")))


def create(body, now=None, path=None):
    """A new interview from the request body. The stored interview; the same client_id gives the earlier one."""
    now = time.time() if now is None else now
    questions = [plain(q, MAX_QUESTION_CHARS) for q in body.get("questions") or [] if plain(q, MAX_QUESTION_CHARS)]
    if not questions:
        raise Problem(400, "questions are needed")
    if len(questions) > MAX_QUESTIONS:
        raise Problem(400, f"at most {MAX_QUESTIONS} questions")
    target = body.get("save") or {}
    if target and not str(target.get("path") or "").strip():
        raise Problem(400, "save needs a path")
    if target and not str(target["path"]).strip().endswith(".md"):
        raise Problem(400, "answers are saved only to a Markdown file")
    notify = body.get("notify") or {}
    if notify and not (str(notify.get("thread_id") or "").strip() and str(notify.get("environment") or "").strip()):
        raise Problem(400, "notify needs thread_id and environment")
    client_id = plain(body.get("client_id"), 120)

    def add(state):
        if client_id:
            for found in state["interviews"]:
                if found.get("client_id") == client_id:
                    return found
        item = {
            "id": "iv" + uuid.uuid4().hex[:8],
            "client_id": client_id,
            "from": plain(body.get("from"), 80) or "another agent",
            "title": plain(body.get("title"), 80) or "a few things",
            "context": str(body.get("context") or "")[:MAX_CONTEXT_CHARS],
            "questions": [{"text": q, "answer": "", "state": "open"} for q in questions],
            "save": {"path": str(target["path"]).strip(), "heading": plain(target.get("heading"), 120)} if target else None,
            "notify": {"thread_id": str(notify["thread_id"]).strip(), "environment": str(notify["environment"]).strip()}
            if notify else None,
            "state": "queued",
            "index": 0,
            "created": now,
            "next_at": now,
            "asked_at": None,
            "started": False,
            "asks": 0,
            "saved": None,
            "told": None,
        }
        state["interviews"].append(item)
        return item

    return update(add, path)


def public(item):
    return {key: item.get(key) for key in ("id", "client_id", "from", "title", "questions", "save", "notify", "state",
                                           "index", "created", "asked_at", "saved", "told")}


def listed(path=None):
    return [public(item) for item in reversed(load(path)["interviews"])]


def get(interview_id, path=None):
    for item in load(path)["interviews"]:
        if item["id"] == interview_id:
            return public(item)
    return None


def asking(path=None, now=None):
    """The interview waiting on his answer right now, or None."""
    now = time.time() if now is None else now
    for item in load(path)["interviews"]:
        if item["state"] == "asking" and item.get("asked_at") and now - item["asked_at"] <= number("answer_s"):
            return item
    return None


def left(item):
    return sum(1 for q in item["questions"] if q["state"] == "open")


def current(item):
    return item["questions"][item["index"]]["text"] if item["index"] < len(item["questions"]) else ""


def as_question(text):
    text = text.strip()
    return text if text.endswith("?") else text.rstrip(".!") + "?"


def opening(item):
    """The line that starts or resumes an interview."""
    q = as_question(current(item))
    count = len(item["questions"])
    if not item.get("started"):
        many = "one question" if count == 1 else f"{count} questions"
        return (f"Sir, {item['from']} has {many} for you about {item['title']}. "
                f"Answer in your own words, or say skip, repeat or later. {'First' if count > 1 else 'Here it is'}: {q}")
    return f"Back to {item['title']}, sir. {left(item)} left. {q}"


def classify(text):
    """skip, later, repeat, cancel, add or answer, for one line he said."""
    said = words(text)
    if not said:
        return "repeat"
    if len(said.split()) <= SHORT:
        for name, pattern in (("cancel", CANCEL), ("later", LATER), ("repeat", REPEAT), ("skip", SKIP)):
            if pattern.match(said):
                return name
    if ADD.match(text.strip()):
        return "add"
    return "answer"


def advance(item):
    """Moves to the next open question. False when none is left."""
    for index, q in enumerate(item["questions"]):
        if q["state"] == "open":
            item["index"] = index
            return True
    item["index"] = len(item["questions"])
    return False


def waits(now=None, path=None):
    """Whether an interview asked him something a moment ago."""
    now = time.time() if now is None else now
    return any(i["state"] == "asking" and i.get("asked_at") and now - i["asked_at"] <= number("answer_s") for i in load(path)["interviews"])


def answer(text, now=None, path=None, rng=None, interview_id=None):
    """His line while an interview waits on him: {"interview", "reply", "say", "done"}, or None when no
    interview is asking. reply is what he hears first, say the question that follows with the window open."""
    now = time.time() if now is None else now
    pick = (rng.choice if rng else (lambda seq: seq[int(now) % len(seq)]))

    def step(state):
        if interview_id is not None:
            item = next((i for i in state["interviews"] if i["id"] == interview_id), None)
            if item is None:
                raise Problem(404, "no such interview")
            if item["state"] not in OPEN:
                raise Problem(409, f"the interview is {item['state']}")
            other = next((i for i in state["interviews"] if i["state"] == "asking" and i is not item), None)
            if other is not None:
                raise Problem(409, "another interview is asking him right now")
            item.update(state="asking", asked_at=now, started=True)
        else:
            item = next((i for i in state["interviews"] if i["state"] == "asking" and i.get("asked_at")
                         and now - i["asked_at"] <= number("answer_s")), None)
        if item is None:
            return None
        kind = classify(text)
        q = item["questions"][item["index"]]
        if kind == "repeat":
            item["asked_at"] = now
            return {"interview": item, "reply": "", "say": as_question(q["text"]), "done": False, "kind": kind}
        if kind == "later":
            item.update(state="queued", next_at=now + number("later_s"), asked_at=None)
            return {"interview": item, "reply": f"Of course. I'll ask the other {left(item)} later.", "say": "",
                    "done": False, "kind": kind}
        if kind == "cancel":
            item.update(state="cancelled", asked_at=None, ended=now)
            return {"interview": item, "reply": "Dropped. I'll tell them you passed.", "say": "", "done": True,
                    "kind": kind}
        if kind == "add":
            previous = next((p for p in reversed(item["questions"][:item["index"]]) if p["state"] == "answered"), None)
            extra = ADD.sub("", text.strip(), count=1).strip()
            if previous is not None and extra:
                previous["answer"] = f"{previous['answer']} {extra}".strip()[:MAX_ANSWER_CHARS]
                item["asked_at"] = now
                return {"interview": item, "reply": "Added.", "say": as_question(q["text"]), "done": False,
                        "kind": kind}
            kind = "answer"
        if kind == "skip":
            q["state"] = "skipped"
        else:
            q.update(state="answered", answer=" ".join(text.split())[:MAX_ANSWER_CHARS])
        q["at"] = now
        if advance(item):
            item["asked_at"] = now
            return {"interview": item, "reply": pick(ACKS), "say": as_question(current(item)), "done": False,
                    "kind": kind}
        item.update(state="done", asked_at=None, ended=now)
        return {"interview": item, "reply": "That was the last one, sir. Thank you.", "say": "", "done": True,
                "kind": kind}

    return update(step, path)


def answer_by_id(interview_id, text, skip=False, now=None, path=None):
    """An answer to the current question from the app or an agent. The same shape as answer()."""
    return answer("skip" if skip else text, now=now, path=path, interview_id=interview_id)


def cancel(interview_id, now=None, path=None):
    now = time.time() if now is None else now

    def step(state):
        item = next((i for i in state["interviews"] if i["id"] == interview_id), None)
        if item is None:
            raise Problem(404, "no such interview")
        if item["state"] in OPEN:
            item.update(state="cancelled", asked_at=None, ended=now)
        return item

    return update(step, path)


def markdown(item, now=None):
    """The answers as a Markdown section body."""
    now = time.time() if now is None else now
    day = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    lines = [f"Asked aloud by Diablo for {item['from']}, {day}. State: {item['state']}.", ""]
    for index, q in enumerate(item["questions"], 1):
        lines.append(f"### {index}. {q['text']}")
        lines.append("")
        if q["state"] == "answered":
            lines.append(q["answer"])
        elif q["state"] == "skipped":
            lines.append("Skipped.")
        else:
            lines.append("Not asked.")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def summary(item):
    answered = sum(1 for q in item["questions"] if q["state"] == "answered")
    skipped = sum(1 for q in item["questions"] if q["state"] == "skipped")
    return f"{answered} answered, {skipped} skipped, {left(item)} not asked"


def save_answers(item, call=None):
    """Writes the answers into the caller's file on the desktop box. {"ok", "path" or "why"}."""

    target = item.get("save")
    if not target:
        return {"ok": True, "path": None}
    payload = {"path": target["path"], "heading": target.get("heading") or f"## Interview: {item['title']}",
               "text": markdown(item)}
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    return (call or deskbox.call)(["save", encoded])


def report(item, saved):
    """The message for the app and the calling thread."""
    where = f" Saved to {saved['path']}." if saved.get("ok") and saved.get("path") else ""
    failed = f" Saving failed: {saved.get('why')}." if not saved.get("ok") else ""
    head = f"Interview \"{item['title']}\" for {item['from']} is {item['state']}: {summary(item)}.{where}{failed}"
    return head


def thread_message(item, saved):
    return (f"{report(item, saved)}\n\nInterview id {item['id']}. Answers:\n\n{markdown(item)}"
            f"\nFull record: GET /v1/interviews/{item['id']} on the hub.")


async def finish(item_id, deliver=None, call_tool=None, desk=None, path=None):
    """Saves, notes it in the app and tells the calling thread, once per interview, however many
    callers race to finish it."""

    with _lock:
        item = next((i for i in load(path)["interviews"] if i["id"] == item_id), None)
        if item is None or item.get("told") is not None or item_id in _finishing:
            return None
        _finishing.add(item_id)
    try:
        return await _finish(item, deliver, call_tool, desk, path)
    finally:
        _finishing.discard(item_id)


async def _finish(item, deliver, call_tool, desk, path):
    from ... import deliver as delivery

    t3link = parts.other("t3", "t3link")
    item_id = item["id"]
    saved = await asyncio.to_thread(save_answers, item, desk)
    text = report(item, saved)
    try:
        await (deliver or delivery.deliver)(text, KIND, client_id=f"interview-{item_id}-{item['state']}")
    except Exception:
        log.exception("interview %s: could not note it in the app", item_id)
    told = {"app": True, "thread": None}
    if item.get("notify") and (call_tool or t3link):
        try:
            await asyncio.to_thread(call_tool or t3link.call_tool, item["notify"]["environment"], "t3_thread_send",
                                    {"threadId": item["notify"]["thread_id"], "message": thread_message(item, saved),
                                     "mode": "auto"}, 30)
            told["thread"] = True
        except Exception as error:
            log.warning("interview %s: could not tell the thread: %s", item_id, error)
            told["thread"] = f"failed: {error}"[:200]

    def mark(state):
        for found in state["interviews"]:
            if found["id"] == item_id:
                found["saved"], found["told"] = saved, told
        done = [i for i in state["interviews"] if i["state"] not in OPEN and i.get("told") is not None]
        for old in done[:-KEEP_DONE]:
            state["interviews"].remove(old)

    update(mark, path)
    log.info("interview %s finished: %s", item_id, text)
    return text


def tick(now=None, path=None, desk=None, say=None):
    """Synchronous, in a worker thread: pauses an unanswered question, expires old interviews, and asks
    the next question when he is free at the desk. (asked line or None, ids to finish)."""
    now = time.time() if now is None else now
    finished = []

    def sweep(state):
        for item in state["interviews"]:
            if item["state"] in OPEN and now - item["created"] > number("expires_s"):
                item.update(state="expired", asked_at=None, ended=now)
            if item["state"] == "asking" and (not item.get("asked_at") or now - item["asked_at"] > number("answer_s")):
                item.update(state="queued", next_at=now + number("retry_s"), asked_at=None)
            if item["state"] not in OPEN and item.get("told") is None:
                finished.append(item["id"])
        if any(i["state"] == "asking" for i in state["interviews"]):
            return None
        return next((i for i in state["interviews"] if i["state"] == "queued" and i.get("next_at", 0) <= now), None)

    item = update(sweep, path)
    if item is None or not enabled():
        return None, finished
    where, why = (desk or deskbox.moment)(now)
    if where != "free":
        return None, finished
    line = opening(item)
    said = (say or (lambda text: gatekeeper.speak(text, KIND, "ask", persona="diablo", anew=True, now=now)))(line)
    if not said.get("ok"):
        log.info("interview %s: not asked: %s", item["id"], said.get("why"))
        return None, finished

    def asked(state):
        for found in state["interviews"]:
            if found["id"] == item["id"] and found["state"] == "queued":
                found.update(state="asking", asked_at=now, started=True, asks=found.get("asks", 0) + 1)

    update(asked, path)
    try:
        from ... import deliver

        deliver.store(line, KIND, meta={"pushed": not item.get("started"), "interview": item["id"]})
    except Exception:
        log.exception("interview %s: could not store the question", item["id"])
    log.info("interview %s: asked question %d", item["id"], item["index"] + 1)
    return line, finished


async def run(deliver=None):
    """The loop beside the hub: a look every few seconds."""
    while True:
        try:
            if any(i["state"] in OPEN or i.get("told") is None for i in load()["interviews"]):
                _, finished = await asyncio.to_thread(tick)
                for item_id in finished:
                    await finish(item_id, deliver)
        except Exception:
            log.exception("interview look failed")
        if not await loops.rest(TICK_S):
            return


_ends = set()


async def turn(text, source, section, client_id=None, found=None):
    """His answer to a question another agent asked through Diablo: kept with no brain turn, and the
    reply says the next question. None when no interview waits on him."""
    from ... import db, events, personas
    from ...origin import with_origin

    if found is None:
        found = await asyncio.to_thread(answer, text)
    if found is None:
        return None
    item = found["interview"]
    user_id = db.add_message(source, "user", text, with_origin({"section": section["id"], "client_id": client_id,
                                                                 "kind": KIND, "interview": item["id"]}))
    shown = "\n\n".join(part for part in (found["reply"], found["say"]) if part)
    reply_id = db.add_message(source, "assistant", shown or "Noted.", {
        "section": section["id"], "client_id": client_id, "backend": KIND, "kind": KIND, "interview": item["id"]})
    events.publish({"kind": "turn", "section": section["id"], "source": source, "state": "done", "id": reply_id})
    out = {"reply": found["reply"], "backend": KIND, "id": reply_id, "section": section["id"],
           "user_id": user_id, "objects": [], "threads": [], "persona": personas.DIABLO, "interview": item["id"]}
    if found["say"]:
        out["say"] = found["say"]
    if found["done"]:
        task = asyncio.create_task(finish(item["id"]))
        _ends.add(task)
        task.add_done_callback(_ends.discard)
    return out
