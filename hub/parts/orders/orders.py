"""Standing orders: what he wants done by itself whenever something happens. This is what keeps, changes and lists them, for
his apps and for chat."""

import time
import uuid

from ... import components, deliver, happened, questions
from ..reminders import schedules
from ..reminders.schedules import Problem
from . import authority, doing, hooks, polling, store, taking
from .words import READ, SAID, WHY

CAP, CAP_MOST, CALLS_MOST = 10, 100, 1
TITLE_CHARS, TEXT_CHARS, IF_CHARS, FILTER_CHARS = 80, 2000, 300, 200
OPTIONS = ("model", "effort", "lands", "notify")
WHAT_RUNS = ("text", "kind", "filters", "only_if", "look", "may", "cap")
WHAT_A_CARD_SAYS = ("text", "kind", "filters", "only_if", "look")


def one_line(value, limit, what):
    text = " ".join(schedules._plain(str(value or "")).split())
    if len(text) > limit:
        raise Problem(400, f"{what} is longer than {limit} characters")
    return text


def draft(given, old=None):
    """An order as it would be kept, from what is given and what it was. Raises Problem."""
    given = {name: value for name, value in given.items() if value is not None}
    whole = {**{name: (old or {}).get(name) for name in WHAT_RUNS + ("title",)}, **given}
    trigger = happened.trigger(whole.get("kind"))
    if trigger is None:
        raise Problem(400, "nothing tells of that on this hub; it can start on " + ", ".join(each.kind for each in happened.triggers()))
    text = str(whole.get("text") or "").strip()
    if not text:
        raise Problem(400, "it needs his words for what to do")
    if len(text) > TEXT_CHARS:
        raise Problem(400, f"the text is longer than {TEXT_CHARS} characters")
    try:
        cap = int(whole.get("cap") or CAP)
    except (TypeError, ValueError):
        raise Problem(400, "cap is a number of runs a day") from None
    if not 1 <= cap <= CAP_MOST:
        raise Problem(400, f"cap is from 1 to {CAP_MOST} runs a day")
    try:
        may = authority.clean(whole.get("may"), trigger, text, old)
    except authority.Unfit as error:
        raise Problem(400, str(error)) from None
    if any(each["do"] == authority.CALL for each in may):
        cap = min(cap, CALLS_MOST)
    narrowed = filters(whole.get("filters"), trigger)
    new = old is None or any(old[name] != value for name, value in (("kind", trigger.kind), ("filters", narrowed), ("may", may)))
    never = new and authority.hopeless(may, trigger, narrowed, lambda: trigger.kind != hooks.KIND or hooks.vouched(narrowed["hook"]))
    if never:
        raise Problem(400, never)
    options = schedules.options_of({**((old or {}).get("options") or {}), **schedules._checked({name: given.get(name) for name in OPTIONS})})
    if trigger.kind == hooks.KIND:
        hooks.known((whole.get("filters") or {}).get("hook"), ((old or {}).get("filters") or {}).get("hook"))
    look = polling.clean(given.get("look"), (old or {}).get("look")) if trigger.kind == polling.KIND else {}
    title = one_line(whole.get("title"), TITLE_CHARS, "the name") or schedules.title_of({}, text)
    return {"title": title, "text": schedules._plain(text), "kind": trigger.kind, "filters": narrowed,
            "only_if": one_line(whole.get("only_if"), IF_CHARS, "the condition"), "look": look, "may": may, "cap": cap,
            "options": {name: options[name] for name in OPTIONS}}


def filters(given, trigger):
    known = {field.name: field for field in trigger.fields}
    out = {}
    for name, value in (given or {}).items():
        value = one_line(value, FILTER_CHARS, name)
        if not value:
            continue
        if name not in known:
            raise Problem(400, f"{trigger.kind} has no {name}; it has {', '.join(known) or 'nothing to narrow it by'}")
        choices = {choice for choice, _ in known[name].options}
        if choices and not {each.strip() for each in value.split(",") if each.strip()} <= choices:
            raise Problem(400, f"{name} is one of {', '.join(sorted(choices))}")
        out[name] = value
    return out


def when_words(order):
    """What it starts on, in words: A new mail, from someone@example.com."""
    trigger = happened.trigger(order["kind"])
    if trigger is None:
        return order["kind"]
    fields = {field.name: field for field in trigger.fields}
    said = []
    start = polling.words(order["look"]) if order["kind"] == polling.KIND else trigger.title
    for name, value in order["filters"].items():
        choices = dict(fields[name].options) if name in fields else {}
        shown = ", ".join(str(choices.get(each.strip(), each.strip())) for each in value.split(","))
        said.append(f"{fields[name].label.lower() if name in fields else name} {shown}")
    return ", ".join([start, *said])


