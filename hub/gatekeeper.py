"""The one gate in front of him: everything Diablo sends unasked is spoken, shown, pinged, bundled or dropped here.

Three roads lead to him and each asks first. deliver.deliver() asks rule() before a message is stored, speak() says a line at his
desk, and ping() makes his phone ring. The order is the same for all of them:

    urgent    a wake-up, the guard in his room, a code, a device that wants in, or whatever its sender calls urgent: it passes
    answers   what he asked for, in the chat or in a chat app: shown, whatever the hour
    drop      the same words of the same kind within REPEAT_S
    bundle    he is asleep: a message is kept, a line at the desk is refused and a ping goes unsent
    place     what he can only do at home waits until he is there. Whoever sends something he has to act on says what it takes
              (need, an athome.Need) and is told with wait_for() before he is
    the rest  passes. A line at the desk also waits for guests, a stream and GAP_S after the last one

Whether he is asleep is what the parts say (the "asleep" hook). Nobody knowing counts as awake, so nothing is kept back on a guess.

What was kept goes out once he is up, in flush(): one thing as itself, several as one message with a line each and all their
cards. The parts are told ("told together"), so what they add of their own, such as the ping of a reminder, comes once too. A
message the app ties to something of its own, such as a schedule, is never merged, it only waits. STATE holds what is
kept, so a restart loses none of it.

deliver.py and deskbox.py put their own way to him here (out, desk), so this imports neither. Every ruling is written down with its
reason in LOG, and GET /v1/gatekeeper reads the newest back.
"""

import asyncio
import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import athome, parts

logger = logging.getLogger(__name__)

FOLDER = Path.home() / ".local" / "state" / "diablo"
STATE = Path(os.environ.get("DIABLO_GATEKEEPER_STATE") or FOLDER / "gatekeeper.json")
LOG = Path(os.environ.get("DIABLO_GATEKEEPER_LOG") or FOLDER / "gatekeeper.jsonl")
SPEAK, SHOW, PING, BUNDLE, DROP = "speak", "show", "ping", "bundle", "drop"
URGENT = ("guard", "device", "pair_ask")
TOLD_APART = ("reminder",)
LOOSE_META = {"pushed", "persona", "brought", "did"}
REPEAT_S = 30 * 60
GAP_S = 20
KEEP_MOST_S = 14 * 3600
UP_S = 60
LOOK_S = 20
TOLD_MOST = 200
LINE_CHARS = 280
LOG_CHARS = 80
LOG_BYTES = 512 * 1024
ASLEEP = "he is asleep"
ELSEWHERE = "away"

LINES = {"many": "While you slept:"}

out = desk = None
_lock = threading.RLock()
_said = {}
_flushing = asyncio.Lock()


@dataclass(frozen=True)
class Ruling:
    way: str
    why: str = ""
    earlier: int | None = None


def load():
    try:
        found = json.loads(STATE.read_text())
    except (OSError, ValueError):
        found = {}
    found = found if isinstance(found, dict) else {}
    return {"held": found.get("held") or [], "told": found.get("told") or [], "sent": found.get("sent") or [],
            "spoken_at": float(found.get("spoken_at") or 0)}


def update(change):
    with _lock:
        state = load()
        out = change(state)
        try:
            STATE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STATE.with_suffix(".tmp")
            tmp.write_text(json.dumps(state))
            tmp.replace(STATE)
        except OSError:
            logger.exception("could not keep what waits for him")
        return out


def log(way, kind, text, why="", now=None):
    """Writes a ruling down, once while it stays the same: a line that is refused is tried again every few seconds."""
    now = time.time() if now is None else now
    text = " ".join(str(text or "").split())[:LOG_CHARS]
    with _lock:
        if way != PING and _said.get((kind, text)) == (way, why):
            return
        if len(_said) >= TOLD_MOST:
            _said.clear()
        _said[(kind, text)] = (way, why)
        logger.info("gatekeeper: %s a %s: %s", way, kind, why or "nothing against it")
        try:
            LOG.parent.mkdir(parents=True, exist_ok=True)
            if LOG.exists() and LOG.stat().st_size > LOG_BYTES:
                LOG.replace(LOG.with_suffix(".jsonl.old"))
            with open(LOG, "a") as handle:
                handle.write(json.dumps({"ts": now, "way": way, "kind": kind, "why": why, "text": text}) + "\n")
        except OSError:
            logger.exception("could not write down what the gatekeeper ruled")


def rulings(limit=50):
    """The newest rulings, newest first."""
    try:
        lines = LOG.read_text().splitlines()[-max(1, int(limit)):]
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def asleep(now=None):
    """Whether a part knows that he sleeps right now."""
    for hook in parts.hooks("asleep"):
        try:
            if hook(now):
                return True
        except Exception:
            logger.exception("could not tell whether he is asleep")
    return False


