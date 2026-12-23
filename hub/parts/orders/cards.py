"""The cards of standing orders. One for a new or changed order made in chat: what will run without him there waits for his
yes, with everything it may do on it. And one for each thing a run could not do on his sentence alone, exactly as it would
be done. Each is a question in a conversation of its own.

An order that may send something out or start work takes a yes from a device that counts as his, also for a change that takes that away, and so does such a step: the hub's
own token, which his brain can reach, cannot give it."""

import uuid

from ... import deliver, happened, outside, personas, questions
from . import authority, orders, polling, store
from .orders import Problem
from .words import CARD, HISTORY, MAY, STEP

KIND, STEP_KIND = "order", "order step"
CARD_S = 7 * 24 * 3600


def propose(given, number=None, origin="", persona=None):
    """The question that is up in his room for a new order, or for changes to one. Raises Problem."""
    orders.here()
    old = orders.the(number) if number is not None else None
    new = old is None
    if old:
        for earlier in waiting(number):
            if earlier["action"]["was"] == shape(old):
                given = {**earlier["action"]["draft"], **earlier["action"]["draft"]["options"], **{name: value for name, value in given.items() if value is not None}}
            questions.cancel(question_id=earlier["id"])
    draft = orders.draft(given, old)
    may = "; ".join(authority.words(draft["may"]))
    options, trigger = draft["options"], happened.trigger(draft["kind"])
    try:
        whole = authority.details(draft["may"])
    except authority.Unfit as error:
        raise Problem(400, str(error)) from None
    fields = [(CARD["field_when"], orders.when_words(draft)), (CARD["field_inputs"], polling.inputs(draft["look"]) if draft["look"] else ""), (CARD["field_only_if"], draft["only_if"]), (CARD["field_may"], may),
              (CARD["field_cap"], CARD["cap"].format(cap=draft["cap"]) if draft["cap"] > 1 else CARD["once"]),
              (CARD["field_answer"], HISTORY if options["lands"] == "history" else ""), (CARD["field_notify"], CARD["notify"] if options["notify"] else "")]
    for field in fields:
        if len(field[1]) > questions.FIELD_VALUE_CHARS:
            raise Problem(400, f"{field[0].lower()} does not fit on his card; make it shorter, or make two orders of it")
    for same in waiting(None) if new else ():
        if same["action"]["draft"] == draft:
            questions.cancel(question_id=same["id"])
    try:
        asked = questions.ask(f"order-card-{uuid.uuid4().hex[:12]}", {
            "header": CARD["header"], "question": CARD["question_new" if new else "question_change"].format(title=draft["title"]),
            "options": [{"label": CARD["yes_new" if new else "yes_change"]}, {"label": CARD["no"]}], "allow_text": False,
            "approval": {"fields": [{"label": label, "value": value} for label, value in fields if value], "body": "\n\n".join([draft["text"], *(spelled(card) for card in whole)]), "approve": 0},
        }, ttl_s=CARD_S, action={"kind": KIND, "id": number, "draft": draft, "was": shape(old), "trigger": trigger.kind}, origin=origin, turn="",
            persona=persona or None, paired=authority.outward(draft["may"]) or old is not None and authority.outward(old["may"]), exact=True)
    except ValueError as error:
        raise Problem(400, str(error)) from None
    deliver.store(asked["question"], KIND, [questions.public(asked)], meta={"pushed": False, "persona": personas.of(persona)})
    return asked


def spelled(card):
    """All that is on the card of a call or a meeting, in lines, since the card of an order has few fields."""
    return "\n".join([card["question"], *(f"{each['label']}: {each['value']}" for each in card["fields"]), "", card["body"]])


def shape(order):
    return {name: order[name] for name in (*orders.WHAT_RUNS, "title", "options")} if order else None


def own(question):
    """Whether a question is one of these cards."""
    return (question.get("action") or {}).get("kind") in (KIND, STEP_KIND)


def waiting(number):
    """The cards that are up about an order, or about new ones."""
    return [each for each in questions.pending() if (each.get("action") or {}).get("kind") == KIND and each["action"]["id"] == number]


def said_yes(question):
    return ((question.get("answer") or {}).get("choices") or [1])[0] == 0


def take(question):
    """His answer to the card of an order: the line to show him."""
    if not said_yes(question):
        return CARD["left"]
    action = question["action"]
    number, draft = action["id"], action["draft"]
    given = {**{name: draft[name] for name in (*orders.WHAT_RUNS, "title")}, **draft["options"]}
    try:
        if number is None:
            done = orders.create(source="diablo", **given)
        elif shape(orders.the(number)) != action["was"]:
            raise Problem(409, CARD["changed_since"])
        else:
            done = orders.edit(number, **given)
    except Problem as problem:
        if problem.status == 503:
            raise questions.Problem(503, problem.detail) from None
        raise questions.Refused(problem.detail) from None
    return CARD["done_new" if number is None else "done_change"].format(title=done["title"])


def holds(mail):
    """What secret-looking thing a mail would carry out, or nothing. Such a mail always goes to him first."""
    return outside.carries({name: mail[name] for name in ("subject", "text")})


def step(order, held):
    """The question about one thing a run wants to do, with all of it on the card."""
    do, given = held["do"], held["arguments"]
    if do == authority.SEND:
        fields = [(STEP["field_does"], STEP["does_mail"]), (STEP["field_from"], given["account"]), (STEP["field_to"], given["address"]),
                  (STEP["field_subject"], given["subject"])]
        body = given["text"]
    elif do == authority.START:
        fields = [(STEP["field_does"], STEP["does_work"]), (STEP["field_project"], given["project"]), (STEP["field_title"], given["title"])]
        body = order["text"]
    else:
        fields = [(STEP["field_does"], MAY[do])]
        body = "\n".join(f"{name}: {value}" for name, value in given.items())
    secret = holds(given) if do == authority.SEND else ""
    fields.append((outside.HOLDS, secret[:1].upper() + secret[1:]))
    fields.append((STEP["field_because"], held["event"]["title"][:questions.FIELD_VALUE_CHARS]))
    return {"header": CARD["header"], "question": STEP["question"].format(title=order["title"]),
            "options": [{"label": STEP["yes"]}, {"label": STEP["no"]}], "allow_text": False,
            "approval": {"fields": [{"label": label, "value": value} for label, value in fields if value], "body": body, "approve": 0}}


def ask_step(row):
    """Puts up the card of something held. The question."""
    order = store.get(row["order_id"])
    return questions.ask(f"order-step-{row['id']}", step(order, row["data"]), ttl_s=CARD_S, action={"kind": STEP_KIND, "id": row["id"]}, turn="",
                         paired=row["data"]["do"] in authority.OUTWARD, exact=True)
