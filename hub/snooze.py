"""What a short answer to something brought up to him means: done, leave it, or again later, and in how long."""

import re

from . import personas

SNOOZE_MAX_MIN = 24 * 60
REPLY_WORDS = 8
SNOOZE_REPLY_WORDS = 24
DONE, SNOOZE, DISMISS = 0, 1, 2
WORD_RE = re.compile(r"[a-z0-9æøå']+")
DONE_WORDS = {"done", "did", "finished", "took", "taken", "yes", "yeah", "yep", "yup", "complete", "completed", "ja"}
DONE_FILL = DONE_WORDS | {"i", "it", "i've", "ive", "have", "already", "just", "now", "sir", "thanks", "thank", "you",
                          "that", "all", "is", "it's", "its", "and", "ok", "okay"}
SNOOZE_WORDS = {"snooze", "later", "again", "remind", "postpone", "delay"}
SNOOZE_CUES = SNOOZE_WORDS | {"in", "give", "after", "another", "more", "wait"}
NOT_YET = ("not", "yet")
SNOOZE_FILL = SNOOZE_CUES | {"not", "yet", "no", "nope", "could", "can", "would", "will", "you", "please", "me", "it", "that",
                             "this", "about", "for", "by", "sir", "thanks", "thank", "ok", "okay", "just", "i", "i'll",
                             "need", "the", "reminder", "time", "a", "bit", "little", "while", "haven't", "havent", "nej",
                             "ikke", "tell", "ask", "and", "then", "now", "diablo"}
NO_OPEN = {"no", "nope", "nah", "not", "haven't", "havent", "later", "nej", "ikke"}
DISMISS_WORDS = {"dismiss", "cancel", "skip", "stop", "forget", "ok", "okay", "thanks", "thank", "got", "noted",
                 "understood", "alright", "mind"}
DISMISS_FILL = DISMISS_WORDS | {"it", "that", "this", "the", "reminder", "you", "never", "about", "sir", "please", "fine",
                                "i", "just", "i've", "ive", "all", "right", "diablo"}
VAGUE = {"yes", "yeah", "yep", "yup", "ja", "ok", "okay", "alright", "sir", "thanks", "thank", "you", "please", "just", "do",
         "it", "that", "did", "i", "got"}
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
           "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
           "fifty": 50, "sixty": 60, "ninety": 90, "couple": 2, "few": 3}
TENS = {"twenty", "thirty", "forty", "fifty"}
AMOUNT = r"(\d+(?:[.,]\d+)?|(?:twenty|thirty|forty|fifty)[\s-](?:one|two|three|four|five|six|seven|eight|nine)|" \
         r"a\s+couple\s+of|a\s+few|couple\s+of|few|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")"
UNIT = r"(min|mins|minute|minutes|hr|hrs|hour|hours)\b"
DURATION_RE = re.compile(rf"\b{AMOUNT}\s+(?:more\s+)?{UNIT}")
HALF_HOUR_RE = re.compile(r"\bhalf\s+(?:an\s+)?hour\b")
QUARTER_RE = re.compile(r"\bquarter\s+(?:of\s+)?(?:an\s+)?hour\b")
HOUR_HALF_RE = re.compile(r"\b(?:an|one)\s+hour\s+and\s+a\s+half\b")
SPAN = "(?:" + "|".join(found.pattern for found in (HOUR_HALF_RE, HALF_HOUR_RE, QUARTER_RE, DURATION_RE)) + ")"
SPAN_RE = re.compile(SPAN)
AGAIN_RE = re.compile(rf"\b(?:remind|tell|ask)\s+me\s+(?:about\s+(?:it|this|that)\s+)?again\s+(?:in\s+|after\s+)?{SPAN}"
                      r"(?:[\s,]+(?:please|diablo|sir|thanks|thank\s+you|ok|okay))*[\s.!?]*$")


def plain(text):
    low = personas.WAKE_RE.sub("", " ".join(str(text or "").replace("’", "'").lower().split()), count=1)
    return WORD_RE.findall(low)


def _amount(raw):
    raw = raw.strip().replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        pass
    words = raw.replace("-", " ").split()
    if len(words) == 2 and words[0] in TENS and words[1] in NUMBERS:
        return NUMBERS[words[0]] + NUMBERS[words[1]]
    for word in reversed(words):
        if word in NUMBERS:
            return NUMBERS[word]
    return None


def snooze_minutes(text):
    """The time named in a reply ("in ten minutes", "half an hour", "2 hours") in whole minutes, or None."""
    low = " ".join(str(text or "").lower().split())
    if re.search(r"\bago\b", low):
        return None
    if HOUR_HALF_RE.search(low):
        return 90
    if HALF_HOUR_RE.search(low):
        return 30
    if QUARTER_RE.search(low):
        return 15
    found = DURATION_RE.search(low)
    if not found:
        return None
    amount = _amount(found.group(1))
    if amount is None or amount <= 0:
        return None
    minutes = amount * 60 if found.group(2).startswith("h") else amount
    return int(max(1, min(SNOOZE_MAX_MIN, round(minutes))))


def reply_choice(text):
    """A spoken or typed answer to a reminder: (option index, minutes or None), or (None, None). Every word
    has to belong to the answer, so a line with a subject of its own ("stop the music", "remind me to
    call in two hours") is the brain's."""
    words = plain(text)
    if not words or len(words) > SNOOZE_REPLY_WORDS:
        return None, None
    minutes = snooze_minutes(text)
    if minutes is not None:
        low = " ".join(str(text).replace("’", "'").lower().split())
        rest = plain(SPAN_RE.sub(" ", low))
        if all(w in SNOOZE_FILL for w in rest) or (NO_OPEN.intersection(words[:3]) and AGAIN_RE.search(low)):
            return SNOOZE, minutes
        return None, None
    if len(words) > REPLY_WORDS:
        return None, None
    if str(text).strip().endswith("?") and not {"remind", "snooze"}.intersection(words):
        return None, None
    if all(w in SNOOZE_FILL for w in words) and (NOT_YET in set(zip(words, words[1:])) or SNOOZE_WORDS.intersection(words)):
        return SNOOZE, None
    if DONE_WORDS.intersection(words) and all(w in DONE_FILL for w in words):
        return DONE, None
    if DISMISS_WORDS.intersection(words) and all(w in DISMISS_FILL for w in words):
        return DISMISS, None
    return None, None


def vague(text):
    """A bare yes or ok, which fits any open question as well as a reminder."""
    words = plain(text)
    return bool(words) and all(w in VAGUE for w in words)


def minutes_words(minutes):
    minutes = int(minutes)
    if minutes % 60 == 0 and minutes >= 60:
        hours = minutes // 60
        return "an hour" if hours == 1 else f"{hours} hours"
    if minutes == 30:
        return "half an hour"
    if minutes == 90:
        return "an hour and a half"
    return "a minute" if minutes == 1 else f"{minutes} minutes"
