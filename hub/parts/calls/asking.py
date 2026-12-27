"""What a call is asked to be, checked, and the card he says yes to. The card holds everything the one on the line is told, so what is not on it, he cannot say."""

import time
from dataclasses import asdict, dataclass

from ... import owner
from ..dialogue import holding
from ..dialogue.words import DANISH, ENGLISH, LANGUAGES
from . import numbers, providers, store

HIGHEST = "Highest price"
LINE_S = 300
WHO_CHARS, WHY_CHARS, TEXT_CHARS = 80, 120, 1200
OPENING = {
    DANISH: "Hej, jeg er en AI-assistent, der ringer for {name} om {why}. Jeg skriver samtalen ned til {name}, men gemmer ingen lyd, så sig endelig til, hvis du ikke vil have det.",
    ENGLISH: "Hello, I'm an AI assistant calling for {name} about {why}. I'm writing this conversation down for {name} but keeping no sound, so please tell me if you'd rather I didn't.",
}
MORE = """- [press 1] and nothing else, when a machine asks for a key, with the keys it asks for.
- [wait] and nothing else, when they ask you to hold on, when you hear a queue, or when a machine is still talking.

On the phone
- When an answering machine takes the call, say in two sentences who you call for and why, and then [hang up].
- When you reached somebody else, ask for the right one, or say sorry and [hang up].
- Before you hang up, say back what was agreed, with day and time."""


class Problem(ValueError):
    """Why there is no such call, in words for the one who asked."""


class Later(Problem):
    """Not now, but at `again_at` it may be tried again."""

    def __init__(self, why, again_at):
        super().__init__(why)
        self.again_at = again_at


@dataclass(frozen=True)
class Asked:
    number: str
    kind: str
    who: str
    why: str
    task: str
    may_say: str
    may_agree: str
    language: str
    minutes: int

    @property
    def phone(self):
        return numbers.Number(self.number, self.kind)

    @property
    def brief(self):
        return "\n".join((f"You call {self.who} about {self.why}.", self.task, f"This you may tell them: {self.may_say}" if self.may_say else "You may tell them nothing else."))

    @property
    def opening(self):
        return OPENING[self.language].format(name=name(), why=self.why.rstrip(" ."))

    def kept(self):
        return asdict(self)


def name():
    return owner.full_name() or owner.called()


def text(arguments, key, most, needed=True):
    found = arguments.get(key)
    found = found.strip() if isinstance(found, str) else ""
    if needed and not found:
        raise Problem(f"{key} is missing")
    if len(found) > most:
        raise Problem(f"{key} is longer than {most} characters")
    return found


def line(arguments, key, most):
    return " ".join(text(arguments, key, most).split())


def wanted(arguments, minutes=None):
    """The call and what it costs. The card and the run both start here, so what he said yes to is what happens. It never takes longer than `minutes`, which
    only a standing order gives. Raises Problem."""
    try:
        number = numbers.checked(arguments.get("number"), providers.abroad())
    except numbers.Refused as refused:
        raise Problem(str(refused)) from None
    language = arguments.get("language") or DANISH
    if language not in LANGUAGES:
        raise Problem("language is da or en")
    asked = Asked(number.full, number.kind, line(arguments, "who", WHO_CHARS), line(arguments, "why", WHY_CHARS), text(arguments, "task", TEXT_CHARS),
                  text(arguments, "may_say", TEXT_CHARS, needed=False), text(arguments, "may_agree", TEXT_CHARS, needed=False), language, min(minutes or providers.most_minutes(), providers.most_minutes()))
    price = providers.price(number)
    if price is None:
        raise Problem("nobody knows what a minute to that number costs, it is set on the Calls page")
    return asked, price


def money(euros):
    return f"€{euros:.2f}"


def card(arguments, minutes=None):
    asked, price = wanted(arguments, minutes)
    most = providers.most(price, asked.minutes)
    parts = [("Task", asked.task), ("May tell", asked.may_say or "Nothing else"), ("May agree to", asked.may_agree or "Nothing"), ("First words", asked.opening)]
    return {
        "header": "Phone call",
        "question": f"Shall I call {asked.who}?",
        "yes": "Yes, make the call",
        "no": "No, don't call",
        "fields": [{"label": "Who", "value": asked.who}, {"label": "Number", "value": asked.phone.shown}, {"label": "Why", "value": asked.why},
                   {"label": "Language", "value": LANGUAGES[asked.language]}, {"label": "At most", "value": f"{asked.minutes} minutes"},
                   {"label": HIGHEST, "value": money(most)}],
        "body": "\n\n".join(f"{label}:\n{words}" for label, words in parts),
    }


def reserve(arguments, where, minutes=None):
    """Sets the money aside and gives the row of a call that is about to be made. Raises Problem."""
    asked, price = wanted(arguments, minutes)
    most = providers.most(price, asked.minutes)
    missing = holding.lacks()
    if missing:
        raise Problem(f"{missing[0][1]} is missing")
    try:
        return store.begin(asked.number, asked.who, {**asked.kept(), "where": where}, most, price, providers.cap())
    except store.Busy:
        raise Later("another call is still going on, and there is one at a time", time.time() + LINE_S) from None
    except store.OverCap as over:
        raise Problem(f"it can cost {money(most)}, and {money(over.spent)} of this month's {money(providers.cap())} is used. The limit is set on the Calls page") from None
