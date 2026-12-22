"""Plain orders a part carries out at once, with no brain in it: a light, a wake packet.

A part's `quick` names a Quick. Jev is asked about all of them in one question, "action", so it picks
one of their actions or none. `picks` then says whether this line really is such an order, and `run`
carries it out. A line `run` hands back with None goes on to the brain as any other.
"""

from dataclasses import dataclass

from . import parts


@dataclass(frozen=True, kw_only=True)
class Quick:
    """One part's plain orders.

    kind     what a decision calls them
    about    what they are, in the question Jev is asked
    topic    what a line has to be about for them, in Jev's words for none of them
    actions  what Jev may pick, each with what it means
    asks     what else Jev is asked about such an order, by name
    picks    (decision, text, answer, images, event, needs_context) to the order as a dict, or None
    run      (text, order, event) to a Done, or None when the brain should have the line
    first    runs before a command for his desktop is looked for, on a locked desk too
    shown    how `python -m hub.route show` describes them
    order    their place in what Jev reads"""

    kind: str
    about: str
    topic: str
    actions: dict
    picks: object
    run: object
    asks: object = dict
    first: bool = False
    shown: str = ""
    order: int = 100


@dataclass(kw_only=True)
class Done:
    """What came of a plain order: what was done, the reply, and what the next line may point back at.

    device, before and action are kept with the event for "it", undo and again. refreshes names the
    panels it changed. after(conv, origin, text) is a coroutine that goes on beside the reply."""

    did: str
    reply: str
    model: str
    ok: bool = True
    device: object = None
    before: object = None
    action: object = None
    refreshes: tuple = ()
    after: object = None


def listed():
    return sorted((part.load(part.quick) for part in parts.PARTS if part.quick and parts.running(part.id)), key=lambda quick: quick.order)


def questions():
    """Jev's questions about them: which action the line is, then what each part asks beside it."""
    found = listed()
    if not found:
        return {}
    actions = {name: means for quick in found for name, means in quick.actions.items()}
    actions["none"] = f"anything else: a question, several different things, or not about {' or '.join(quick.topic for quick in found)}"
    about = ", or ".join(quick.about for quick in found)
    asked = {"action": {"type": "choice", "instructions": f"Is the new line one direct change Diablo can do without thinking: {about}",
                        "criteria": actions}}
    for quick in found:
        asked.update(quick.asks())
    return asked


def pick(decision, text, answer=None, images=False, event=None, needs_context=False):
    """Marks the decision with the plain order the line is, if any. A later one sees what an earlier one picked."""
    for quick in listed():
        order = quick.picks(decision, text, answer, images, event, needs_context)
        if order is not None:
            decision.direct = {"kind": quick.kind, **order}
    return decision


def of(decision):
    """The Quick that carries out the order a decision holds, or None."""
    kind = (decision.direct or {}).get("kind") if decision is not None else None
    return next((quick for quick in listed() if quick.kind == kind), None) if kind else None
