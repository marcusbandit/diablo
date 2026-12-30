"""Where a reminder can be done, and what becomes of one that comes due while he is somewhere else.

need_of() says what a reminder takes: the place in its purpose (planner.py works it out), or a guess from its words until that is
known. "only when he is home" goes before both, and so does "wherever he is". Whether he can do it now is hub/gatekeeper.py's to say.

hold() is asked for every reminder that comes due. One he cannot do waits in silence, and one that is critical never does. The
reminder service keeps the wait and asks again. One it handed over already, such as one held while he slept, is kept here and
sent again by the loop (send_kept). Either way his phone is asked where it is once for each reminder, and from then on it goes by
what the phone reports by itself. One he was home for and that only waits for its turn may ask once more.

Once he is there they come one at a time, SPACE_S apart. By then judging.py looks at all that waited together, so what has
become pointless is dropped and of several alike one is left.
"""

import asyncio
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from ... import athome, gatekeeper, owner
from . import conditions, moments
from .ledger import parse_client

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_PLACE_STATE") or Path.home() / ".local" / "state" / "diablo" / "reminders-elsewhere.json")
ZONE = owner.zone()
RETRY_S = 120
SPACE_S = 15 * 60
KEEP_S = 7 * 24 * 3600
BED_S = 6 * 3600
JUST_CAME = "another one that waited for him has just come"

CRITICAL_RE = re.compile(
    r"\b(?:leave|leaving|depart\w*|set off|head (?:out|off|to)|appointments?|flight|(?:the|your|my) train|bus|ferry|taxi|check.?in|meeting|exam|interview|dentist|doctor|"
    r"(?:catch|take) (?:a |the )?train|train (?:leaves|departs|goes|to|at|from)|alarm|timer|oven|stove|painkillers?|medicine|medication|pills?|antibiotics?|deadline|afgang|aftale|tandlæge|læge|toget|bussen|ovnen|medicin)\b", re.IGNORECASE)
REACH_RE = re.compile(r"^\W*(?:please |remember to |time to )?(?:call|ring|phone|text|message|mail|e-?mail|write|reply|answer|ask|tell|ring til|skriv)\b", re.IGNORECASE)
SHOP_RE = re.compile(r"\b(?:buy|shop(?:ping)?|groceries|grocery|supermarket|pharmacy|pick up|post office|køb|købe|handle ind|hent|apotek\w*)\b", re.IGNORECASE)
HOME_RE = re.compile(
    r"\b(?:laundry|washing|dishes|dishwasher|vacuum|clean|tidy|trash|rubbish|bins?|plants?|cook|shower|bed|bedtime|lights? out|sleep|brush|creatine|"
    r"protein|vitamins?|workout|train|stretch|push.?ups|practi[cs]e|study|computer|vasketøj|opvask\w*|støvsug\w*|skrald\w*|planterne|seng|kreatin|træn\w*)\b",
    re.IGNORECASE)

_lock = threading.RLock()


def guess(text, due=None):
    """(place, critical) by the words alone. No place for one they say nothing about, which then comes wherever he is."""
    text = str(text or "")
    if CRITICAL_RE.search(text) or moments.wakes(text):
        return athome.ANYWHERE, True
    if REACH_RE.search(text):
        return athome.ANYWHERE, False
    if SHOP_RE.search(text):
        return athome.SHOP, False
    if HOME_RE.search(text):
        return athome.HOME, False
    return "", bool(due and moments.stale_at(text, due, ZONE))


def bedtime(text):
    """Whether it is about going to bed, which holds for BED_S when he was not home at its time."""
    return moments.is_about(moments.SLEEP_RE, moments.squeeze(text))


def need_of(found, row=None):
    """What it takes to do what a reminder asks. found is its ledger entry or what stands for one, row the reminder as the store has
    it now, {} when that was not read."""
    row = row or {}
    held_to = row.get("conditions") or conditions.of(found)
    if row.get("home_only", found.get("home_only")):
        return athome.Need(athome.HOME, only=True)
    if held_to.get("anywhere"):
        return athome.Need(athome.ANYWHERE)
    if conditions.wakes_him(held_to):
        return athome.Need(athome.ANYWHERE, critical=True)
    purpose = row.get("purpose") or found
    if purpose.get("place") in athome.PLACES:
        return athome.Need(purpose["place"], bool(purpose.get("critical")))
    return athome.Need(*guess(row.get("text") or found.get("text"), found.get("due")))