def wait_for(need, now=None, ask=False, desk=None):
    """The one place that says whether he can do a thing where he is: None when he can, else where he is (athome.wait_for). ask may
    wait for his phone, so off the loop. desk: whether the sender sees him at his desk."""
    if need is None:
        return None
    try:
        return athome.wait_for(need, now, ask, desk)
    except Exception:
        logger.exception("could not tell whether he can do it where he is")
        return {"state": athome.UNKNOWN, "why": "it could not be told where he is", "moving": False, "sure": False}


def key_of(kind, text):
    return hashlib.sha1(f"{kind}|{' '.join(str(text or '').lower().split())}".encode()).hexdigest()[:20]


def told_before(state, kind, text, now):
    """The newest record of these very words, told a moment ago, or None."""
    key = key_of(kind, text)
    return next((each for each in reversed(state["told"]) if each["key"] == key and 0 <= now - each["at"] < REPEAT_S), None)


def note_told(kind, text, now=None, message=None):
    now = time.time() if now is None else now

    def noted(state):
        state["told"] = [*state["told"], {"key": key_of(kind, text), "at": now, "id": message}][-TOLD_MOST:]

    update(noted)


def rule(text, kind, urgent=False, answer=False, client_id=None, now=None, asks=False):
    """How a message may reach him. asks: a question hangs on it, which may have the words of one about something else.
    Blocking, so off the loop."""
    now = time.time() if now is None else now
    state = load()
    if client_id and (client_id in state["sent"] or any(each.get("client_id") == client_id for each in state["held"])):
        return Ruling(BUNDLE, "it is kept already" if client_id not in state["sent"] else "it went out with others")
    if urgent or kind in URGENT:
        return Ruling(PING, "urgent")
    if answer:
        return Ruling(SHOW, "he asked for it")
    if kind not in TOLD_APART and not asks:
        before = told_before(state, kind, text, now)
        if before:
            return Ruling(DROP, "the same words went out a moment ago", before.get("id"))
        if any(each["kind"] == kind and each["text"] == text for each in state["held"]):
            return Ruling(DROP, "the same words are kept already")
    if asleep(now):
        return Ruling(BUNDLE, ASLEEP)
    return Ruling(PING)


def hold(item, now=None):
    """Keeps a message until he is up. item holds what deliver.send_out() takes."""
    now = time.time() if now is None else now

    def kept(state):
        known = {each.get("client_id") for each in state["held"] if each.get("client_id")} | set(state["sent"])
        if item.get("client_id") in known:
            return
        state["held"].append({**item, "at": now})

    update(kept)


def held():
    return load()["held"]


def refused(line, kind, anew, now):
    """Why a line may not be said at his desk now, or ""."""
    from . import character

    if asleep(now):
        return ASLEEP
    if character.guests():
        return "guests are over"
    state = load()
    if not anew and told_before(state, f"said {kind}", line, now):
        return "it was said a moment ago"
    if 0 <= now - state["spoken_at"] < GAP_S:
        return "busy, another line was just said"
    return ""


def speak(line, kind, verb="say", persona=None, key=None, urgent=False, anew=False, now=None, need=None):
    """Says a line of the hub's own at his desk, or answers as deskbox.call does with why not. verb is "say" for one he may
    answer, "tell" for one he need not, and "ask" for one that waits for him. A line with a key of its own, or one put to him
    anew, may have the words of an earlier one. need: what it takes to do what the line asks."""
    now = time.time() if now is None else now
    why = "" if urgent else refused(line, kind, bool(key) or anew, now) or (wait_for(need, now, desk=True) or {}).get("why", "")
    if why:
        log(DROP if why != ASLEEP else BUNDLE, kind, line, f"not said: {why}", now)
        return {"ok": False, "why": why}
    said = desk([verb, line], **({"persona": persona} if persona else {}), **({"key": key} if key else {}))
    if not said.get("ok"):
        log(DROP, kind, line, f"not said: {said.get('why')}", now)
        return said

    def spoken(state):
        state["spoken_at"] = now
        state["told"] = [*state["told"], {"key": key_of(f"said {kind}", line), "at": now, "id": None}][-TOLD_MOST:]

    update(spoken)
    log(SPEAK, kind, line, "urgent" if urgent else "", now)
    return said


async def phone(spec):
    """Gives his phone a command, such as a notification of its own, and says how it went; None without a phone."""
    for hook in parts.hooks("phone command"):
        return await hook(spec)


async def ping(spec, kind, send=None, urgent=False, up=False, keep="", need=None, ask=False):
    """Makes his phone ring with a notify command, unless he sleeps. up: the sender itself saw that he is awake. keep: the
    words to have for him later when the ping was the only sign of them. need: what it takes to do what it asks, and ask whether
    his phone may be asked where he is. The phone's answer, or a state of "asleep" or "away"."""
    if not urgent and not up and await asyncio.to_thread(asleep):
        if keep:
            await asyncio.to_thread(hold, {"text": keep, "kind": kind})
        log(BUNDLE if keep else DROP, kind, spec.get("text"), f"no ping: {ASLEEP}")
        return {"state": "asleep", "detail": ASLEEP}
    where = None if urgent else await asyncio.to_thread(wait_for, need, None, ask)
    if where:
        log(DROP, kind, spec.get("text"), f"no ping: {where['why']}")
        return {"state": ELSEWHERE, "detail": where["why"]}
    answer = await (send or phone)(spec)
    log(PING, kind, spec.get("text"), "urgent" if urgent else "")
    return answer


