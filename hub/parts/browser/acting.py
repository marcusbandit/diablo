"""What he does on a page: browser_act, and the card for a step that could commit something.

The browser takes the steps one by one and stops at one that needs a yes (box/acts.py). It answers with a sum over all that
stands behind that step, the hub asks the owner on a card built from what the browser read, and his yes lets a step with
that sum run once within the hour. The work is done in the hub, since the card is one only a paired device may answer.
"""

import time

from ... import doors, gate, jobs, outside, owner, questions
from ..connections import keyring
from ..connections.store import plain
from . import handing, link, reading, store
from .calls import through_hub, turn_of
from .link import Problem
from .words import CARD, said

YES = 0
STEPS = 12
ROUNDS = 4
WAIT_S = 100
LINE_CHARS = 180
KEEP_S = 3600
REST_S = 300
_began = {}

TOOLS = owner.fill_all([
    {
        "name": "browser_act",
        "description": (
            "Does things on the page that is open in your browser, one step after another, and answers with the page after them. A step is "
            "click (on), type (on, text, and enter to send it), choose (on, text: the choice of a list), key (text: Enter, Escape, Tab, an "
            "arrow), scroll (text: down, up, top, bottom or a mark) or back. `on` is a mark such as e12 from the last reading. Links, menus, "
            "boxes, searching and filling a cart run at once. On a site of the job he ordered, a button that only goes on (next, continue, verify, "
            "send a new code) runs too. A step that pays, signs in, sends to somebody, deletes, agrees or publishes stops and {owner} gets a "
            "card with it; after his yes call this again with that step and the ones after it. Never write a password, a code or a card number, "
            "and prefer rejecting cookies."
        ),
        "inputSchema": {"type": "object", "properties": {"steps": {"type": "array", "maxItems": STEPS, "items": {"type": "object", "properties": {
            "do": {"type": "string", "enum": ["click", "type", "choose", "key", "scroll", "back"]},
            "on": {"type": "string", "description": "the mark of what it is about, such as e12"},
            "text": {"type": "string", "description": "what to write, the choice to pick, the key, or where to scroll"},
            "enter": {"type": "boolean", "description": "press Enter after typing"}}, "required": ["do"]}}}, "required": ["steps"]},
    },
])


def over_time(turn, now=None, rest=None):
    """Whether this turn has used the browser for longer than he lets one. With `rest`, a pause that long starts it anew."""
    now = time.time() if now is None else now
    for each in [each for each, (_, last) in _began.items() if now - last > KEEP_S * 3]:
        del _began[each]
    began, last = _began.get(turn, (now, now))
    _began[turn] = (now if rest and now - last > rest else began, now)
    return now - _began[turn][0] > link.minutes() * 60


def used_up(turn):
    """The same for a turn as it comes with a call. One that names none counts as the turn its conversation is in, or as one long one."""
    known = turn.key or questions.turns.get(turn.conv)
    return over_time(known) if known else over_time(f"in {turn.conv}", rest=REST_S)


def on_one_line(text, limit=LINE_CHARS):
    return plain(text, limit)


def whole_end(host, limit=100):
    """The name of a site, cut at the front when it is too long, since its end says whose it is."""
    host = plain(host, 300)
    return host if len(host) <= limit else f"...{host[3 - limit:]}"


def card(about):
    """The question about one step, with what the page would send. Raises ValueError when that does not fit on a card."""
    site = whole_end(about.get("site"))
    button = on_one_line(about.get("button"), 60)
    fields = [{"label": CARD["site"], "value": site if about.get("secure") else CARD["not_secure"].format(site=site)}]
    for name in ("frame", "to"):
        if about.get(name):
            fields.append({"label": CARD["part" if name == "frame" else "to"], "value": whole_end(about[name])})
    if about.get("address"):
        address = str(about["address"])
        if len(address) > questions.FIELD_VALUE_CHARS or plain(address, len(address)) != address:
            raise ValueError("the address is too long to show him")
        fields.append({"label": CARD["address"], "value": address})
    if button:
        fields.append({"label": CARD["button"], "value": button})
    body = []
    if about.get("dialog"):
        body += [CARD["dialog"], plain(about["dialog"], 300), ""]
    if about.get("fields"):
        body.append(CARD["sends"])
        for field in about["fields"]:
            value = str(field.get("value") or "")
            body.append(f"{on_one_line(field.get('name'), 80)}: {plain(value, len(value))}")
        body.append("")
    if about.get("around"):
        body += [CARD["around"], *(plain(line, 501) for line in str(about["around"]).split("\n"))]
    asks = "answer" if about.get("dialog") else "sign_in" if about.get("signs_in") else "press" if button else "open"
    return {
        "header": site[:questions.HEADER_CHARS],
        "question": CARD[asks].format(site=site, button=button),
        "options": [{"label": CARD["yes"]}, {"label": CARD["no"]}],
        "allow_text": True,
        "approval": {"fields": fields, "body": "\n".join(body).strip(), "approve": YES + 1},
    }


def said_yes(conv, digest):
    """The card he said yes to about exactly this step, when no run has had it yet. It is used up by asking."""
    for question_id in store.asked(conv, digest):
        question = questions.get(question_id) or {}
        answer = question.get("answer") or {}
        if question.get("state") == "answered" and answer.get("choices") == [YES] and gate.only_yes(question) and time.time() - float(answer.get("at") or 0) <= store.GOOD_S:
            return question_id if store.use(question_id) else None
    return None


