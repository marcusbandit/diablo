"""Expression cues in spoken replies: the one catalogue of what the voice may be told, and the parser.

A cue is a Fish Audio direction written into a reply: [satisfied] at the start of a sentence, [sighing]
or [break] where the sound or pause falls, or a pair such as <whisper>...</whisper> around a few words.
CATALOGUE lists every cue, from Fish's own reference (docs/voice.md, Expression cues). Nothing else
counts as a cue, so ordinary brackets, code, links and [1] stay part of the reply.

`read` turns what the model wrote into a Line: a str holding the reply without its cues, the text every
screen, log, search, history and backup voice gets, with `expressive` beside it, exactly as written.
Because a Line is the plain reply, whatever does not know about cues can never show or say one; only
the Fish paths ask for `voiced`.

A cue that makes the voice yell is not offered (measured, docs/voice.md): [excited] comes out as strained
as an exclamation mark, so nobody has it, and [shouting] and <forceful> are only for when he asks.

`id` never changes, and `face` is where a later change names the expression in assets/faces for it.
"""

import re
from dataclasses import dataclass

from . import personas

EMOTION, TONE, SOUND, PAUSE, SCOPED = "emotion", "tone", "sound", "pause", "scoped"
BOTH = (personas.DIABLO, personas.MILIM)
MILIM_ONLY = (personas.MILIM,)
NOBODY = ()
KEY = "voice.cues"


@dataclass(frozen=True)
class Cue:
    id: str
    kind: str
    tag: str
    who: tuple = BOTH
    also: tuple = ()
    face: str = ""
    asked: bool = False


def _plain(kind, names, who=BOTH):
    return [Cue(name.replace(" ", "_"), kind, name, who) for name in names.split(", ")]


CATALOGUE = tuple(
    _plain(EMOTION, "happy, sad, angry, calm, nervous, confident, surprised, satisfied, delighted, scared, "
                    "worried, upset, frustrated, depressed, empathetic, embarrassed, disgusted, moved, proud, relaxed, "
                    "grateful, curious, sarcastic")
    + _plain(EMOTION, "disdainful, unhappy, anxious, indifferent, uncertain, doubtful, confused, disappointed, "
                      "regretful, guilty, ashamed, jealous, envious, hopeful, optimistic, pessimistic, nostalgic, lonely, "
                      "bored, contemptuous, sympathetic, compassionate, determined, resigned")
    + _plain(EMOTION, "excited, hysterical", NOBODY)
    + [
        Cue("hurried", TONE, "in a hurry tone", also=("hurried",)),
        Cue("shouting", TONE, "shouting", asked=True),
        Cue("screaming", TONE, "screaming", NOBODY),
        Cue("whispering", TONE, "whispering", also=("whisper", "whispers")),
        Cue("soft", TONE, "soft tone", also=("soft", "softly")),
        Cue("emphasis", TONE, "emphasis"),
        Cue("laughing", SOUND, "laughing", MILIM_ONLY, also=("laugh", "laughs", "laughter")),
        Cue("chuckling", SOUND, "chuckling", MILIM_ONLY, also=("chuckle", "chuckles")),
        Cue("sobbing", SOUND, "sobbing", NOBODY),
        Cue("crying_loudly", SOUND, "crying loudly", NOBODY),
        Cue("sighing", SOUND, "sighing", also=("sigh", "sighs")),
        Cue("groaning", SOUND, "groaning", also=("groan", "groans")),
        Cue("panting", SOUND, "panting"),
        Cue("gasping", SOUND, "gasping", also=("gasp", "gasps")),
        Cue("yawning", SOUND, "yawning", also=("yawn", "yawns")),
        Cue("snoring", SOUND, "snoring"),
        Cue("clear_throat", SOUND, "clear throat", also=("clears throat", "clearing throat")),
        Cue("audience_laughing", SOUND, "audience laughing", NOBODY),
        Cue("background_laughter", SOUND, "background laughter", NOBODY),
        Cue("crowd_laughing", SOUND, "crowd laughing", NOBODY),
        Cue("break", PAUSE, "break", also=("short break",)),
        Cue("long_break", PAUSE, "long-break", also=("long break", "long pause")),
    ]
    + [Cue(f"scoped_{name}", SCOPED, name, asked=name == "forceful") for name in
       ("whisper", "emphasis", "soft", "fast", "slow", "stress", "forceful")]
)

BY_ID = {cue.id: cue for cue in CATALOGUE}
_BRACKETS = {name: cue for cue in CATALOGUE if cue.kind != SCOPED for name in (cue.tag, *cue.also)}
_PAIRS = {cue.tag: cue for cue in CATALOGUE if cue.kind == SCOPED}
OPENERS = "\"'([“‘「『"
STRENGTHS = ("slightly", "very", "extremely")