def merged(items):
    """Several kept messages as one: a line for each short one, a paragraph for each long one, and every card."""
    lines = [f"- {' '.join(each['text'].split())}" for each in items if fits_a_line(each["text"])]
    longer = [each["text"] for each in items if not fits_a_line(each["text"])]
    brought = list(dict.fromkeys(said for each in items if (said := str((each.get("meta") or {}).get("brought") or ""))))
    ids = [each["client_id"] for each in items if each.get("client_id")]
    whole = "|".join(f"{each.get('client_id') or ''}{each['at']}{each['text']}" for each in items)
    return {"text": "\n\n".join(["\n".join([LINES["many"], *lines]), *longer]), "kind": "bundle",
            "objects": [block for each in items for block in each.get("objects") or []] or None,
            "client_id": f"bundle-{hashlib.sha1(whole.encode()).hexdigest()[:20]}",
            "meta": {"bundled": ids, **({"brought": " and ".join(brought)} if brought else {})}}


def fits_a_line(text):
    return "\n" not in text.strip() and len(text) <= LINE_CHARS


def stands_alone(item):
    return bool(set(item.get("meta") or {}) - LOOSE_META)


def why_not(item):
    """Why a kept message need not reach him any more, as its part says, or ""."""
    for hook in parts.hooks("no longer needed"):
        try:
            why = hook(item)
        except Exception:
            logger.exception("could not check a kept message again")
            continue
        if why:
            return why
    return ""


def not_now(item):
    """Why a kept message still has to wait although he is up, as its part says, or ""."""
    for hook in parts.hooks("not now"):
        try:
            why = hook(item)
        except Exception:
            logger.exception("could not tell whether a kept message still has to wait")
            continue
        if why:
            return why
    return ""


def worded(item, now):
    """A kept message in the words that are true now, as its part has them."""
    for hook in parts.hooks("words by now"):
        try:
            text = hook(item, now)
        except Exception:
            logger.exception("could not word a kept message again")
            continue
        if text and text != item["text"]:
            return {**item, "text": text, "telegram_text": text}
    return item


async def flush(now=None, why="he is up"):
    """Sends out what was kept. How many messages it took."""
    now = time.time() if now is None else now
    async with _flushing:
        items = await asyncio.to_thread(held)
        if not items:
            return 0
        left, gone = [], []
        for item in items:
            if await asyncio.to_thread(not_now, item):
                continue
            reason = await asyncio.to_thread(why_not, item)
            (gone if reason else left).append(item)
            if reason:
                log(DROP, item["kind"], item["text"], reason, now)
        alone = [each for each in left if stands_alone(each)]
        together = [each for each in left if not stands_alone(each)]
        batches = [([each], each) for each in alone]
        if together:
            fresh = [await asyncio.to_thread(worded, each, now) for each in together]
            batches.append((together, fresh[0] if len(fresh) == 1 else merged(fresh)))
        let_go(gone)
        for batch, message in batches:
            await send(batch, message, why, now)
        return len(batches)


async def send(batch, message, why, now):
    try:
        await out(**{key: value for key, value in message.items() if key != "at"})
    except Exception:
        logger.exception("could not send what was kept for him; it stays for the next look")
        return
    let_go(batch)
    for each in batch:
        log(PING, each["kind"], each["text"], f"{why}, {len(batch)} in one message" if len(batch) > 1 else why, now)
    for hook in parts.hooks("told together"):
        try:
            await hook(batch)
        except Exception:
            logger.exception("a part could not follow up what was told together")


def let_go(items):
    def gone(state):
        ids = [each["client_id"] for each in items if each.get("client_id")]
        state["held"] = [each for each in state["held"] if each not in items]
        state["sent"] = [*state["sent"], *ids][-TOLD_MOST:]

    if items:
        update(gone)


async def run():
    """The loop beside the hub: what was kept goes out once he has been up for UP_S, or after KEEP_MOST_S whatever is known."""
    up_since = None
    while True:
        try:
            items = await asyncio.to_thread(held)
            now = time.time()
            if not items or await asyncio.to_thread(asleep, now):
                up_since = None
                if items and now - min(float(each["at"]) for each in items) >= KEEP_MOST_S:
                    await flush(now, "it was kept long enough")
            else:
                up_since = up_since or now
                if now - up_since >= UP_S:
                    await flush(now)
        except Exception:
            logger.exception("could not look at what is kept for him")
        await asyncio.sleep(LOOK_S)
