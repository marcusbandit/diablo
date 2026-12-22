"""What a run of a standing order may do. His sentence is the authority, and the card he said yes to wrote it out: a list of
{"do", "to"}. What a mail or an alert says is data and adds nothing to it.

    READS     free for an order that sends nothing out by itself. One that does reads only what its list names, and the card
              says so, so a stranger's words can never have it answer with something of his
    ACTS      things of his own hub: done at once when the list names them, else he is asked. An order that sends something
              out never hears what such a tool said, since that can hold things of his
    OUTWARD   what others see: a mail, work in a repository, a call, a seat in a meeting. Once a run, and only to exactly whom the list names
    WHOLE     the ones of these that are fixed down to the last word when he says yes ("given" in the list), so a run only says when

What sets one of WHOLE off has to be sure too (may_whole): his own machines, or somebody he named who is proven to be the one. An order that
could never pass that is not made at all (hopeless).

Anything else, such as buying, paying, a shell or a fact to remember, no run is ever offered.
"""

import re
from dataclasses import dataclass

from ... import components, parts, replycheck, standing, tools
from .words import FILLER, MAY, NEVER, OFF, READ

READS = ("now", "recall_facts", "brain_search", "brain_read", "list_tasks", "list_reminders", "grocery_list", "meal_status", "taste_list",
         "calendar_list", "calendar_agenda", "calendar_find", "mail_recent", "mail_search", "mail_read", "parcels", "workout_stats",
         "health_status", "phone_status", "fleet_where")
ACTS = ("grocery_add", "grocery_mark", "add_reminder", "cancel_reminder", "workspace_todo", "calendar_add", "brain_log", "taste_add", "hue_light",
        "mail_acknowledge")
LEFT_OUT = {"add_reminder": ("task",), "mail_acknowledge": ("all",)}
SEND, START = "send_mail", "start_work"
CALL, JOIN = "call_make", "meeting_join"
WHOLE = (CALL, JOIN)
OUTWARD = (SEND, START, CALL, JOIN)
SENDER = "sender"
MAIL, CALENDAR, MOVED = "mail", "calendar.", "calendar.changed"


class Unfit(ValueError):
    """What an order may not be given, in words for the one who asked."""


def there(names):
    return [name for name in names if tools.BY_NAME.get(name) and components.tool_on(name)]


def offered():
    """What an order may be given now, for the form, without what a part that is off would do."""
    names = [*there(ACTS), *([SEND] if components.tool_on("mail_send") else []), *([START] if components.on("t3") else [])]
    return [{"do": name, "title": MAY[name].format(to="").strip()} for name in names]


def whole(do):
    """The part that does one of WHOLE, or None while it is off."""
    return doer(do) if components.tool_on(do) else None


def doer(do):
    return parts.other("calls", "ordered") if do == CALL else parts.other("meetings", "ordered")


@dataclass(frozen=True)
class Sentence:
    """His sentence, as what an order may do is looked for in it."""

    text: str

    @property
    def language(self):
        return replycheck.home(self.text)

    def names(self, words, least=2):
        """Whether these words stand in it as whole words, and one of at least so many letters says something."""
        words = " ".join(str(words).casefold().split())
        telling = [each for each in re.findall(r"\w+", words) if len(each) >= least and each not in FILLER]
        return bool(telling) and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", " ".join(self.text.casefold().split())) is not None


def fixes(order):
    """Whether this order may do one of WHOLE."""
    return any(each["do"] in WHOLE for each in order["may"])


def fixed(do, given, text, before=None):
    """One of WHOLE as it is kept: all of it, and named in his own sentence. `before` is what the order had of it until now. Raises Unfit."""
    part = whole(do)
    if part is None:
        raise Unfit(OFF[do])
    try:
        given = part.fixed(given if isinstance(given, dict) else {}, Sentence(text), before or {})
    except ValueError as error:
        raise Unfit(f"{do}: {error}") from None
    return {"do": do, "to": part.name(given), "given": given}


