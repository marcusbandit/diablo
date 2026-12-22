"""A call that a standing order may make by itself (hub/parts/orders/authority.py). All of it is fixed when he says yes to the order: whom, which number, why, what
may be said and agreed to, and the highest price. His own sentence has to name the person and the reason. A run adds nothing, so what set it off never reaches the call."""

import datetime as dt

from ... import owner
from . import asking, calling, providers
from .asking import Problem

TEXTS = ("who", "number", "why", "task", "may_say", "may_agree", "language")
HOURS = range(8, 21)


def fixed(given, says):
    """The call as it is kept with the order. `says` tells whether his sentence has these words. Raises Problem."""
    if not says(asking.line(given, "who", asking.WHO_CHARS)):
        raise Problem("his sentence has to name who is called, in the words of who")
    reason = asking.line(given, "reason", asking.WHY_CHARS)
    if not says(reason):
        raise Problem("reason has to be the words of his sentence that say what the call is for")
    asked, price = asking.wanted(given)
    most = providers.most(price, asked.minutes)
    try:
        most = min(float(given.get("most") or most), most)
    except (TypeError, ValueError):
        raise Problem("most is a price in euros") from None
    return {**{name: str(given.get(name) or "").strip() for name in TEXTS}, "number": asked.number, "language": asked.language, "reason": reason, "most": most}


def name(given):
    return given["who"]


def card(given):
    """What his card says of it. Its highest price is the one that is kept, which a call never goes above."""
    found = asking.card(given)
    return {**found, "fields": [{**each, "value": asking.money(given["most"])} if each["label"] == asking.HIGHEST else each for each in found["fields"]]}


def start(given, where, begins=0):
    """Makes the call, for no more than he said yes to and only while people are up. Raises Problem."""
    if dt.datetime.now(owner.zone()).hour not in HOURS:
        raise Problem(f"a standing order only calls between {HOURS.start} and {HOURS.stop}")
    asked, price = asking.wanted(given)
    if providers.most(price, asked.minutes) > given["most"] + 1e-9:
        raise Problem(f"it can cost more now than the {asking.money(given['most'])} he said yes to")
    return calling.start(given, where)
