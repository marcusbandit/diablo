"""The owner's Japanese level: how much Japanese Diablo and Milim mix into what they say.

He asked on 2026-12-11 for Japanese he can follow. Full sentences at the end of a reply lost
him, so the Japanese starts at close to nothing and grows with him. On 2026-12-12 he asked that no word
goes into ordinary talk before it is green, confirmed over and over again as learned (hub/green.py).
So the level says how much Japanese a reply may hold and in what shape, and his green words say which.
With no green word that fits, the reply is English.

The level runs from 0 to 5 and is one number for both personas, kept in the setting japanese.level
as "<level>@<epoch the level was set>". It rises by itself one level every japanese.days_per_level
days, up to TIME_CAP, and by STEP each turn he writes or speaks Japanese himself, up to MAX. He sets
it with the japanese_level tool, which also moves it a level up or down. A plain number written
through the settings API is a level set now: the next turn stamps it and the slow rise starts again.

His own Japanese is Japanese script, a romaji phrase of two words or more, or one romaji word from
the everyday words in SAID_ALONE. A lone romaji noun inside English, like a machine named in a
Japanese word, a lamp scene or a name with -sama, is not him speaking Japanese.

Not every reply carries Japanese. A turn gets a [japanese] note in its bracket by chance, with the
green words and a place for one, or always when he used Japanese himself, and then the words he just
used may be said back too; without the note the reply stays English. The intro line (hub/intro.py)
gets the same chance of opening with a green word that can open a line (OPENERS), and kept() takes out
any other Japanese its writer adds.
japanese.mix off stops both.
"""

import math
import random
import re
import threading
import time

from . import cues, fleet, furigana, localenv, owner, personas, romaji, settings, t3link

MAX = 5
TIME_CAP = 2
DAYS_PER_LEVEL = 21
STEP = 0.15
CHANCES = (0.25, 0.3, 0.35, 0.4, 0.5, 0.6)
INTRO_CHANCES = (0.2, 0.25, 0.3, 0.3, 0.35, 0.4)
PLACES = ("at the start", "in the middle", "at the end")

LEVELS = (
    "One word in the whole reply, never a phrase or a sentence, and the English around it carries the meaning.",
    "One word or tiny set phrase in the reply, and the English around it carries the meaning.",
    "One word or short phrase of two or three words in the reply, and the English around it carries the meaning.",
    "One short, simple sentence in polite form, with its English after it.",
    "A sentence or two of simple Japanese where the moment makes the meaning clear, and English for the rest.",
    "Whole short replies in simple Japanese when he talks Japanese with you, and English for anything hard or important.",
)
GREEN_SHOWN = 40
JOINED = 2

OPENERS = frozenset({
    "はい", "だいじょうぶ", "だいじょうぶです", "いいね", "いいですね", "よし", "すぐに", "もちろん", "もちろんです",
    "りょうかい", "りょうかいです", "かしこまりました", "わかりました", "わかった", "おまかせください", "すごい",
    "ありがとう", "ありがとうございます", "どうぞ", "いきましょう",
})

_SCRIPT = re.compile("[々぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]+")
_KANA_RUN = re.compile("[぀-ゟ]+(?:[ \t]+[぀-ゟ]+)*")
_HONORIFIC = re.compile(r"\b[A-Za-z]+-(?:sama|san|kun|chan|sensei|senpai|dono)\b", re.IGNORECASE)
_ASKS = re.compile(
    r"\b(?:say|call|write|read|mean|means|meaning|translate|word|phrase|teach)\b.*\b(?:japanese|nihongo)\b"
    r"|\b(?:japanese|nihongo)\b.*\b(?:say|word|phrase|mean|means|translate)\b"
    r"|日本語で|にほんごで|\bnihongo de\b", re.IGNORECASE)
_MEANS = re.compile(r"\bwhat(?:'s| is| does| do| did)?\b(.*\bmean(?:s\b|\b|ing of\b.*|ing\b))", re.IGNORECASE)
_LOOSE = re.compile(r"[\s,.!?;:…、。！？-]*")
USED_SHOWN = 4
SAID_BACK = 12
NO_JAPANESE = "(No Japanese in this line.)"
ASKED = "(When he asks how to say something in Japanese or what a word means, you may say that word. No other Japanese in this line.)"
_OFF = ("0", "off", "false", "no")
_lock = threading.Lock()

SAID_ALONE = frozenset({
    "はい", "いいえ", "うん", "ありがとう", "どうも", "おはよう", "こんにちわ", "こんにちは", "こんばんわ",
    "こんばんは", "おやすみ", "さようなら", "またね", "じゃあね", "すごい", "だいじょうぶ", "いいね", "よし",
    "もちろん", "すぐに", "りょうかい", "おつかれ", "おつかれさま", "がんばって", "がんばる", "ちょっと", "まって",
    "わかった", "わかりました", "ごめん", "ごめんなさい", "すみません", "おねがい", "おねがいします", "かわいい",
    "たのしい", "おいしい", "ただいま", "おかえり", "いただきます", "ごちそうさま", "はじめまして", "げんき",
    "なるほど", "ほんと", "ほんとう", "やった", "いくぞ", "よろしく", "かしこまりました", "そうですね",
})
NOT_HIS = ("approved mail task", "scheduled task")


