"""Marcus's Japanese level: how much Japanese Diablo and Milim mix into what they say.

Marcus asked on 2026-12-11 for Japanese he can follow. Full sentences at the end of a reply lost
him, so the Japanese starts at close to nothing, single words he knows, and grows with him.

The level runs from 0 to 5 and is one number for both personas. It is kept as japanese.level (the
base) and japanese.level_at (when the base was set). It rises by itself one level every
japanese.days_per_level days, up to TIME_CAP, and by STEP each turn he writes or speaks Japanese
himself, up to MAX. He sets it with the japanese_level tool, which also moves it a level up or down.

Not every reply carries Japanese. A turn gets a [japanese] note in its bracket by chance, with a
place for it, or always when he used Japanese himself; without the note the reply stays English.
The intro line (hub/intro.py) gets the same chance of opening with one simple word.
japanese.mix off stops both.
"""

import random
import re
import time

from . import romaji, settings

MAX = 5
TIME_CAP = 2
DAYS_PER_LEVEL = 21
STEP = 0.15
CHANCES = (0.25, 0.3, 0.35, 0.4, 0.5, 0.6)
INTRO_CHANCES = (0.2, 0.25, 0.3, 0.3, 0.35, 0.4)
PLACES = ("at the start", "in the middle", "at the end")

LEVELS = (
    "single words only, from the easiest he already knows: はい, ありがとう, 大丈夫, いいね, おはよう, "
    "おやすみ, すごい, よし. One word in the whole reply, never a phrase or a sentence, and the English "
    "around it carries the meaning.",
    "one word or a tiny set phrase: the easiest words plus すぐに, もちろん, 了解, お疲れ様, 頑張って, "
    "ちょっと待って, かしこまりました. One in the reply, and a word he may not know yet gets its English "
    "right after it.",
    "a short phrase of two or three words, such as 大丈夫です, いい天気ですね or 行きましょう. One in the "
    "reply, and a new word gets its English right after it.",
    "one short, simple sentence in polite form, such as 今日は寒いですね, with its English after it.",
    "a sentence or two of simple Japanese where the moment makes the meaning clear, and English for "
    "anything new.",
    "whole short replies in simple Japanese when he talks Japanese with you, and English for anything "
    "hard or important.",
)

INTRO_WORDS = (
    ("はい", "大丈夫", "いいね", "よし"),
    ("すぐに", "もちろん", "了解", "大丈夫", "よし"),
    ("すぐに", "もちろん", "かしこまりました", "大丈夫です"),
    ("すぐに", "もちろん", "かしこまりました", "大丈夫です"),
    ("すぐに", "もちろん", "かしこまりました", "大丈夫です"),
    ("すぐに", "もちろん", "かしこまりました", "大丈夫です"),
)

_SCRIPT = re.compile("[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]+")
_OFF = ("0", "off", "false", "no")


def mixing(get=settings.get):
    return str(get("japanese.mix") or "on").strip().lower() not in _OFF


def _number(raw, default):
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _clamp(value):
    return max(0.0, min(float(MAX), value))


def days_per_level(get=settings.get):
    return max(1.0, _number(get("japanese.days_per_level"), DAYS_PER_LEVEL))


def raw_level(get=settings.get, now=None):
    """The level as a number, with the slow rise since the base was set."""
    now = time.time() if now is None else now
    base = _clamp(_number(get("japanese.level"), 0.0))
    since = _number(get("japanese.level_at"), 0.0)
    if since <= 0 or base >= TIME_CAP:
        return base
    grown = max(0.0, now - since) / 86400 / days_per_level(get)
    return max(base, min(float(TIME_CAP), base + grown))


def level(get=settings.get, now=None):
    return int(raw_level(get, now))


def store(value, put=settings.set_setting, now=None):
    """Sets the base, and starts the slow rise from here."""
    value = _clamp(value)
    put("japanese.level", f"{value:.2f}")
    put("japanese.level_at", str(int(time.time() if now is None else now)))
    return value


def words_in(text):
    """The Japanese he used in his line: Japanese script as written, romaji words as kana."""
    text = str(text or "")
    return _SCRIPT.findall(text) + _SCRIPT.findall(romaji.for_speech(_SCRIPT.sub(" ", text)))


def describe(value):
    whole = int(_clamp(value))
    return f"Japanese level {whole} of {MAX}: {LEVELS[whole]}"


def note(text, get=settings.get, put=settings.set_setting, rng=random, now=None):
    """The [japanese] note for a turn of his, or "". His own Japanese raises the level and always
    gets a note; otherwise one comes by chance, with a place in the reply for it."""
    if not mixing(get):
        return ""
    now = time.time() if now is None else now
    if not str(get("japanese.level_at") or "").strip():
        store(_number(get("japanese.level"), 0.0), put, now)
    current = raw_level(get, now)
    used = words_in(text)
    if used:
        current = store(min(float(MAX), current + STEP), put, now)
        return (f"[japanese, level {int(current)} of {MAX}: he used some Japanese himself ("
                + ", ".join(used[:4]) + "). Answer in kind at his level, " + LEVELS[int(current)]
                + " The rest stays English.]")
    if rng.random() >= CHANCES[int(current)]:
        return ""
    return (f"[japanese, level {int(current)} of {MAX}: this reply may carry a little Japanese, best "
            f"{rng.choice(PLACES)} if it fits, " + LEVELS[int(current)] + "]")


def intro_line(text, get=settings.get, rng=random, now=None):
    """The note for the intro line, or "": now and then it may open with one simple word."""
    if not mixing(get):
        return ""
    current = level(get, now)
    words = INTRO_WORDS[current]
    if words_in(text):
        return ("(He used some Japanese. You may answer in kind with one simple Japanese word, such as "
                + " or ".join(rng.sample(words, 2)) + ", in kana or kanji, then English.)")
    if rng.random() >= INTRO_CHANCES[current]:
        return "(No Japanese in this line.)"
    return ("(You may open this line with one simple Japanese word, such as " + " or ".join(rng.sample(words, 2))
            + ", in kana or kanji, then carry on in English.)")


def tool(arguments, get=settings.get, put=settings.set_setting, now=None):
    """japanese_level: reports the level, sets it, or moves it a level up or down."""
    arguments = arguments or {}
    current = raw_level(get, now)
    step = str(arguments.get("step") or "").strip().lower()
    if arguments.get("level") not in (None, ""):
        wanted = _number(arguments.get("level"), None)
        if wanted is None:
            return "level must be a number from 0 to 5"
        current = store(round(wanted), put, now)
    elif step in ("up", "down"):
        current = store(int(current) + (1 if step == "up" else -1), put, now)
    elif step:
        return "step is up or down"
    return describe(current)