_TOKEN = re.compile(
    r"(?P<code>```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)|(?<!`)(?P<tick>`+)(?!`)[^\n]*?(?<!`)(?P=tick)(?!`))"
    r"|\[(?P<strength>(?:" + "|".join(STRENGTHS) + r")[ ])?(?P<name>"
    + "|".join(re.escape(name) for name in sorted(_BRACKETS, key=len, reverse=True)) + r")\](?!\()"
    r"|<(?P<close>/?)(?P<pair>" + "|".join(_PAIRS) + r")>",
    re.IGNORECASE | re.DOTALL)
_GLUED = re.compile(r"[A-Za-z0-9_)\]]")
_GLUED_ENDS = re.compile(r"\s+[^\W\d_]|[,;!?]|\.(?:\s|\Z)|\s*\Z")
_STARTS = re.compile(r"(?:\A|[\n.!?…。！？、]|(?:\n|\A)[ \t]*(?:[-*+•]|\d{1,3}[.)]))[\"')”’*_]*\s*\Z")
_NAMED = re.compile(r"\s*(?:\Z|[.,;:!?)]|(?:and|or)\b)")
_WORD = re.compile(r"\w")


class Line(str):
    """A reply, or one line of it, without its cues. `expressive` is the same words with them."""

    def __new__(cls, text="", expressive=None):
        line = super().__new__(cls, text)
        line.expressive = str(text) if expressive is None else str(expressive)
        return line

    def strip(self, chars=None):
        return Line(super().strip(chars), self.expressive.strip(chars))

    def __add__(self, other):
        return Line(super().__add__(other), self.expressive + expressive(other))


@dataclass(frozen=True)
class _Part:
    text: str
    cue: Cue = None
    strength: str = ""
    close: bool = False


def expressive(text):
    return str(getattr(text, "expressive", text) or "")


def _meant(raw, found, after_cue):
    """Whether a bracketed catalogue name is a cue here and not a word of the reply: a button called
    [Break], items[break], or the mood was [happy]. A cue is lower case, or capitalised where a sentence
    starts; only a sound or a pause may touch the word before it; and a feeling named at the end of a
    sentence, or beside an and, is a word."""
    cue = _BRACKETS[found.group("name").lower()]
    before = raw[:found.start()]
    starts = after_cue or bool(_STARTS.search(before[-12:] if len(before) > 12 else before))
    inner = found.group(0)[1:-1]
    if not inner.islower() and not (starts and inner[1:].islower()):
        return False
    if before and not after_cue and _GLUED.match(before[-1]):
        return cue.kind in (SOUND, PAUSE) and bool(_GLUED_ENDS.match(raw, found.end()))
    return starts or cue.kind in (SOUND, PAUSE) or not _NAMED.match(raw, found.end())


def _parts(raw):
    out, at, cue_end = [], 0, -1
    for found in _TOKEN.finditer(raw):
        if found.group("code") is not None:
            continue
        if found.group("name"):
            if not _meant(raw, found, found.start() == cue_end):
                continue
            cue = _BRACKETS[found.group("name").lower()]
            part = _Part(found.group(0), cue, (found.group("strength") or "").strip().lower())
        else:
            part = _Part(found.group(0), _PAIRS[found.group("pair").lower()], close=bool(found.group("close")))
        if found.start() > at:
            out.append(_Part(raw[at:found.start()]))
        out.append(part)
        at = cue_end = found.end()
    if at < len(raw):
        out.append(_Part(raw[at:]))
    return out


def _joined(left, right):
    """left and right with the cue between them gone: one space where there were two, none before a stop."""
    if not left or left[-1].isspace():
        if right.startswith("\n") and (not left or left.endswith("\n")):
            return left + right[1:]
        return left + right.lstrip(" \t")
    if right[:1] in (" ", "\t"):
        return left + right
    if left[-1] in ".!?" and right[:1].isascii() and right[:1].isalnum():
        return left + " " + right
    return left + right


def read(raw):
    """What the model wrote as a Line: the words without the cues, and the words exactly as written."""
    raw = str(raw or "")
    parts = _parts(raw)
    if not any(part.cue for part in parts):
        return Line(raw, raw)
    out, gap = "", False
    for part in parts:
        if part.cue is not None:
            gap = gap or part.cue.kind != SCOPED
            continue
        if gap:
            if out.endswith((" ", "\t")) and part.text[:1] in tuple(".,!?;:") + ("\n",):
                out = out.rstrip(" \t")
            out = _joined(out, part.text)
        else:
            out += part.text
        gap = False
    return Line(out.rstrip() if gap else out, raw)


