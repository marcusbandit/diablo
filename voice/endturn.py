"""When has Marcus finished talking? A pause is not an end.

A breath or a moment to think is 1 to 2 seconds of quiet in the middle of a sentence. The
ears used to close the turn after 1.2 s, so he rushed. Now a short quiet only counts once
the words so far read as a finished sentence; if they trail off, the ears hold longer, and
a hard cap on the whole turn keeps them from waiting forever. Once he has talked for more
than LONG_TALK_S he is telling something at length, with long pauses and fillers between
sentences, so nothing shorter than ears.silence_long_s of quiet ends it, and the words are
read only then (2026-12-09, a 90 s note cut off at the cap and full stops ending long talk
after 2 s). ears.adaptive 0, as in dictation, keeps the plain base quiet.

A full stop proves little: Whisper puts one after "I was thinking." and "First, the." too. So
mid_thought() reads what the line leaves open, whatever mark it ends on: a filler, a clause with
no second half, "here is the short version", "two things", a list with only its first point. Such
a line waits ears.silence_open_s, also when it is as short as a command, and
ears.silence_think_s after long talk.

    ears.silence_s         quiet that ends a short turn whose words are finished (default 2.0)
    ears.silence_open_s    quiet that ends a turn whose words trail off (default 4.5)
    ears.silence_long_s    quiet that ends a turn after more than LONG_TALK_S of talk (default 4.5)
    ears.silence_think_s   quiet that ends long talk whose words leave something open (default 7.0)
    ears.silence_short_s   quiet that ends a short command like "next song" (default 1.0)
    ears.go_on_s           seconds he can go on without the name after a line (voice/goeson.py, default 5)
    ears.turn_max_s        longest turn in seconds (default 480)
    ears.adaptive          1 to read the words, 0 for the plain base quiet always (default 1)
    ears.own_voice_end     1 lets only his voice keep a turn open (voice/ownvoice.py) (default 1)

They are hub settings, read each minute by voice/ears.py, and fall back to the same names
in ~/.config/diablo/config.toml, flat or as an [ears] table. The old silence_tail_s sets the
base quiet only while ears.silence_s is not set, and the hub always sends that one.
"""

import re
from dataclasses import dataclass

DEFAULTS = {
    "ears.silence_s": "2.0",
    "ears.silence_open_s": "4.5",
    "ears.silence_long_s": "4.5",
    "ears.silence_think_s": "7.0",
    "ears.silence_short_s": "1.0",
    "ears.go_on_s": "5",
    "ears.turn_max_s": "480",
    "ears.adaptive": "1",
    "ears.own_voice_end": "1",
}

OFF = ("0", "false", "no", "off")

# Words nobody ends a sentence on, even when the transcript put a full stop after them.
OPEN_WORDS = frozenset("""
    and but because or nor if unless though although whether than the a an of to with without
    uh um uhh umm er erm ah hm hmm
    og eller fordi øh øhh øhm
""".split())

HANGING_WORDS = frozenset("for from about into at by my your our their every very if".split())
BARE_WORDS = frozenset("""
    i we he she they i'm we're is are was were will would could should can want need think
    when while like maybe
""".split())
ASKING = frozenset("what where who whose why how which yes yeah no".split())

# Short closings that stand as a full turn even when the transcript has no full stop.
CLOSINGS = frozenset("please thanks thank you sir now again".split())

# A command is this many words at most: "next song", "workspace 3", "lights off". Measured
# 2026-11-11: such lines waited 2.1 s, and 3.4 s when Whisper left the full stop off.
COMMAND_WORDS = 4
# ...and takes this long to say at most. Longer talk is a sentence, so its pauses are first
# read at the base quiet, as before, and a breath costs no extra speech to text.
COMMAND_SPEECH_S = 1.8
# More talk than this is no quick question: he is telling something, and pauses are thinking.
LONG_TALK_S = 6.0

