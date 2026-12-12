"""A spoken line heard in the window the ears reopen after a question is his answer to it.

When Diablo or Milim asks Marcus something aloud, the desk ears reopen the mic for a short while
(voice/ears.py, ears.question_follow_s). A line heard there reaches /v1/chat with `answering`: the
question, the reply it was said in, who asked and how long ago. Every layer before the brain then
reads the line as the answer (2026-12-11: "I like Ado better", heard as "I like the auto better",
got an intro line about switching to the auto setting):

- no plain command, desktop act, light change, boot, card command or new thread fires on it, and
  Jev is not asked;
- it goes to the persona who asked, unless a name opens the line;
- the intro line acknowledges it as an answer to that question;
- the brain's bracket names the question it answers.

Names in the reply are matched by sound (sounds_like), so Whisper's "auto" for the singer Ado is
read as Ado. A line that opens with a name ("Diablo, next song") keeps its commands, and the intro
and the brain still learn what was asked just before.

Settings: answer.window_s (the oldest question a line can answer, WINDOW_S).
"""

import difflib
import re
from dataclasses import dataclass, field

from . import personas

WINDOW_S = 120.0
QUESTION_CHARS = 400
SAID_CHARS = 1500
OPTIONS_MAX = 12

# Words that open sentences or fill them, never a name he could be choosing.
COMMON = set("""
a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each either few for from further
had has have having he her here hers herself him himself his how i if in into is it its itself just
let me more most my myself neither no nor not now of off on once one only or other our ours out over
own same she should so some such than that the their theirs them then there these they this those
through to too two three under until up very was we were what when where which while who whom why
will with would you your yours yourself shall may might must ok okay yes yeah yep nope sure well
sir please thanks thank right very certainly course indeed alright fine good great better best like
likes liked prefer rather want first second third last next other another option options choice
pick choose here's that's it's what's which's i'm i'll i'd you're you'll
diablo milim marcus monday tuesday wednesday thursday friday saturday sunday today tomorrow tonight
""".split())

QUOTED = re.compile(r"[\"“”「『]([^\"“”「」『』]{2,40})[\"“”」』]")
CJK = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]{2,}")
CAPITALISED = re.compile(r"\b[A-Z][\w'\-]*(?:\s+[A-Z][\w'\-]*)*")
WORD = re.compile(r"[^\W\d_][\w']*", re.U)
CHOICE = re.compile(r"(?=.*\b(?:which|or|better|best)\b)"
                    r"(?=.*(?:\byou (?:\w+ )?(?:like|want|prefer|fancy|take|pick|choose)\b|\b(?:shall|should) (?:i|it|we)\b"
                    r"|\bsounds? (?:better|best)\b))"
                    r"(?!.*\byou (?:\w+ )?(?:like|want|take|pick|choose) (?:to|for|when|if)\b)", re.I | re.S)
OFFER = re.compile(r"\b(?:shall|should) i\b|\b(?:do|would) you (?:want|like) me to\b|\bwant me to\b", re.I)


@dataclass
class Asked:
    """The question a spoken line answers."""
    question: str
    said: str = ""
    persona: str = None
    age_s: float = 0.0
    named: bool = False
    options: list = field(default_factory=list)

    @property
    def quiet(self):
        """Whether the line runs no quick path at all: true unless a name opens it."""
        return not self.named


def window_s():
    from . import settings

    try:
        return max(5.0, min(float(settings.get("answer.window_s") or WINDOW_S), 900.0))
    except (TypeError, ValueError):
        return WINDOW_S


def _flat(value, limit):
    text = " ".join(str(value or "").split())
    return text[:limit]


def parse(raw, text, limit=None):
    """The Asked a client sent with the line, or None when it sent none, it is empty or too old."""
    if not isinstance(raw, dict):
        return None
    question = _flat(raw.get("question"), QUESTION_CHARS)
    said = _flat(raw.get("said"), SAID_CHARS)
    if not question:
        return None
    try:
        age = max(0.0, float(raw.get("age_s") or 0.0))
    except (TypeError, ValueError):
        age = 0.0
    if age > (window_s() if limit is None else limit):
        return None
    named = bool(personas.named(text)) and bool(personas.strip_name(text).strip(" \t,.!?;:"))
    listed = raw.get("options") if isinstance(raw.get("options"), list) else []
    extra = [_flat(o, 60) for o in listed if isinstance(o, str) and o.strip()]
    return Asked(question=question, said=said, persona=personas.valid(raw.get("persona")), age_s=age,
                 named=named, options=options(" ".join(x for x in (said, question) if x), extra))