def mixing(get=settings.get):
    return str(get("japanese.mix") or "on").strip().lower() not in _OFF


def _number(raw, default):
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


def stored(get=settings.get):
    """(level, epoch it was set or 0 when it was never stamped) from japanese.level."""
    raw = str(get("japanese.level") or "").strip()
    value, _, since = raw.partition("@")
    return _clamp(_number(value, 0.0)), max(0.0, _number(since, 0.0))


def _clamp(value):
    return max(0.0, min(float(MAX), value))


def days_per_level(get=settings.get):
    return max(1.0, _number(get("japanese.days_per_level"), DAYS_PER_LEVEL))


def raw_level(get=settings.get, now=None):
    """The level as a number, with the slow rise since the base was set."""
    now = time.time() if now is None else now
    base, since = stored(get)
    if since <= 0 or base >= TIME_CAP:
        return base
    grown = max(0.0, now - since) / 86400 / days_per_level(get)
    return max(base, min(float(TIME_CAP), base + grown))


def level(get=settings.get, now=None):
    return int(raw_level(get, now))


def store(value, put=settings.set_setting, now=None):
    """Sets the base, and starts the slow rise from here."""
    value = _clamp(value)
    put("japanese.level", f"{value:.2f}@{int(time.time() if now is None else now)}")
    return value


def _not_japanese():
    """Words that parse as romaji but are names here: the personas, the box's machines and the words
    local.env lists for the voice."""
    words = set(personas.PERSONAS)
    for key in ("DIABLO_SAY_JAPANESE", "DIABLO_SAY_ENGLISH", "DIABLO_SAY_AS"):
        for part in str(localenv.get(key) or "").split(","):
            word = part.partition("=")[0].strip().lower()
            if word:
                words.add(word)
    try:
        hosts = t3link.environments()
    except Exception:
        hosts = []
    words.update(host.lower() for host in [*hosts, *fleet.hosts()])
    return words


def words_in(text):
    """The Japanese he used in his line: Japanese script as written, and romaji as kana when it is a
    phrase or one of the everyday words in SAID_ALONE."""
    text = str(text or "")
    found = _SCRIPT.findall(text)
    latin = _HONORIFIC.sub(" , ", _SCRIPT.sub(" , ", text))
    skip = _not_japanese()
    latin = re.sub(r"[A-Za-z']+", lambda match: " , " if match.group(0).lower() in skip else match.group(0), latin)
    for run in _KANA_RUN.findall(romaji.for_speech(latin)):
        words = run.split()
        if len(words) > 1 or words[0] in SAID_ALONE:
            found.append(" ".join(words))
    return found


def has_japanese(text):
    return bool(_SCRIPT.search(str(text or "")))


def asks(text):
    """Whether he asks about Japanese itself: how to say something, or what a Japanese word means."""
    text = str(text or "")
    if _ASKS.search(text):
        return True
    found = _MEANS.search(text)
    words = re.findall("[A-Za-z]+", found.group(1)) if found else []
    return bool(found) and (has_japanese(found.group(1)) or any(word.lower() not in romaji.english() and romaji.is_japanese(word) for word in words))


def his_turn(origin):
    """Whether he wrote or said the line himself, not a mail or a scheduled task run for him."""
    return str(origin or "").strip().lower() not in NOT_HIS


def describe(value):
    whole = int(_clamp(value))
    return (f"Japanese level {whole} of {MAX}: {LEVELS[whole]} The level is how much; which words is only ever his green "
            "ones, which japanese_coach lists.")


def track(text, get=settings.get, put=settings.set_setting, now=None):
    """(level as a number, the Japanese he used) for a turn of his: stamps a level never stamped and
    raises it by STEP when he used Japanese. put None reads without writing."""
    now = time.time() if now is None else now
    used = words_in(text)
    with _lock:
        if put is not None and not stored(get)[1]:
            store(stored(get)[0], put, now)
        current = raw_level(get, now)
        if used:
            current = min(float(MAX), current + STEP)
            if put is not None:
                store(current, put, now)
    return current, used


def _named(word):
    return f"{word['word']} ({word['meaning']})" if word.get("meaning") else word["word"]


