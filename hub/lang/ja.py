"""Japanese, the first language of practice. Its work stays in the modules that do it: furigana.py cuts
and reads, romaji.py spells, and the practice part keeps his level and the small words. Furigana.py and
romaji.py take the script range from hub/kana.py, never from here.
"""

import re

from .. import furigana, romaji
from ..kana import CHARS
from .profile import Profile

LEVELS = (
    "One word in the whole reply, never a phrase or a sentence, and the English around it carries the meaning.",
    "One word or tiny set phrase in the reply, and the English around it carries the meaning.",
    "One word or short phrase of two or three words in the reply, and the English around it carries the meaning.",
    "One short, simple sentence in polite form, with its English after it.",
    "A sentence or two of simple Japanese where the moment makes the meaning clear, and English for the rest.",
    "Whole short replies in simple Japanese when he talks Japanese with you, and English for anything hard or important.",
)
# What an ordinary reply sounds like at each level, for the level picker in the practice settings. Invented lines.
SAMPLES = (
    "The rain stops around noon, so take your 傘 just in case.",
    "おはよう. The rain stops around noon, so the walk can wait.",
    "The rain stops around noon. 傘を持って, just in case.",
    "雨は昼に止みます。The rain stops around noon.",
    "雨は昼に止みます。傘を持って行ってください。After that it stays dry all afternoon.",
    "雨は昼に止みますよ。午後はずっと晴れです。散歩はその後にしましょう。",
)
ONE_FOR_ANOTHER = (
    (("sorry", "i am sorry"), ("ごめん", "ごめんなさい", "すみません")),
    (("thank you", "thanks", "thank you very much"), ("ありがとう", "ありがとうございます", "どうも")),
    (("i understand", "understood", "got it"), ("分かりました", "了解", "了解です")),
    (("i do not understand",), ("分からない", "わかりません", "分かりません")),
    (("good morning",), ("おはよう", "おはようございます")),
    (("good night",), ("おやすみ", "おやすみなさい")),
    (("thank you for the meal", "thanks for the meal"), ("ごちそうさま", "ごちそうさまでした")),
    (("house", "home"), ("家", "うち")),
)
ASKED_INSTEAD = (("うまい", "おいしい"),)
LEANING = frozenset("は が を に で へ と も の から まで や か ね よ です ます でした ですね ですよ ですか この その あの".split())
POINTS = ("は", "が", "を", "に", "で", "へ", "と", "も", "の", "から", "まで", "や", "か", "ね", "よ")


def _grammar():
    return POINTS


def _tokenize(text):
    return furigana.words(text)


def _readings(text):
    return furigana.readings(text)


def _romanize(text):
    return romaji.from_kana(text)


def _romanized(word):
    return romaji.is_japanese(word)


def _read(text):
    """A word or a reading of it in hiragana, the kanji read out, or None when what is left is not all kana."""
    reading = furigana.hiragana(furigana.in_kana(text)).replace(" ", "")
    return reading if re.fullmatch("[\u3041-\u3096\u30fc]+", reading) else None


PROFILE = Profile(
    code="ja",
    name="Japanese",
    stt_code="ja",
    chars=CHARS,
    spaced=False,
    romanized_ok=False,
    reading_aid="furigana",
    scores_pronunciation=True,
    pitch_standard="Tokyo",
    levels=lambda: LEVELS,
    level_samples=lambda: SAMPLES,
    grammar=_grammar,
    tokenize=_tokenize,
    readings=_readings,
    romanize=_romanize,
    romanized=_romanized,
    read=_read,
    one_for_another=ONE_FOR_ANOTHER,
    asked_instead=ASKED_INSTEAD,
    leaning=LEANING,
)