def the(number):
    found = store.get(number)
    if found is None:
        raise Problem(404, "no such standing order")
    return found


def create(source="app", **given):
    here()
    made = store.add(**draft(given), source=source)
    schedules.changed()
    return public(made)


def edit(number, **given):
    here()
    old = the(number)
    new = draft(given, old)
    stands = old["newest"] and taking.fits(new, old["newest"])
    changed = store.change(number, **new, **({} if stands else {"newest": None}))
    if old["look"] != changed["look"]:
        store.keep_look(number, next=0)
    other = any(old[name] != changed[name] for name in WHAT_A_CARD_SAYS)
    if other:
        let_go("order_id = ? AND what = 'step' AND state IN ('held', 'asked')", number)
    dos = [do for do in authority.WHOLE if other or authority.given(old, do) != authority.given(changed, do)]
    if dos:
        waited = let_go("order_id = ? AND what = 'whole' AND state = 'held'", number)
        for do in {each["data"]["do"] for each in waited} | set(authority.taken_out(old, dos, doing.room(old))):
            deliver.store(SAID["dropped"][do].format(to=authority.whole_name(old, do), title=changed["title"]), taking.KIND, meta={"schedule": {"id": -number, "title": changed["title"]}})
    schedules.changed()
    return public(changed)


def here():
    if not components.main_hub():
        raise Problem(503, "the main hub is away")


def act(number, verb):
    """Pauses, resumes or deletes one. What waits to run goes with it, and so do the cards it has up."""
    here()
    order = the(number)
    if verb == "resume":
        if order["status"] != store.ACTIVE:
            store.keep_look(number, ready=0, next=0, shape="")
        order = store.change(number, status=store.ACTIVE)
    else:
        order = store.change(number, status=store.PAUSED)
        why = WHY["deleted" if verb == "delete" else "paused"]
        for run in schedules._runs("schedule = ? AND state IN ('waiting', 'retry')", (-number,)):
            schedules._move(run["client_id"], ("waiting", "retry"), state="did_not_run", error=why, finished=time.time(), next_try=None)
        let_go("order_id = ? AND state IN ('held', 'asked')", number)
        authority.taken_out(order, authority.WHOLE, doing.room(order))
        if verb == "delete":
            store.remove(number)
    schedules.changed()
    return public(order)


def let_go(where, number):
    """Drops what an order has put by for later, with the cards that are up. A call that waited was never made. Gives what it dropped."""
    gone = [each for each in store.held(where, (number,)) if store.move(each["id"], each["state"], "dropped")]
    for each in gone:
        if each["question"]:
            questions.cancel(question_id=each["question"])
        if each["what"] == "whole":
            store.release(each["run"], each["data"]["do"], each["data"]["do"])
    return gone


def try_it(number):
    """Runs it now on the newest thing it fits, whatever ran on that before. Called on the hub's own loop."""
    here()
    order = the(number)
    if not order["newest"] or not taking.fits(order, order["newest"]):
        raise Problem(409, WHY["nothing"])
    taking.start(order, order["newest"], f"order-{number}{store.TRY}{uuid.uuid4().hex[:12]}", manual=True)
    return public(the(number))


def public(order, last=None):
    trigger = happened.trigger(order["kind"])
    return {**{name: order[name] for name in ("id", "title", "text", "kind", "filters", "only_if", "look", "may", "cap", "status", "created")},
            **schedules.options_of(order["options"]), "name": order["title"], "when": when_words(order), "may_words": authority.words(order["may"]),
            "there": trigger is not None and (order["kind"] != polling.KIND or components.on("connections")), "newest": (order["newest"] or {}).get("title", ""), "today": taking.today(order),
            "looks": polling.public(order), "last": schedules.public_run(last) if last else None}


def listing():
    last = {}
    for run in schedules._runs("kind = ?", (taking.KIND,), "ORDER BY due, rowid"):
        last[-run["schedule"]] = run
    return {"orders": [public(order, last.get(order["id"])) for order in store.every()], "triggers": triggers(), "may": authority.offered(),
            "reads": [{"do": name, "title": title} for name, title in READ.items()],
            "looks": polling.choices(), "writable": components.main_hub()}


def triggers():
    return [{"kind": each.kind, "title": each.title, "what": each.what, "who": each.who,
             "fields": [{"name": field.name, "label": field.label, "options": [list(option) for option in options_of(each, field)]} for field in each.fields]}
            for each in happened.triggers()]


def options_of(trigger, field):
    """The choices of a field, for a form: his own web addresses are choices too."""
    return [(hook["name"], hook["name"]) for hook in hooks.every()] if (trigger.kind, field.name) == (hooks.KIND, "hook") else field.options
