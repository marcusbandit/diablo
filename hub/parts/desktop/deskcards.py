"""What the cards the hub asks at his desk by itself have in common, whichever file asks them: the conversation
they stand in, how long they stay, and how a short spoken or typed answer to one is read."""

import re

from ... import personas, questions

CONV = "proactive"
KIND = "proactive"
OFFER_TTL_S = 600
TITLE_CHARS = 90
YES_NO_WORDS = 6
PICK_WORDS = 10
YES = set("""yes yeah yep yup yea sure please ok okay alright go ahead do it play music some put on that
sounds good great lovely absolutely definitely ja gerne course of let's lets the a would love then""".split())
NO = set("""no nope nah not now later don't dont stop skip nej ikke thanks thank you maybe another time pass
i'm im fine good it's its quiet is""".split())
YES_KEYS = {"yes", "yeah", "yep", "yup", "yea", "sure", "please", "ok", "okay", "alright", "absolutely",
            "definitely", "ja", "gerne", "play", "go"}
NO_KEYS = {"no", "nope", "nah", "not", "later", "don't", "dont", "stop", "skip", "nej", "ikke", "pass"}
WORD_RE = re.compile(r"[a-zæøå']+")
TOKEN_RE = re.compile(r"[a-z0-9æøå']+")
PICKS = {"one": 0, "first": 0, "1": 0, "two": 1, "second": 1, "2": 1, "three": 2, "third": 2, "3": 2,
         "four": 3, "fourth": 3, "4": 3, "five": 4, "fifth": 4, "5": 4, "six": 5, "sixth": 5, "6": 5}


def short(text, limit=TITLE_CHARS):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "..."


def plain(text):
    return personas.words(text)


def goes(question):
    """Which answers to a card of his desk settle it with no line in the chat: all of them on the creatine, on practice and on a look at
    a thread, letting go on held work, the no to an offer or a meal."""
    action = question.get("action") or {}
    if action.get("kind") != KIND:
        return None
    checkin, every = action.get("checkin"), list(range(len(question.get("options") or [])))
    if checkin in ("creatine", "practice", "t3_look"):
        return {"quiet": every}
    if checkin == "t3_held":
        return {"quiet": questions.let_go(question)}
    return {"quiet": every[1:2] if checkin in (None, "meal") else []}


def reply_choice(text):
    """0 for a short yes, 1 for a short no, None for anything else, which goes to the brain as usual."""
    low = personas.WAKE_RE.sub("", " ".join(str(text or "").replace("’", "'").lower().split()), count=1)
    words = WORD_RE.findall(low)
    if not words or len(words) > YES_NO_WORDS:
        return None
    joined = " ".join(words)
    if re.search(r"\bwhy not\b", joined):
        rest = WORD_RE.findall(re.sub(r"\bwhy not\b", " ", joined))
        return 0 if all(w in YES for w in rest) else None
    if NO_KEYS.intersection(words) and all(w in NO or w in YES for w in words):
        return 1
    if YES_KEYS.intersection(words) and all(w in YES for w in words):
        return 0
    return None


def pick_choice(text, labels, recommended=None):
    """The option he picked by voice ("option one", "the second", "the recommended one", or its label),
    or None."""
    words = plain(text)
    if not words or len(words) > PICK_WORDS:
        return None
    numbered = [PICKS[word] for word in words if word in PICKS and word != "one"]
    if numbered:
        return numbered[0] if numbered[0] < len(labels) else None
    if "last" in words and labels:
        return len(labels) - 1
    if ("recommended" in words or "recommend" in words) and recommended is not None:
        return recommended
    said = f" {' '.join(words)} "
    hits = [i for i, label in enumerate(labels) if TOKEN_RE.findall(label.lower())
            and f" {' '.join(TOKEN_RE.findall(label.lower()))} " in said]
    if len(hits) == 1:
        return hits[0]
    return 0 if "one" in words and labels else None
