"""A call that a standing order may make by itself (hub/parts/orders/authority.py). All of it is fixed when he says yes to the order: whom, which number, why, what
may be said and agreed to, how long it may take and the highest price. His own sentence has to name the person and the reason. A run adds nothing, so what set it off
never reaches the call."""

import datetime as dt
import math

from ... import owner, replycheck
from . import asking, calling, providers, store
from .asking import Later, Problem

TEXTS = ("who", "number", "why", "task", "may_say", "may_agree", "language")
HOURS = range(8, 21)
REASON = "Your words"
REASON_LETTERS = 4
RECENT = 50


def fixed(given, sentence, before):
    """The call as it is kept with the order. `sentence` is his (authority.Sentence), `before` what the order had until now. A highest price above what the
    call can cost only stands when it stood there before. Raises Problem."""
    if not sentence.names(asking.line(given, "who", asking.WHO_CHARS)):
        raise Problem("his sentence has to name who is called, in the words of who")
    reason = asking.line(given, "reason", asking.WHY_CHARS)
    if not sentence.names(reason, REASON_LETTERS):
        raise Problem("reason has to be the words of his sentence that say what the call is for")
    minutes = limit(given, "minutes")
    asked, price = asking.wanted(given, minutes and max(int(minutes), 1))
    if sentence.language in (asked.language, replycheck.leans(asked.why)) and not sentence.names(asked.why, REASON_LETTERS):
        raise Problem("why has to stand in his sentence too, since it is in the same language")
    most, highest = providers.most(price, asked.minutes), limit(given, "most")
    if highest and most > highest + 1e-9:
        raise Problem(f"it can cost {asking.money(most)} now, which is more than {asking.money(highest)}")
    return {**{name: str(given.get(name) or "").strip() for name in TEXTS}, "number": asked.number, "language": asked.language, "reason": reason,
            "minutes": asked.minutes, "most": highest if highest and highest == before.get("most") else most}


def limit(given, name):
    """A limit the card already had, or None for a call that is new. Raises Problem."""
    if given.get(name) is None:
        return None
    try:
        found = float(given[name])
    except (TypeError, ValueError):
        found = math.nan
    if not math.isfinite(found) or found <= 0:
        raise Problem(f"{name} is a number above 0, and best left out")
    return found


def name(given):
    return given["who"]


def card(given):
    """What his card says of it. Its highest price is the one that is kept, which a call never goes above."""
    found = asking.card(given, given["minutes"])
    fields = [{**each, "value": asking.money(given["most"])} if each["label"] == asking.HIGHEST else each for each in found["fields"]]
    return {**found, "fields": [*fields, {"label": REASON, "value": given["reason"]}]}


def morning(now):
    """The next time an order may call."""
    day = now if now.hour < HOURS.start else now + dt.timedelta(days=1)
    return day.replace(hour=HOURS.start, minute=0, second=0, microsecond=0).timestamp()


def start(given, where, event):
    """Makes the call, for no more than he said yes to and only while people are up. Raises Problem."""
    now = dt.datetime.now(owner.zone())
    if now.hour not in HOURS:
        raise Later(f"a standing order only calls between {HOURS.start} and {HOURS.stop}", morning(now))
    asked, price = asking.wanted(given, given["minutes"])
    if providers.most(price, asked.minutes) > given["most"] + 1e-9:
        raise Problem(f"it can cost more now than the {asking.money(given['most'])} on the card")
    return calling.start(given, where, given["minutes"])


def began(run):
    """Whether this run of an order had a call made."""
    return any((row["asked"].get("where") or {}).get("run") == run for row in store.recent(RECENT))


def let_go(room):
    """A call begins at once, so there is none to call off."""
    return False
