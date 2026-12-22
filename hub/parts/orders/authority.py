"""What a run of a standing order may do. His sentence is the authority, and the card he said yes to wrote it out: a list of
{"do", "to"}. What a mail or an alert says is data and adds nothing to it.

    READS     free for an order that sends nothing out by itself. One that does reads only what its list names, and the card
              says so, so a stranger's words can never have it answer with something of his
    ACTS      things of his own hub: done at once when the list names them, else he is asked. An order that sends something
              out never hears what such a tool said, since that can hold things of his
    OUTWARD   what others see: a mail, work in a repository, a call, a seat in a meeting. Once a run, and only to exactly whom the list names
    WHOLE     the ones of these that are fixed down to the last word when he says yes ("given" in the list), so a run only says when

Anything else, such as buying, paying, a shell or a fact to remember, no run is ever offered.
"""

from ... import components, parts, standing, tools
from .words import MAY, READ

READS = ("now", "recall_facts", "brain_search", "brain_read", "list_tasks", "list_reminders", "grocery_list", "meal_status", "taste_list",
         "calendar_list", "calendar_agenda", "calendar_find", "mail_recent", "mail_search", "mail_read", "parcels", "workout_stats",
         "health_status", "phone_status", "fleet_where")
ACTS = ("grocery_add", "grocery_mark", "add_reminder", "cancel_reminder", "workspace_todo", "calendar_add", "brain_log", "taste_add", "hue_light",
        "mail_acknowledge")
LEFT_OUT = {"add_reminder": ("task",), "mail_acknowledge": ("all",)}
SEND, START = "send_mail", "start_work"
CALL, JOIN = "call_make", "meeting_join"
WHOLE = {CALL: "calls", JOIN: "meetings"}
OUTWARD = (SEND, START, CALL, JOIN)
SENDER = "sender"
MAIL = "mail"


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
    return parts.other(WHOLE[do], "ordered") if components.tool_on(do) else None


def fixed(do, given, text):
    """One of WHOLE as it is kept: all of it, and named in his own sentence. Raises Unfit."""
    part, sentence = whole(do), " ".join(text.casefold().split())
    if part is None:
        raise Unfit(f"{do} is not set up on this hub")
    try:
        given = part.fixed(given if isinstance(given, dict) else {}, lambda words: " ".join(words.casefold().split()) in sentence)
    except ValueError as error:
        raise Unfit(f"{do}: {error}") from None
    return {"do": do, "to": part.name(given), "given": given}


def clean(raw, trigger, text=""):
    """The list as it is kept. `text` is his sentence. Raises Unfit."""
    out = []
    for each in raw or []:
        each = {"do": each} if isinstance(each, str) else each
        if not isinstance(each, dict):
            raise Unfit("may is a list of {do, to}")
        do, to = str(each.get("do") or "").strip(), " ".join(str(each.get("to") or "").split())
        if do in WHOLE:
            if any(kept["do"] == do for kept in out):
                raise Unfit(f"an order does {do} for one thing only, so make two orders of it")
            out.append(fixed(do, each.get("given"), text))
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


def details(may):
    """The cards of what is fixed down to the last word, to stand on the card of the order."""
    return [whole(each["do"]).card(each["given"]) for each in may if each["do"] in WHOLE]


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
    return event["own"] or bool(event["who"] and order["filters"].get(event["who"]) and event["proven"])