def load():
    try:
        found = json.loads(STATE.read_text())
    except (OSError, ValueError):
        found = {}
    found = found if isinstance(found, dict) else {}
    return {"waiting": found.get("waiting") or {}, "given_at": float(found.get("given_at") or 0)}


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
            logger.exception("could not keep which reminders wait until he can do them")
        return out


def waiting():
    """{client id: {since, asked, text, item}} of what waits until he is where he can do it. item is what is sent again from here."""
    return load()["waiting"]


def hold(client_id, need, text, now=None, item=None):
    """What the hub answers for a reminder he cannot do now, {held, why, retry_s}, or None when it may come. Blocking."""
    now = time.time() if now is None else now
    if not need.at_home:
        return None
    state = load()
    kept = state["waiting"].get(client_id)
    where = gatekeeper.wait_for(need, now, ask=not (kept or {}).get("asked"))
    if where is None:
        left = state["given_at"] + SPACE_S - now
        if not kept or not 0 < left <= SPACE_S:
            return None
        why, retry = JUST_CAME, max(30, min(left, RETRY_S))
    else:
        why, retry = where["why"], RETRY_S
    asked = bool(where and (where.get("asked") or (kept or {}).get("asked")))

    def keep(state):
        for each in [each for each, was in state["waiting"].items() if each != client_id and now - was["since"] > KEEP_S]:
            del state["waiting"][each]
        before = state["waiting"].get(client_id) or {"since": now, "text": text}
        state["waiting"][client_id] = {**before, "asked": asked, **({"item": item} if item else {})}

    update(keep)
    gatekeeper.log("hold", "reminder", text, why, now)
    return {"held": True, "why": why, "retry_s": retry, "elsewhere": True}


def over(client_id, came=False, now=None):
    """It waits no more: it came, or it was dropped. The next one that waited keeps its distance from one that came."""
    now = time.time() if now is None else now

    def gone(state):
        if state["waiting"].pop(client_id, None) and came:
            state["given_at"] = now

    if client_id in waiting():
        update(gone)


def beside(client_id, rows):
    """The others that still wait with this one, as {client id: since}. rows are the reminders of the store by id."""
    out = {}
    for each, kept in waiting().items():
        last = (rows.get(parse_client(each)[0]) or {}).get("last_delivery") or {}
        on_its_way = last.get("status") in ("pending", "sending") and int(last.get("due_at") or 0) == parse_client(each)[1]
        if each != client_id and (kept.get("item") or on_its_way):
            out[each] = kept["since"]
    return out


def day_over(client_id, item, now):
    """Whether one kept here repeats and its day is past."""
    from . import reminders

    row = reminders.by_id().get(parse_client(client_id)[0]) or {}
    repeats = str(row.get("repeats") or "once") != "once"
    late = (item.get("conditions") or {}).get("late", conditions.AUTO)
    return repeats and late == conditions.AUTO and moments.day_over(parse_client(client_id)[1], now, ZONE)


async def send_kept(now=None):
    """Sends again what is kept here, the oldest first. notice() holds it once more while he still cannot do it."""
    from ... import notices

    now = time.time() if now is None else now
    for client_id, kept in sorted(waiting().items(), key=lambda each: each[1]["since"]):
        item = kept.get("item")
        if not item or now - float(kept.get("tried_at") or kept["since"]) < RETRY_S:
            continue
        late = now - kept["since"] > KEEP_S
        if late or await asyncio.to_thread(day_over, client_id, item, now):
            gatekeeper.log(gatekeeper.DROP, "reminder", kept["text"], "he was not home in time" if late else "its day was over", now)
            over(client_id)
            continue

        def tried(state, client_id=client_id):
            if client_id in state["waiting"]:
                state["waiting"][client_id]["tried_at"] = now

        update(tried)
        answer = await notices.send(notices.Notice(kind="reminder", client_id=client_id, again=True, **item))
        if not answer.get("held"):
            over(client_id)
