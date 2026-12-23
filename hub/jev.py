import contextvars
import queue
import threading
import time

import httpx

from . import owner, quick, settings, usage

# One kept-open connection for every Jev call: a fresh one per call cost about 80 ms of
# handshake (median 274 ms against 195 ms kept, 8 calls each, 2026-11-11).
_client = None
_client_lock = threading.Lock()
IDLE_S = 60
AGAIN_MS = 450
_used = {"at": 0.0}


def _http():
    global _client
    with _client_lock:
        if _client is None:
            _client = httpx.Client(timeout=10, limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120))
        return _client


def warm():
    """Opens the connection ahead of the first call, so that one pays no handshake either."""
    try:
        _http().head("https://openrouter.ai/api/v1/models", timeout=5)
    except httpx.HTTPError:
        pass


def ready():
    """He is talking, so Jev is asked in a moment: two connections are opened, for the call and its second copy,
    unless one was in use a moment ago. Never waited on."""
    now = time.monotonic()
    if now - _used["at"] < IDLE_S or not enabled() or not _key():
        return False
    _used["at"] = now
    for _ in range(2):
        threading.Thread(target=warm, daemon=True, name="jev-warm").start()
    return True


def enabled():
    return str(settings.get("jev.enabled") or "on").strip().lower() not in ("0", "off", "false", "no")


def again_s():
    """How long one call has before a second copy goes out beside it, None for never (jev.again_ms, 0 is off)."""
    try:
        ms = float(settings.get("jev.again_ms") or AGAIN_MS)
    except (TypeError, ValueError):
        ms = AGAIN_MS
    return ms / 1000 if ms > 0 else None


DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"
JEV_MODEL = "~typesafe/jev-latest"
DEFAULT_THRESHOLD = 0.7


def _key():
    key = settings.get("provider.openrouter.api_key")
    return str(key or "").strip()


def route(text, workspaces, threshold=None):
    """One batched jev call: where does this line belong, what kind of work is it.

    Returns {"workspace": id-or-"new", "tool_family": str, "confidence": float,
    "reason": str}. Fails open to the stream: jev never blocks a message.
    """
    threshold = threshold or float(settings.get("jev_threshold") or DEFAULT_THRESHOLD)
    key = _key()
    rows = [
        (w["id"], c)
        for w in workspaces
        for c in w["chats"]
    ]
    if not key or not rows:
        return {"workspace": "new", "tool_family": "other", "confidence": 1.0, "reason": "no jev key or no workspaces"}
    import time

    now = time.time()
    lines = []
    for ws_id, c in rows:
        age = int((now - (c["last_touched"] or now)) / 60)
        lines.append(
            f"workspace {ws_id}: chat {c['chat_id']} ({c['title']}), state {c['state']}, last touched {age} minutes ago"
        )
    state = (
        "The user typed one line in a stream. His workspaces and their state:\n"
        + "\n".join(lines)
        + "\n\nThe line: "
        + text
    )
    questions = {
        "workspace": {
            "type": "choice",
            "instructions": (
                "Which workspace does this line belong to, weighing how recently each"
                " was touched. A vague reference like 'the button' or 'make it bigger'"
                " with a stale trail of hours is NOT enough to file it anywhere; a"
                " clear mention of the workspace, its subject or its work is."
            ),
            "criteria": {
                **{
                    w["id"]: f"{w['name']}: "
                    + ", ".join(f"chat {c['chat_id']} ({c['title']}), state {c['state']}" for c in w["chats"])
                    for w in workspaces
                },
                "new": "none of these; the line is fresh talk or a brand new thing",
            },
        },
        "tool_family": {
            "type": "choice",
            "instructions": "What kind of work is this line",
            "criteria": {
                "build": "making or changing something in a project or app",
                "research": "reading, finding out, understanding something",
                "house": "the flat: lights, music, physical things",
                "question": "just asking, wants words back",
                "other": "anything else",
            },
        },
    }
    try:
        try:
            r = _http().post(
                DECISIONS_URL,
                json={"model": JEV_MODEL, "state": state, "questions": questions},
                headers={"Authorization": f"Bearer {key}"},
                timeout=12,
            )
        except httpx.HTTPError:
            usage.record("openrouter", JEV_MODEL, origin="jev", ok=False)
            raise
        usage.record_decision(JEV_MODEL, r, origin="jev")
        r.raise_for_status()
        answers = r.json().get("answers", {})
        ws_answer = answers.get("workspace", {})
        family = answers.get("tool_family", {})
        return {
            "workspace": str(ws_answer.get("choice") or "new"),
            "tool_family": str(family.get("choice") or "other"),
            "confidence": float(ws_answer.get("confidence") or 0.0),
            "reason": "jev",
        }
    except Exception:
        return {"workspace": "new", "tool_family": "other", "confidence": 0.0, "reason": "jev unreachable, staying in the stream"}



TIER_CRITERIA = {
    "fast": "chit-chat, thanks, a greeting, one simple light command, or a quick lookup or short question",
    "voice": "a status check, a reminder, or a lookup with more to it",
    "standard": "mail or calendar, math, an explanation, an order, a longer question",
    "chat": "fix, build or change something, or a hard problem; needs real thinking",
    "deep": "a long multi-step build or in-depth research",
}
WORK_CRITERIA = {
    "none": "not work for a coding agent: chat, a lookup, the lights, mail, a question Diablo can answer himself",
    "small_change": "a small fix or tweak to an existing app or project",
    "app_update": "update, rebuild or release an existing app",
    "big_work": "a larger feature, a redesign or several steps in an existing project",
    "new_project": "start a new app or project from scratch",
    "no_project": "a one-off script, experiment or in-depth research that needs a worker but no project",
}
def refers_criteria(labels):
    criteria = {"none": "a fresh line, not about anything on the card"}
    for label in labels:
        criteria[label] = f"about event {label} on the card"
    criteria["earlier"] = ("about something said or done before the card or not on it, like "
                           "'that document we talked about earlier': Diablo needs more context")
    return criteria