def allowance(level, green, rng=random, used=()):
    """How much Japanese a reply may hold at a level and which: his green words (hub/coach.py green_words)
    and the words he just used. "" when there are none."""
    words = [_named(word) for word in (green if len(green) <= GREEN_SHOWN else rng.sample(list(green), GREEN_SHOWN))]
    words = list(used) + [word for word in words if word not in used]
    if not words:
        return ""
    joined = ", with only particles and です between them" if level >= JOINED else ""
    return (LEVELS[level][0].lower() + LEVELS[level][1:] + " The only Japanese words you may use are: " + ", ".join(words)
            + f"{joined}. He has not learned any other yet, so when none of these fits, the whole reply is English.")


def note(text, get=settings.get, put=settings.set_setting, rng=random, now=None, green=()):
    """The [japanese] note for a turn of his, or "". His own Japanese raises the level and always
    gets a note; otherwise one comes by chance, with a place in the reply for it, when he has a green word.
    put None reads without writing, as the standby does."""
    if not mixing(get):
        return ""
    current, used = track(text, get, put, now)
    if asks(text):
        return (f"[japanese, level {int(current)} of {MAX}: he asks about Japanese itself, so say the words he asks for, with "
                "their meaning, and use no other Japanese.]")
    allowed = allowance(int(current), green, rng, used[:USED_SHOWN])
    if used:
        return (f"[japanese, level {int(current)} of {MAX}: he used some Japanese himself ("
                + ", ".join(used[:USED_SHOWN]) + f"). Answer in kind at his level, {allowed}]")
    if not allowed or rng.random() >= CHANCES[int(current)]:
        return ""
    return (f"[japanese, level {int(current)} of {MAX}: this reply may carry a little Japanese, best "
            f"{rng.choice(PLACES)} if it fits, " + allowed + "]")


def openers(green):
    """The green words that can open a spoken line."""
    return [word["word"] for word in green if furigana.hiragana(word.get("reading") or word["word"]) in OPENERS]


def intro_line(text, get=settings.get, rng=random, now=None, green=()):
    """The note for the intro line, or "": now and then it may open with one green word, or say back a
    word he just used."""
    if not mixing(get):
        return ""
    if asks(text):
        return ASKED
    used = words_in(text)
    words = list(dict.fromkeys([word for word in used[:USED_SHOWN] if len(word) <= SAID_BACK] + openers(green)))
    if not words:
        return NO_JAPANESE
    if used:
        return ("(He used some Japanese. You may answer in kind with one of these words and no other Japanese: "
                + ", ".join(words) + ", in kana or kanji, then English.)")
    if rng.random() >= INTRO_CHANCES[level(get, now)]:
        return NO_JAPANESE
    return ("(You may open this line with one of these words and no other Japanese: " + ", ".join(words)
            + ", in kana or kanji, then carry on in English.)")


def kept(line, text, green=()):
    """The intro line without Japanese he has not learned. A word of it that opens the line is cut off,
    and a line with one anywhere else is "". His own name and title may be Japanese. When he asks about
    Japanese, the line stays as it is."""
    line = line or ""
    if asks(text):
        return line
    mine = {word["word"] for word in green} | {furigana.hiragana(word.get("reading") or "") for word in green}
    said = set(_SCRIPT.findall(f"{text or ''} {owner.title()} {owner.name()}")) | {part for word in words_in(text) for part in word.split()}
    allowed = "|".join(re.escape(word) for word in sorted({word for word in mine if len(word) > 1 or furigana.has_kanji(word)} | said,
                                                            key=len, reverse=True) if word)
    allowed = re.compile(f"(?:{allowed}|です|[はがをにのともかね])+" if allowed else "(?!)")
    letters = re.sub("[^a-z]", "", str(text or "").lower())

    def strange(run):
        kana = furigana.hiragana(furigana.in_kana(run))
        spelled = re.sub("[^a-z]", "", (romaji.from_kana(kana) or "").lower())
        return not (allowed.fullmatch(run) or allowed.fullmatch(kana) or len(spelled) > 3 and spelled in letters)

    opening = _SCRIPT.match(line)
    if opening and strange(opening.group(0)):
        raw = cues.expressive(line)
        line = line[_LOOSE.match(line, opening.end()).end():]
        line = line[:1].upper() + line[1:]
        line = cues.Line(line, raw[:cues.lead(raw)] + line) if line else ""
    return "" if any(strange(run) for run in _SCRIPT.findall(line)) else line


def tool(arguments, get=settings.get, put=settings.set_setting, now=None):
    """japanese_level: reports the level, sets it, or moves it a level up or down."""
    arguments = arguments or {}
    step = str(arguments.get("step") or "").strip().lower()
    wanted = None
    if arguments.get("level") not in (None, ""):
        wanted = _number(arguments.get("level"), None)
        if wanted is None:
            return "level must be a number from 0 to 5"
    elif step and step not in ("up", "down"):
        return "step is up or down"
    with _lock:
        current = raw_level(get, now)
        if wanted is not None:
            current = store(round(wanted), put, now)
        elif step:
            current = store(int(current) + (1 if step == "up" else -1), put, now)
    return describe(current)