ENDING_PUNCT = ".?!"
LEAD = r"(?:(?:so|and|but|okay|ok|well|right|now|yeah|yes|no|um|uh|also|then|diablo|milim)\W+)*"
THINGS = (r"(?:things?|questions?|points?|problems?|issues?|reasons?|ideas?|tasks?|requests?|steps?|options?|"
          r"changes?|parts?|items?|examples?)")
NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
COUNT = r"(?:" + "|".join(NUMBERS) + r"|[2-9]|10|an?other|one more|one last|a couple(?: of)?|a few|several|some|multiple)"
PAUSE = r"(?:second|sec|moment|minute)"

ANNOUNCES = re.compile(
    r"(?:"
    r"\b(?:here(?:'s| is| are)|this is) (?:the|my|an?|what|how)\b(?:\W+[\w']+){0,3}?\W+"
    r"(?:thing|deal|idea|plan|problem|situation|issue|question|version|story|list|thought|gist|background|context)s?"
    r"|\bthe (?:\w+ )?(?:thing|problem|point|idea|question|issue) is"
    r"|\blet me (?:think|see|explain|start|start over|rephrase|finish)"
    r"(?: (?:about )?(?:that|this|it|again)| for an? " + PAUSE + r")*"
    r"|\bthe following|\bas follows|\b(?:tell|ask) you something|\b(?:one more|another) thing"
    r"|\bi(?:'ve| have|'ve got| got| have got| had) an? (?:\w+ )?(?:idea|question|request|task|problem|thought)"
    r"|\bi(?:'m| am| was| were|'ve been) (?:just )?(?:thinking|wondering|going to say)"
    r"|\bwhat i (?:mean|want|need) is|(?:^|\W )(?:you know|guess) what|(?:^|, )you know|(?:^|, )i mean|\b(?:sort|kind) of"
    r")$", re.I)
HOLDS = re.compile(
    r"^" + LEAD + r"(?:(?:just|wait|give me)\W+)*(?:(?:hold on|hang on|bear with me)(?:\W+(?:for )?(?:just )?(?:one|an?) " + PAUSE + r")?"
    r"|(?:just )?(?:one|an?) " + PAUSE + r")(?: please)?$", re.I)
COUNTED = re.compile(r"\b(?P<count>" + COUNT + r")\W+(?:[\w']+\W+){0,2}?" + THINGS + r"\b", re.I)
COUNTS = re.compile(r"^" + LEAD + r"(?:(?:i|i've|we|we've|there|there's|here|here's|it's|you)\b.*)?" + COUNTED.pattern
                    + r"(?:\W+[\w']+){0,5}$", re.I)
STEMS = re.compile(
    r"^" + LEAD + r"(?:"
    r"(?:i|we)(?:'d| would)?(?: really| just| also)? (?:want|need|like|think|guess|mean|feel like|wonder)(?: you| that)?"
    r"|(?:can|could|would|will) you(?: please| maybe| just| also)*"
    r"|so|well|also|basically|actually|anyway|like"
    r")$", re.I)
CLAUSE = re.compile(
    r"^" + LEAD + r"(?:if|when|while|unless|whenever|as soon as|although|even though|since|(?:every|the next|next) time)"
    r"\s+(?:i|we|you|he|she|it|they|the|my|there|that|this|someone|somebody|anyone)\b[^,]*$", re.I)
MAIN_CLAUSE = re.compile(
    r"(?:\W+[\w']+){2,}?\W+(?:remind|turn|tell|open|close|play|pause|start|stop|set|send|let|do|make|show|call|wake|give|"
    r"add|put|get|ask|check|dim|cancel|lock|unlock|switch|mute|unmute|skip|move|boot|shut|launch|restart|raise|lower|increase|"
    r"decrease|change|save|delete|remove|hide|book|order|buy|write|read|find|look|search|run|note|schedule|snooze|text|email|"
    r"message|notify|bring|resume|then|can|could|please|you should|i want|i'd|i'll|i will|it will|it'll)\W+\w", re.I)
