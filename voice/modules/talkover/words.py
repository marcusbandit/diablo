"""What he said over a reply, by its words alone: a stop, something to say, or only a sound of listening."""

import difflib
import re

STOP, WORDS, BACK, NONE = "stop", "words", "back", "none"

STOPS = {
    "en": ("stop", "wait", "no", "nope", "hold on", "hang on", "hold up", "pause", "enough", "that's enough", "shut up", "quiet",
           "be quiet", "hush", "cancel", "never mind", "nevermind", "not that", "one second", "one sec", "one moment",
           "just a second", "just a moment", "stop talking", "stop it", "wait a second", "wait a minute"),
    "da": ("stop", "vent", "nej", "hold op", "lige vent", "vent lige", "stille", "ti stille", "lad være", "øjeblik", "et øjeblik"),
}
BACKS = {
    "en": ("m", "mm", "mmm", "mhm", "hm", "hmm", "mm hmm", "uh", "um", "uh huh", "ah", "aha", "oh", "ooh", "eh", "er", "yeah", "yea", "yep",
           "yup", "yes", "ok", "okay", "k", "right", "sure", "nice", "cool", "great", "good", "wow", "true", "exactly", "perfect", "lovely",
           "ha", "haha", "hahaha", "heh", "hehe", "lol", "i see", "got it", "of course", "thanks", "thank you", "all right", "alright",
           "sounds good", "very good", "makes sense", "fair enough", "fair", "interesting", "really", "huh", "damn", "god", "oh my god",
           "bless you", "so", "and", "but", "well", "like", "you", "bye", "the"),
    "da": ("ja", "jo", "jep", "nå", "tak", "præcis", "fint", "godt", "det er godt", "okay", "klart", "selvfølgelig", "nemlig", "øh", "øhm"),
}
OWN = 0.7
OWN_WORDS = 4
OWN_RUN = 2


def plain(text):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)*", str(text or "").lower().replace("’", "'"))


def _table(rows):
    found = {tuple(plain(phrase)) for phrases in rows.values() for phrase in phrases}
    return found, max(map(len, found))


_STOPS, _LONGEST_STOP = _table(STOPS)
_BACKS, _LONGEST_BACK = _table(BACKS)


def _past(words, table, longest):
    """How many of the first words are one phrase of the table, 0 for none."""
    return next((n for n in range(min(longest, len(words)), 0, -1) if tuple(words[:n]) in table), 0)


def own(words, line):
    """Whether the words are his own line heard back: nearly all of them stand in it in runs of OWN_RUN or more. A
    request that only names what he was talking about is not that."""
    if len(words) < OWN_WORDS:
        return False
    runs = difflib.SequenceMatcher(a=words, b=plain(line), autojunk=False).get_matching_blocks()
    return sum(run.size for run in runs if run.size >= OWN_RUN) / len(words) >= OWN


def kind(text, line=""):
    """STOP when a stop opens it, BACK when it is nothing but sounds of listening, WORDS for anything else real,
    NONE for nothing. line is what he was saying, whose words heard back are nothing."""
    words = plain(text)
    if not words or own(words, line):
        return NONE
    rest = words
    while rest:
        if _past(rest, _STOPS, _LONGEST_STOP):
            return STOP
        n = _past(rest, _BACKS, _LONGEST_BACK)
        if not n:
            return WORDS
        rest = rest[n:]
    return BACK


WAITS = {
    "en": ("wait", "no", "nope", "hold on", "hang on", "hold up", "one second", "one sec", "one moment", "just a second", "just a moment",
           "wait a second", "wait a minute", "not that"),
    "da": ("vent", "nej", "lige vent", "vent lige", "øjeblik", "et øjeblik"),
}
_WAITS, _LONGEST_WAIT = _table(WAITS)


def only(text, tables):
    rest, some = plain(text), False
    while rest:
        n = max(_past(rest, table, longest) for table, longest in tables)
        if not n:
            return False
        some = some or bool(_past(rest, *tables[0]))
        rest = rest[n:]
    return some


def only_stop(text):
    """Whether he said nothing but to stop, with or without a sound of listening before it."""
    return only(text, ((_STOPS, _LONGEST_STOP), (_BACKS, _LONGEST_BACK)))


def waits(text):
    """Whether something of his is to follow: "wait", "no"."""
    return only(text, ((_WAITS, _LONGEST_WAIT), (_BACKS, _LONGEST_BACK), (_STOPS, _LONGEST_STOP)))