RUNNING_MAX = 4


def after_question(running):
    """For a line said while Diablo is still on earlier requests: does it build on one of them, correct it or
    ask about the same matter, or is it its own thing that can start at once ("separate")?"""
    running = [" ".join(str(r).split())[:160] for r in running if str(r).strip()][-RUNNING_MAX:]
    if not running:
        return None
    criteria = {"separate": ("a new thing of its own about something else, that does not need any of these to finish first, "
                             "even if it is the same kind of task, like opening a different program")}
    for index, said in enumerate(running):
        criteria[f"r{index + 1}"] = (f"builds on, corrects, narrows, repeats or points back to this one, which is still running, "
                                     f"or is about the same matter: \"{said}\". It, that, there, the program, the result: one "
                                     "answer has to cover both")
    return {"after": {"type": "choice", "criteria": criteria, "instructions": (
        "Diablo is still working on earlier requests. Does the new line go with one of them, "
        "or can it start at once on its own")}}


def ask(state, questions, key, timeout=None, origin="jev", again=None):
    """One Jev call: the choices with confidences and "ms", or None when it fails or is slow. again: after so many
    seconds without an answer a second copy goes out, and the first answer of the two counts."""
    timeout = timeout or float(settings.get("jev.timeout") or 2.5)
    if not again or again >= timeout:
        return _once(state, questions, key, timeout, origin)
    answers, started = queue.Queue(), time.monotonic()

    def left():
        return max(0.05, timeout - (time.monotonic() - started))

    def send():
        inside, budget = contextvars.copy_context(), left()

        def run():
            try:
                answers.put(inside.run(_once, state, questions, key, budget, origin))
            except Exception:
                answers.put(None)

        threading.Thread(target=run, daemon=True, name="jev").start()

    send()
    try:
        found = answers.get(timeout=again)
        waiting = 0
    except queue.Empty:
        send()
        found, waiting = None, 2
    while found is None and waiting:
        try:
            found = answers.get(timeout=left() + 0.05)
            waiting -= 1
        except queue.Empty:
            break
    return dict(found, ms=round((time.monotonic() - started) * 1000)) if found is not None else None


def _once(state, questions, key, timeout, origin):
    started = time.monotonic()
    try:
        try:
            r = _http().post(
                DECISIONS_URL,
                json={"model": JEV_MODEL, "state": state, "questions": questions},
                headers={"Authorization": f"Bearer {key}"},
                timeout=timeout,
            )
        except httpx.HTTPError:
            usage.record("openrouter", JEV_MODEL, origin=origin, ok=False)
            raise
        _used["at"] = time.monotonic()
        usage.record_decision(JEV_MODEL, r, origin=origin)
        r.raise_for_status()
        answers = r.json().get("answers", {})
    except Exception:
        return None
    out = {"ms": round((time.monotonic() - started) * 1000)}
    for name in questions:
        answer = answers.get(name) or {}
        out[name] = str(answer.get("choice") or "")
        out[f"{name}_confidence"] = float(answer.get("confidence") or 0.0)
    return out


def choose(state, questions, timeout=None, origin="jev", again=None):
    """ask() with the stored key, or None when Jev is turned off, has no key, fails or is slow."""
    if not enabled():
        return None
    key = _key()
    return ask(state, questions, key, timeout, origin=origin, **({"again": again} if again else {})) if key else None


def sure(answer, name, least):
    """The choice for one question when Jev is at least this sure of it, else ""."""
    return answer.get(name) or "" if answer and float(answer.get(f"{name}_confidence") or 0) >= least else ""


def decide(text, card="", labels=(), timeout=None, extra=None):
    """One jev call for a message: tier, a plain order if it is one (hub/quick.py), and its details.

    card is the short context from hub.context (room state and recent events with
    their age), so "dim it a bit" can be read against the last thing he did.
    Returns a dict of choices with confidences and "ms", or None when jev has no
    key, is slow or fails.
    """
    key = _key()
    if not key or not str(text or "").strip():
        return None

    questions = {
        "tier": {"type": "choice", "instructions": "How much brain does Diablo need for this new line", "criteria": TIER_CRITERIA},
        **quick.questions(),
        "work": {"type": "choice", "instructions": "Is this work to hand to a coding agent in T3 Code, and what kind", "criteria": WORK_CRITERIA},
        "refers_to": {"type": "choice", "instructions": (
            "Which earlier event the new line is about. Weigh the age: a minute ago is fresh, hours ago "
            "only counts when he clearly points back to it"), "criteria": refers_criteria(labels)},
    }
    questions.update(extra or {})
    state = (card.strip() + "\n\n" if card else "") + f"New line {owner.called()} said to his assistant Diablo: " + str(text)[:1200]
    out = ask(state, questions, key, timeout, again=again_s())
    if out is None:
        return None
    if out["tier"] not in TIER_CRITERIA:
        return None
    return out
