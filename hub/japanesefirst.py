"""Which reading of a clip to take while a practice question asks him to speak Japanese.

A speech to text model told English writes a short Japanese word as the English that sounds like it,
so for those turns the Japanese reading comes first (voice/stt.py at the desk, hub/stt.py for clips
sent to the hub). What he plainly said in English stays English: that he does not know, that he wants
a hint or to skip, that practice is to end, a name, or a whole sentence. The word asked for never turns
silence, noise or another word into a right answer: a reading counts only as what it sounds like, and a
model is told the word only when an unbiased reading already came close to it and none is another word of practice. Whisper told Japanese may
translate an English word, so when the English reading is the meaning asked about, only a reader that
writes down sounds can still find the Japanese in it. Whisper told English does the same the other way: a
whole Japanese sentence may come out as an English one that tidies what he got wrong, so where the two readings
are each a sentence of another language, the clip is read once more without being told one (referee), and only a
reading that is English there is taken for his words.
"""

import re

from . import answers, personas, romaji, route

WORST_LOGPROB = -1.25
SURE_LOGPROB = -0.55
CHARS_PER_S = 14.0
SENTENCE_WORDS = 4
MIXED_WORDS = 3
CARRIED = 0.6
NOISE = frozenset(("こ",))
NATIVE = re.compile("[\u3040-\u309f\u3400-\u4dbf\u4e00-\u9fff]")
LATIN = re.compile("[A-Za-z]")
CLAUSE = re.compile("[.,;:!?。、！？]+")
SENSES = re.compile(r"[,;/]|\bor\b|\([^)]*\)")


def believable(text, logprob=None, seconds=0.0):
    """Whether a Japanese reading is what was said: Japanese script, not one of the lines a model makes
    up over noise, and not more than anyone says in that time."""
    said = "".join(answers.SCRIPT.findall(str(text or "")))
    return (bool(said) and said not in NOISE and not answers.INVENTED.search(text) and (logprob is None or logprob > WORST_LOGPROB)
            and (not seconds or len(text.strip()) <= 4 + CHARS_PER_S * seconds))


def _steers(text):
    """Whether an English line, or a clause of it, of more than one word steers practice or calls an
    assistant, as in "wakaranai, I don't know"."""
    return any(len(answers.plain(part, fold=False).split()) > 1 and bool(answers.control(part) or personas.ANY_NAME.search(part))
               for part in (text, *CLAUSE.split(text)))


def _sentence(text, logprob):
    words = answers.plain(text, fold=False).split()
    if len(words) < SENTENCE_WORDS or logprob is not None and logprob <= SURE_LOGPROB:
        return False
    return not any(word not in romaji.english() and romaji.is_japanese(word) for word in words)


def _ordered(text):
    """Whether an English line too long to be a guess is an order about the home, mail or a reminder,
    which Whisper told Japanese would translate."""
    if answers.guesswork(text):
        return False
    found = route.features(text)
    return bool(found["request"] and (found["home"] or found["mail"] or found["reminder"]))


def _spelled_out(text):
    """Whether a reading has no hiragana and no kanji, the way a model told Japanese writes down the
    sound of English."""
    return not NATIVE.search(text)


def _mixed(text):
    return bool(answers.SCRIPT.search(text)) and len(answers.plain(text).split()) >= MIXED_WORDS


def _japanese_of(text):
    return sum(map(len, answers.SCRIPT.findall(text)))


def _unsaid(english, readings):
    """The Japanese sentence an English reading may be a translation of, or "": it is Japanese throughout, and the English
    does not carry it, as it does where he said both."""
    return next((text for text in readings if NATIVE.search(text) and not LATIN.search(text) and len(answers.sound(text)) >= answers.LONG_SOUND
                 and _japanese_of(english) < CARRIED * _japanese_of(text)), "")


def pick(english, readers, expect, logprob=None, seconds=0.0, biased=None, meaning="", faithful=0, kept=None, referee=None):
    """The words of a clip while expect, the Japanese asked for, is open. english is the English
    reading, readers give (text, logprob) Japanese readings in the order they are trusted, or None, and
    biased is one told the expected words, asked only when another came close to a word: a whole sentence is left as it was
    heard, since the words it was told could put his mistake right. meaning is the English of
    what is asked, and the first faithful readers are those that never translate. referee gives the reading of a model
    told no language, asked only where an English sentence stands against a Japanese one. kept is a list that gets every
    reading there is, two that are alike too, the one given back first, for whoever has to make sense of them together (hub/parts/practice/tutor.py)."""
    found, translated = [], []
    text = _picked(str(english or "").strip(), readers, expect, logprob, seconds, biased, meaning, faithful, found, referee, translated)
    if kept is not None:
        if text in found:
            found.remove(text)
        english = text if translated else str(english or "").strip()
        kept[:] = [one for one in (text, *found, *[english] * (english != text)) if one]
    return text


def _picked(english, readers, expect, logprob, seconds, biased, meaning, faithful, readings, referee=None, translated=None):
    if english and (answers.said_right(english, expect) == answers.RIGHT or _steers(english)):
        return english
    if english and answers.matches(english, [sense.strip() for sense in SENSES.split(meaning) if sense.strip()]):
        readers, biased = readers[:faithful], None
    mixed = _mixed(english)
    for at, read in enumerate(readers):
        text, sure = read() or ("", None)
        text = str(text or "").strip()
        if not text or sure is not None and sure <= WORST_LOGPROB:
            continue
        if not answers.SCRIPT.search(text):
            if answers.said_right(text, expect) == answers.RIGHT:
                return text
            if not at and answers.plain(text):
                break
            continue
        if not believable(text, sure, seconds):
            continue
        readings.append(text)
        if answers.said_right(text, expect) == answers.RIGHT and not mixed:
            return text
    if mixed or _sentence(english, logprob) or _ordered(english):
        said = _unsaid(english, readings) if referee else ""
        heard = str((referee() if said else "") or "")
        if not heard or LATIN.search(heard) or not NATIVE.search(heard):
            return english
        translated.append(english)
        if answers.said_right(said, expect) == answers.RIGHT:
            return said
        biased = None
    close = [text for text in readings if answers.near(text, expect) and not answers.another(text, expect)]
    if biased and close and len(answers.sound(close[0])) < answers.LONG_SOUND and not answers.clearly_other(readings, expect):
        text, sure = biased() or ("", None)
        if believable(text, sure, seconds) and answers.near(text, expect):
            readings.append(text.strip())
            return text.strip()
    if answers.control(english) or not readings:
        return english
    if close:
        return close[0]
    return english if english and _spelled_out(readings[0]) else readings[0]