CLAUSE_WORDS = 12
FIRST_ITEM = re.compile(
    r"(?:^|[.!?;:,]\s*|\b(?:so|and|okay|well|um|uh)\s+)"
    r"(?:(?:firstly|first of all|first off|for starters|to begin with|number one|step one|for one thing|on (?:the )?one hand)\b"
    r"|first(?=\s*[,:]|\s+(?:i|we|you|the|there|it|let's|my|please)\b))", re.I)
LAST = r"\blastly\b|\blast(?= (?:one|thing|of all|point|question)\b)|(?:^|[.!?;:,]\s*|\band (?:the )?)last(?=\s*[,:]| is\b)"
NEXT_ITEM = re.compile(
    LAST + r"|\b(?:second(?:ly)?(?=\W)(?<!\ba second)(?<!\bone second)|third(?:ly)?|then|next(?! (?:week|month|year|time|door)\b)|after that|number two|step two|finally|"
    r"on the other hand)\b", re.I)
LAST_ITEM = re.compile(LAST + r"|\b(?:finally|that's (?:it|all)|that is (?:it|all))\b", re.I)
ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
TRAILING_MARKS = (",", ";", ":", "-", "...", "\u2026", "\u2014", "\u2013")


@dataclass(frozen=True)
class Policy:
    base_s: float = 2.0
    open_s: float = 4.5
    long_s: float = 4.5
    think_s: float = 7.0
    max_s: float = 480.0
    short_s: float = 1.0
    adaptive: bool = True
    own_voice: bool = True
    go_on_s: float = 5.0

    @classmethod
    def from_cfg(cls, cfg):
        def lookup(key):
            if key in cfg:
                return cfg[key]
            group, _, name = key.partition(".")
            nested = cfg.get(group)
            return nested.get(name) if name and isinstance(nested, dict) else None

        def number(keys, default, low, high):
            for key in keys:
                raw = lookup(key)
                if raw in (None, ""):
                    continue
                try:
                    return min(max(float(raw), low), high)
                except (TypeError, ValueError):
                    continue
            return default

        base = number(("ears.silence_s", "silence_tail_s"), cls.base_s, 0.3, 10.0)
        longer = number(("ears.silence_open_s",), cls.open_s, 0.3, 15.0)
        long_quiet = max(number(("ears.silence_long_s",), cls.long_s, 0.3, 15.0), longer, base)
        def flag(key):
            return str(lookup(key) if lookup(key) is not None else "1").strip().lower() not in OFF

        return cls(
            base_s=base,
            open_s=max(longer, base),
            long_s=long_quiet,
            think_s=max(number(("ears.silence_think_s",), cls.think_s, 0.3, 20.0), long_quiet),
            short_s=min(number(("ears.silence_short_s",), cls.short_s, 0.3, 10.0), base),
            max_s=number(("ears.turn_max_s",), cls.max_s, 5.0, 600.0),
            adaptive=flag("ears.adaptive"),
            own_voice=flag("ears.own_voice_end"),
            go_on_s=number(("ears.go_on_s",), cls.go_on_s, 0.0, 20.0),
        )


def words_of(text):
    return re.findall(r"[\w']+", text.lower())


def _bare(text):
    return text.strip().replace("\u2019", "'").rstrip("\"')]} ")


def sentences_in(text):
    """The sentences of a transcript, without the marks they end on."""
    return [part.strip() for part in re.split(r"[.?!\u2026]+(?:\s+|$)", _bare(text)) if words_of(part)]