def used(text):
    """The ids of the cues in a reply, in order, each once."""
    return list(dict.fromkeys(part.cue.id for part in _parts(expressive(text)) if part.cue))


def lead(raw):
    """How much of raw is the cues it opens with, and the space around them."""
    at = 0
    for part in _parts(raw):
        if part.cue is None:
            return at + len(part.text) - len(part.text.lstrip()) if at else 0
        at += len(part.text)
    return at


def mapped(line, change):
    """change(text) done to a line without touching its cues: to the words, and to each stretch of words
    between the cues. A plain str is only changed."""
    if not isinstance(line, Line):
        return change(line)
    return Line(change(str(line)), between(line.expressive, change))


def _marked(line):
    """([(letters before it, cue)], the letters themselves) of a line."""
    marks, letters = [], ""
    for part in _parts(expressive(line)):
        if part.cue is None:
            letters += "".join(char for char in part.text.lower() if char.isalnum())
        else:
            marks.append((len(letters), part))
    return marks, letters


def over(words, line):
    """`words` with the cues of `line` put where they fall in it, for an app that sends a reply back
    without its Markdown. Counted in letters, so only the same words can match: others stay plain."""
    marks, found = _marked(line)
    letters = [at for at, char in enumerate(words) if char.isalnum()]
    return _put(words, letters, marks) if marks and len(found) == len(letters) else words


def part_of(words, line):
    """`words`, a stretch of the reply `line`, with the cues that fall in that stretch, or words as they are
    when it is no part of it."""
    marks, whole = _marked(line)
    letters = [at for at, char in enumerate(words) if char.isalnum()]
    start = whole.find("".join(words[at].lower() for at in letters)) if marks and letters else -1
    if start < 0:
        return words
    end = start + len(letters)
    here = [(count - start, part) for count, part in marks
            if (start < count <= end if part.close or count == len(whole) else start <= count < end)]
    return _put(words, letters, here) if here else words


def _put(words, letters, marks):
    out, last = "", 0
    for count, part in marks:
        ends = part.close or count == len(letters)
        at = (letters[count - 1] + 1 if count else 0) if ends else letters[count]
        while not ends and at > last and words[at - 1] in OPENERS:
            at -= 1
        while part.close and words[at:at + 1] and words[at] in ".!?…。！？":
            at += 1
        at = max(at, last)
        if part.cue.kind == SCOPED:
            tag = part.text
        elif count == len(letters):
            at, tag = len(words), " " + part.text
        else:
            tag = part.text + " "
        out += words[last:at] + tag
        last = at
    return Line(words, out + words[last:])


def placed(line, sent):
    """Where the cues a voice was sent sit among the words of a line: [[index of the word the cue comes
    before, the cue as written], ...], for a card that shows them while it follows the words. Left out
    are the ones the line sent lacks, such as a pair on a model that takes none."""
    out, text = [], ""
    given = [(part.cue.id, part.close) for part in _parts(str(sent)) if part.cue]
    for part in _parts(expressive(line)):
        if part.cue is None:
            text += part.text
        elif (part.cue.id, part.close) in given:
            del given[:given.index((part.cue.id, part.close)) + 1]
            out.append([len(text.split()), part.text])
    return out if len(text.split()) == len(str(line).split()) else []


def between(raw, change):
    out = []
    for part in _parts(raw):
        if part.cue is not None or not _WORD.search(part.text):
            out.append(part.text)
            continue
        core = part.text.strip()
        lead = part.text[:len(part.text) - len(part.text.lstrip())]
        tail = part.text[len(part.text.rstrip()):]
        out.append(lead + change(core) + tail)
    return "".join(out)


def after(line, rest):
    """`rest`, the end of a line whose first words were dropped, with the cues the line opens with."""
    if not isinstance(line, Line) or str(rest) == str(line):
        return line if isinstance(line, Line) else rest
    parts, lead = _parts(line.expressive), []
    while parts and (parts[0].cue is not None and parts[0].cue.kind != SCOPED or not parts[0].text.strip()):
        lead.append(parts.pop(0).text)
    if not rest or any(part.cue for part in parts):
        return Line(rest)
    return Line(rest, "".join(lead).strip() + " " + rest if lead else rest)


def join(lines):
    lines = [line for line in lines if line]
    if any(isinstance(line, Line) for line in lines):
        return Line(" ".join(lines), " ".join(expressive(line) for line in lines))
    return " ".join(lines)


def calmly(line):
    """A line as a voice is sent it, told to stay calm (docs/voice.md): no line of practice is shouted. Its words stay the
    line's, so the cue is never shown and only a voice that performs cues gets it."""
    text = str(line or "")
    return Line(text, f"[calm] {text}") if text.strip() else text