def job_covers(asks, turn):
    """Whether the job he ordered in this conversation covers this step as an ordinary one: on a site of the job, a button that only
    goes on (hub/jobs.py). A step that pays never comes here; one that signs in, sends elsewhere, deletes or agrees still asks."""
    told = outside.turn(turn.guard)
    if told and told.get("message") is None:
        return False
    job = jobs.current(turn.conv)
    return job is not None and not jobs.page_step(job, asks.get("card") or {})


def noted(shown, guard):
    """What the hub adds to the card. That a step on a page comes from a page goes without saying."""
    found = outside.noted(shown, guard)
    if set(outside.marks(guard)) == {outside.PAGE}:
        found["notes"] = [note for note in found["notes"] if note["label"] != outside.WHY]
    return found


def ask(asks, turn):
    """Asks him about one step. What the brain hears."""
    if doors.room(turn.conv):
        return f"This step was not taken: {doors.ELSEWHERE}."
    about = asks["card"]
    asking = turn.key or questions.turns.get(turn.conv)
    if asking and any(question.get("turn") == asking for question in questions.pending(turn.conv)):
        return "Another question of this turn already waits on him, and he gets one at a time. End your turn, and do this step after his answer."
    try:
        shown = card(about)
        asked = questions.ask(turn.conv, shown, turn=turn.key or None, origin=turn.origin, persona=turn.persona, paired=True, **noted(shown, turn.guard))
    except ValueError as error:
        return f"This step needs his yes and he cannot be asked about it: {error}. Tell him to do it himself."
    store.add_yes(asked["id"], turn.conv, asks["digest"], about.get("site") or "", about.get("button") or about.get("address") or "")
    return (f"{questions.tool_text(asked)} When he says yes, take this same step again, once. When anything on the page changed he is asked again. "
            "When he says no, leave it. He answers this card on his phone, in the web app or in Telegram; a yes said at the desk does not count.")


def with_yes(send, turn):
    """Runs `send(done, yes)` until it needs a yes he has not given. (what the browser said, how many steps ran, what he was asked)."""
    done, yes, taken = 0, "", None
    for _ in range(ROUNDS):
        try:
            found = send(done, yes)
        except Problem as problem:
            if taken and problem.code in ("box_away", "nothing_open", "off", "key"):
                store.give_back(taken)
            problem.done = done
            raise
        if taken and not found.get("done") and not found.get("pressed") and (found.get("asks") or found.get("stuck") not in (None, *link.UNSURE)):
            store.give_back(taken)
        done += int(found.get("done") or 0)
        asks = found.get("asks")
        if not asks:
            return found, done, ""
        if asks["digest"] == yes:
            break
        taken = said_yes(turn.conv, asks["digest"])
        if not taken and not job_covers(asks, turn):
            return found, done, ask(asks, turn)
        yes = asks["digest"]
    return found, done, "This step did not go through. Read the page and tell him."


def open_address(address, turn):
    return with_yes(lambda _, yes: link.ask("/open", {"who": turn.conv, "address": address, "yes": yes, "sites": link.sites()}), turn)


def act(steps, turn):
    """Takes the steps. What the brain hears."""
    handing.back(turn.conv)
    if used_up(turn):
        return f"Nothing was done. {said('time', detail=link.minutes())}"
    if not isinstance(steps, list) or not steps or not all(isinstance(step, dict) for step in steps):
        return "Nothing was done: give steps, a list such as [{\"do\": \"click\", \"on\": \"e12\"}]."
    if len(steps) > STEPS:
        return f"Nothing was done: that is {len(steps)} steps, and {STEPS} are the most at once."
    if keyring.leaks([str(step.get("text") or "") for step in steps]):
        return "Nothing was done: a step would write a key of the hub, and a key goes to no site."
    try:
        found, done, asked = with_yes(lambda at, yes: link.ask("/act", {"who": turn.conv, "steps": steps[at:], "yes": yes, "sites": link.sites()}, wait=WAIT_S), turn)
    except Problem as problem:
        if problem.code in link.UNSURE:
            return f"{problem} What came of the steps is not known, so read the page before you do anything again."
        return f"{problem.done or 'Nothing'} {'of the steps were' if problem.done else 'was'} done. {problem}"
    about = f"All {done} steps are done." if done == len(steps) else f"{done} of {len(steps)} steps are done, and step {done + 1} is not."
    if done < len(steps) and (found.get("stuck") in link.UNSURE or found.get("pressed") and not asked):
        about = f"{done} of {len(steps)} steps are done, and whether step {done + 1} was is not known, so look before you do it again."
    if asked:
        about = f"{about} {asked}"
    elif found.get("stuck"):
        about = f"{about} {said(found['stuck'], link.box(), found.get('detail') or link.box())}"
    return reading.told(found, about)


def act_on_page(arguments, ctx):
    steps = arguments.get("steps")
    if ctx.brain == "session":
        return through_hub("/v1/browser/act", {"steps": steps if isinstance(steps, list) else []}, ctx, WAIT_S * 2)
    return act(steps, turn_of(ctx))