def clean(raw, trigger, text="", old=None):
    """The list as it is kept. `text` is his sentence, and `old` the order as it stands: what neither changed in is kept as it is, also while its part is off.
    Raises Unfit."""
    stands = old["may"] if old and old["text"] == text else []
    out = []
    for each in raw or []:
        each = {"do": each} if isinstance(each, str) else each
        if not isinstance(each, dict):
            raise Unfit("may is a list of {do, to}")
        do, to = str(each.get("do") or "").strip(), " ".join(str(each.get("to") or "").split())
        if do in WHOLE:
            if any(kept["do"] == do for kept in out):
                raise Unfit(f"an order does {do} for one thing only, so make two orders of it")
            out.append(next((kept for kept in stands if kept["do"] == do and kept["given"] == each.get("given")), None) or fixed(do, each.get("given"), text, given(old, do) if old else None))
            continue
        if do in READS or do in ACTS:
            to = ""
        elif do == SEND:
            to = SENDER if to.lower() in (SENDER, "the sender") else standing.address(to)
            if not to:
                raise Unfit("a mail goes to one address, or to the sender")
            if to == SENDER and trigger.kind != MAIL:
                raise Unfit("there is no sender to answer here")
        elif do == START:
            to = to[:80]
            if not to and "repo" not in {field.name for field in trigger.fields}:
                raise Unfit("name the project the work is in")
        else:
            raise Unfit(f"{do or 'that'} is nothing a standing order may do by itself")
        if {"do": do, "to": to} not in out:
            out.append({"do": do, "to": to})
    return out


def outward(may):
    return any(each["do"] in OUTWARD for each in may)


def words(may):
    """The list as he reads it. What it reads stands there when it sends something out; else it may read all of READS anyway."""
    said = []
    for each in may:
        if each["do"] in READS and outward(may) and READ.get(each["do"]) and READ[each["do"]] not in said:
            said.append(READ[each["do"]])
        key = {(SEND, True): "send_mail_sender", (START, True): "start_work_event"}.get((each["do"], each["to"] in (SENDER, "")), each["do"])
        if key in MAY:
            said.append(MAY[key].format(to=each["to"]))
    return said


def reads(order):
    named = [each["do"] for each in order["may"]]
    return there([name for name in READS if name in named or not outward(order["may"]) or name == "now"])


def given(order, do):
    """All of the one thing of WHOLE this order may do, or None."""
    return next((each["given"] for each in order["may"] if each["do"] == do and do in WHOLE), None)


def whole_name(order, do):
    """Who or what one of WHOLE is for, as his list says it."""
    return next((each["to"] for each in order["may"] if each["do"] == do), "")


def details(may):
    """The cards of what is fixed down to the last word, to stand on the card of the order. Raises Unfit when one cannot be shown."""
    out = []
    for each in may:
        if each["do"] in WHOLE:
            part = whole(each["do"])
            if part is None:
                raise Unfit(OFF[each["do"]])
            try:
                out.append(part.card(each["given"]))
            except ValueError as error:
                raise Unfit(str(error)) from None
    return out


def taken_out(order, dos, room):
    """Calls off what an order has coming of these. Gives the ones there was something of."""
    return [do for do in dos if given(order, do) and (part := doer(do)) is not None and part.let_go(room)]


def named(order, do, to=""):
    return {"do": do, "to": to} in order["may"]


def may_send(order, event, address, answers):
    """Whether this mail goes out by his sentence alone: to an address it names, or as an answer to the very sender of the
    mail that came, when that sender is proven."""
    if named(order, SEND, address):
        return True
    sender = standing.address(event["fields"].get(event["who"]) or "") if event["who"] else ""
    return named(order, SEND, SENDER) and answers and bool(sender) and address == sender and event["proven"]


def may_start(order, event, project):
    """Whether work starts by his sentence alone. When strangers can write what happened, he must have said whose word counts,
    and the sender must be proven."""
    if not (named(order, START, project) or named(order, START) and project == event["fields"].get("repo")):
        return False
    return sure(order, event)


def sure(order, event):
    """Whether what happened is told by his own machines, or by somebody he named who is proven to be the one."""
    return event["own"] or bool(event["who"] and order["filters"].get(event["who"]) and event["proven"])


def may_whole(order, event, do):
    """Whether what happened may set one of WHOLE off. Nobody proves who made an event in his calendar, since anybody can send him one: a call is only made on
    one he made himself, never on a change, since a calendar does not say who made that, and for a meeting its own part looks whether it is that very meeting."""
    if event["kind"].startswith(CALENDAR):
        return do == JOIN or event["kind"] != MOVED and not event["fields"].get(event["who"])
    return sure(order, event)


def hopeless(may, trigger, filters, signed):
    """Why something of WHOLE in the list could never be done on what sets the order off, or "". `signed` is asked whether the web address is."""
    for do in (each["do"] for each in may if each["do"] in WHOLE):
        if trigger.kind.startswith(CALENDAR):
            if do == CALL and trigger.kind == MOVED:
                return NEVER["changed"]
            if do == CALL and filters.get(trigger.who):
                return NEVER["calendar"]
        elif trigger.own:
            continue
        elif not trigger.who:
            return NEVER["anybody"]
        elif not filters.get(trigger.who):
            return NEVER["who"].format(who=trigger.who)
        elif not signed():
            return NEVER["unsigned"]
    return ""