class Reader:
    """The sentences of a reply as Lines, in order. A pair left open over a sentence end is closed there
    and opened again on the next one, and a cue alone on a line goes to the line after it."""

    def __init__(self):
        self.open = []
        self.held = ""

    def line(self, raw):
        raw = f"{self.held} {raw}".strip() if self.held else str(raw)
        before = "".join(f"<{name}>" for name in self.open)
        still = list(self.open)
        for part in _parts(raw):
            if part.cue is None or part.cue.kind != SCOPED:
                continue
            if not part.close:
                still.append(part.cue.tag)
            elif part.cue.tag in still:
                still.remove(part.cue.tag)
        said = read(raw)
        if not _WORD.search(said):
            self.held = raw
            return Line("", "")
        self.held, self.open = "", still
        after = "".join(f"</{name}>" for name in reversed(self.open))
        return Line(str(said).strip(), before + raw + after)


def allowed(cue, persona):
    return personas.of(persona) in cue.who


def on(get):
    return str(get(KEY) or "on").strip().lower() not in ("0", "off", "false", "no")


def voiced(text, persona=None):
    """A line as Fish gets it: every cue in Fish's own spelling, the ones this persona never uses left
    out, and only whole pairs kept."""
    if not isinstance(text, Line):
        return str(text or "")
    parts = [part for part in _parts(text.expressive) if part.cue is None or allowed(part.cue, persona)]
    whole, waiting = set(), {}
    for at, part in enumerate(parts):
        if part.cue is None or part.cue.kind != SCOPED:
            continue
        if not part.close:
            waiting.setdefault(part.cue.tag, at)
        elif part.cue.tag in waiting:
            whole.update((waiting.pop(part.cue.tag), at))
    out = ""
    for at, part in enumerate(parts):
        if part.cue is None:
            out += part.text.lstrip(" ") if out.endswith(" ") else part.text
        elif part.cue.kind == SCOPED:
            out += f"<{'/' if part.close else ''}{part.cue.tag}>" if at in whole else ""
        else:
            out += f"[{part.strength + ' ' if part.strength else ''}{part.cue.tag}]"
    return out.strip()


def for_model(text, model):
    """Fish documents the pairs for S3 Pro only, so an S2 model gets the brackets without them."""
    if not str(model or "").startswith("s2"):
        return text
    return unpaired(text)


def unpaired(text):
    return "".join(part.text for part in _parts(str(text)) if part.cue is None or part.cue.kind != SCOPED)


def has(text):
    """Whether it holds a cue some voice is sent."""
    return any(part.cue and part.cue.who for part in _parts(str(text or "")))


def listed(persona, kind):
    cues = [cue for cue in CATALOGUE if cue.kind == kind and allowed(cue, persona) and not cue.asked]
    return ", ".join(f"<{cue.tag}>" if kind == SCOPED else f"[{cue.tag}]" for cue in cues)


SUITS = {
    personas.DIABLO: (
        "Yours are the quiet ones: [satisfied] when something went well, [calm] or [confident] for plain news, "
        "[curious], [sarcastic] or [disdainful] for a dry aside, [sighing] for a chore that fought back, "
        "[empathetic] or [soft tone] when he is tired or low. You never laugh, so there is no laughing cue in "
        "your list."),
    personas.MILIM: (
        "Yours are the bright ones: [happy] or [delighted] for good news, [curious] for a question, "
        "[proud] when he did well, [chuckling] now and then when something is funny, [empathetic] or [soft tone] "
        "when he is tired or low. A laughing cue stands alone: never write out the laugh. "
        "Cheerful is never loud."),
}


def section(persona):
    """The charter's part on cues, built from the catalogue, the same bytes every time."""
    persona = personas.of(persona)
    return f"""# How your voice carries feeling

Your voice can act. On a line marked "spoken aloud", one from the phone assistant, a voice note, or a typed line whose bracket says your answer is read aloud, you may write cues into the reply. The voice performs them and the hub takes them out of all he reads. Write none on any other turn, in a draft, or in anything you pass to a tool.

Use them sparingly. Most short replies need none or one, and a longer one at most two or three. One feeling per sentence, at its start, and only where the moment has that feeling: an ordinary fact is said plainly. A pause or a sound goes exactly where it falls, and a pair goes around the few words it changes. {SUITS[persona]}

Only these exist, spelled exactly like this. Anything else in brackets is read as text.
Feelings: {listed(persona, EMOTION)}.
Delivery: {listed(persona, TONE)}.
Sounds: {listed(persona, SOUND)}.
Pauses: {listed(persona, PAUSE)}.
Around words: {listed(persona, SCOPED)}, closed the same way, like <whisper>not a word to him</whisper>.
[shouting] and <forceful> only when he asks for a shout.

When you talk about a cue itself, name it without its brackets, or in backticks in the chat."""