def list_open(text):
    """Whether he has named points and not given them all: "three things" with one said so far, or a
    "first" with nothing after it."""
    text = _bare(text)
    if LAST_ITEM.search(text):
        return False
    counted = COUNTED.search(text)
    said = str(counted.group("count")).lower() if counted else ""
    wanted = NUMBERS.get(said) or (int(said) if said.isdigit() else 0)
    if wanted:
        after = text[counted.end():]
        named = max((at for at, word in enumerate(ORDINALS, 1) if re.search(rf"\b{word}(?:ly)?\b", after, re.I)), default=0)
        told = len(sentences_in(after)[1:]) if not re.match(r"\s*[.:?!,]", after) else len(sentences_in(after.lstrip(" .:?!,")))
        if COUNTS.match(sentences_in(text[:counted.end()])[-1]):
            return max(named, told) < wanted
    first = FIRST_ITEM.search(text)
    return bool(first) and not NEXT_ITEM.search(text, first.end())


def mid_thought(text):
    """True when the words leave something open, whatever mark the transcript ends on: a filler or a
    joining word last, a clause without its second half, an announcement, a list just begun."""
    text = _bare(text or "")
    words = words_of(text)
    if not words:
        return False
    if text.endswith(TRAILING_MARKS) or words[-1] in OPEN_WORDS:
        return True
    last = sentences_in(text)[-1].rstrip(" ,;:")
    if HOLDS.match(last) or ANNOUNCES.search(last) or COUNTS.match(last) or list_open(text):
        return True
    if text.endswith("?"):
        return False
    bare = not text.endswith(tuple(ENDING_PUNCT)) and not ASKING.intersection(words_of(last))
    if words[-1] in HANGING_WORDS or bare and words[-1] in BARE_WORDS:
        return True
    if STEMS.match(last):
        return True
    return bool(CLAUSE.match(last)) and len(words_of(last)) <= CLAUSE_WORDS and not MAIN_CLAUSE.search(last)


def trails_off(text):
    """True when the words so far read like the middle of a thought, not its end.

    Empty text is not a trail: nothing was heard, so there is nothing to wait for.
    """
    words = words_of(text)
    if not words:
        return False
    if mid_thought(text):
        return True
    return not _bare(text).endswith(tuple(ENDING_PUNCT)) and words[-1] not in CLOSINGS


def is_command(text):
    """A short line that stands on its own: a few words that leave nothing open.

    No full stop needed, since Whisper often leaves it off a two word line. Numbers count as
    an ending here ("workspace 3"), unlike in trails_off.
    """
    text = (text or "").strip()
    words = words_of(text)
    return bool(words) and len(words) <= COMMAND_WORDS and not mid_thought(text)


def quiet_needed(text, policy, talk_s=0.0):
    """Seconds of quiet that end a turn whose words so far are `text`, after talk_s of talk."""
    if not policy.adaptive:
        return policy.base_s
    if long_talk(policy, talk_s):
        return policy.think_s if mid_thought(text) else policy.long_s
    if is_command(text):
        return policy.short_s
    return policy.open_s if trails_off(text) else policy.base_s


def long_talk(policy, talk_s):
    """True once he has talked long enough that nothing under the long quiet ends the turn.

    Dictation and the other plain base quiet uses (ears.adaptive 0) keep their own pause.
    """
    return policy.adaptive and talk_s > LONG_TALK_S


def first_check_s(policy, heard_s=0.0):
    """The quiet at which the words are first read: soon enough for a short command to end.

    heard_s is the talk so far; past COMMAND_SPEECH_S it is no command, and the base decides.
    """
    if not policy.adaptive or heard_s > COMMAND_SPEECH_S:
        return policy.base_s
    return min(policy.short_s, policy.base_s)


def decide(quiet_s, text, policy, talk_s=0.0):
    """'end' or 'wait' for this much quiet after these words and talk_s of talk.

    text None means the words are not known (the check failed or was not run): the base
    quiet decides, or the long quiet after long talk.
    """
    if text is None:
        needed = policy.long_s if long_talk(policy, talk_s) else policy.base_s
        return "end" if quiet_s >= needed else "wait"
    return "end" if quiet_s >= quiet_needed(text, policy, talk_s) else "wait"