def options(said, extra=()):
    """The names a question could be choosing between: quoted words, Japanese words and capitalised
    names in the reply it was said in, plus any the client listed. Never a common word."""
    found = []

    def add(name):
        name = name.strip(" \t,.!?;:'\"")
        key = name.lower()
        if not name or key in COMMON or any(key == f.lower() for f in found):
            return
        if not CJK.search(name) and all(w.lower() in COMMON for w in WORD.findall(name)):
            return
        found.append(name)

    for name in extra:
        add(name)
    for match in QUOTED.finditer(said or ""):
        add(match.group(1))
    for match in CJK.finditer(said or ""):
        add(match.group(0))
    openers = []
    for match in CAPITALISED.finditer(said or ""):
        words = [w for w in match.group(0).split() if w.lower() not in COMMON]
        if not words:
            continue
        # A word that only opens a sentence ("Sounds good.") is weak evidence of a name: last.
        before = (said or "")[:match.start()].rstrip()
        if (not before or before[-1] in ".!?:\n") and len(match.group(0).split()) == 1:
            openers.append(words[0])
            continue
        add(" ".join(words))
        if len(words) > 1:
            for word in words:
                add(word)
    for word in openers:
        add(word)
    return found[:OPTIONS_MAX]


def names_in(label):
    """An option's label and each of its own words that could be a name, for matching by sound."""
    words = [w for w in WORD.findall(str(label or "")) if len(w) >= 3 and w.lower() not in COMMON]
    return [str(label or "")] + [w for w in words if w != label]


def sound(word):
    """A rough spelling of how a word sounds: voiced and voiceless consonants fall together, vowel
    runs keep their first vowel, silent letters and doubles go. "auto" and "Ado" both sound "ato"."""
    w = re.sub(r"[^a-z]", "", str(word or "").lower())
    if not w:
        return ""
    for spelled, said in (("tch", "c"), ("ch", "c"), ("sh", "s"), ("th", "0"), ("ph", "f"), ("ck", "k"),
                          ("qu", "kw"), ("gh", "")):
        w = w.replace(spelled, said)
    w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k").replace("x", "ks")
    w = w.translate(str.maketrans("dbgvz", "tpkfs"))
    if len(w) > 3 and w.endswith("e"):
        w = w[:-1]
    w = re.sub(r"(?<=[^aeiouy])h", "", w)
    w = re.sub(r"([aeiouy])[aeiouy]+", r"\1", w)
    return re.sub(r"(.)\1+", r"\1", w)


def sounds_like(heard, name):
    """Whether words he said sound like a name, though they are not spelled like it."""
    a, b = re.sub(r"[^a-z]", "", heard.lower()), re.sub(r"[^a-z]", "", name.lower())
    if not a or not b or a == b or len(b) < 3:
        return False
    sa, sb = sound(a), sound(b)
    if not sa or not sb or (sa[0] != sb[0] and not (sa[0] in "aeiouy" and sb[0] in "aeiouy")):
        return False
    if sa == sb:
        return True
    return min(len(sa), len(sb)) >= 4 and difflib.SequenceMatcher(None, sa, sb).ratio() >= 0.8


def heard_as(text, names):
    """[(his words, the name they likely are)] for each name his line seems to say without spelling
    it, from spans of one to three of his words. A name he spelled right needs no help."""
    words = WORD.findall(str(text or ""))
    lower = " ".join(w.lower() for w in words)
    out = []
    for name in names:
        if not re.search(r"[a-z]", name.lower()) or name.lower() in lower:
            continue
        size = max(1, len(name.split()))
        for width in sorted({size, 1, 2}):
            hit = None
            for start in range(0, len(words) - width + 1):
                span = words[start:start + width]
                if any(w.lower() in COMMON for w in span):
                    continue
                if sounds_like("".join(span), name):
                    hit = " ".join(span)
                    break
            if hit:
                out.append((hit, name))
                break
    return out


def meaning(asked, text):
    """One plain line on what the names in his line likely are, or ""."""
    pairs = heard_as(text, asked.options) if asked is not None else []
    if not pairs:
        return ""
    return "; ".join(f'"{heard}" is most likely "{name}"' for heard, name in pairs)


def note(asked, text):
    """The brain's bracket line for a line that answers a question asked aloud."""
    age = f"{round(asked.age_s)} s ago" if asked.age_s >= 1 else "just now"
    line = (f'(He is answering the question you asked him aloud {age}: "{asked.question}". Take this line as '
            "his answer to it, never as a new command, a desktop action or a setting to switch")
    if asked.named:
        line = (f'(You asked him aloud {age}: "{asked.question}". He opened this line with a name, so it may be '
                "a new request; if it is not, it is his answer to that question")
    found = meaning(asked, text)
    if found:
        line += f". It came through speech to text, which mishears names: {found}"
    elif asked.options:
        line += ". It came through speech to text, which mishears names; the names you offered were " + \
            ", ".join(asked.options)
    return line + ".)"


def intro_note(asked, text):
    """The line under his words in the intro's prompt (hub/intro.py)."""
    if asked is None:
        return ""
    if asked.named:
        return (f'You just asked him aloud: "{asked.question}". He opened these words with a name, so they may be '
                "a new request: acknowledge them as he means them.")
    line = f'He is answering the question you just asked him aloud: "{asked.question}".'
    if asked.options:
        line += " Names in it: " + ", ".join(asked.options) + "."
    found = meaning(asked, text)
    if found:
        line += f" Speech to text misheard a name: {found}."
    if asked.options and CHOICE.search(asked.question):
        line += " The question offered him a choice, so when he names one the label is PICK."
    elif OFFER.search(asked.question):
        line += " You offered to do something, so when he says yes the label is ORDER."
    return line + " When he also asks for something done in these words, the label is ORDER."
