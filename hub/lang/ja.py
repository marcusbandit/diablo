"""Japanese, the first language of practice. Its work stays in the modules that do it: furigana.py cuts
and reads, romaji.py spells, japanese.py holds the levels and grammar.py the small words. The profile
points at them and imports them only when asked, so any of them may import hub.lang.

CHARS is the one Japanese script range: hiragana and katakana, the small katakana for Ainu, the CJK
ideographs with extension A and the compatibility block, halfwidth katakana and 々.
"""

import re

from .profile import Profile

CHARS = "\u3005\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f"
POINTS = ("は", "が", "を", "に", "で", "へ", "と", "も", "の", "から", "まで", "や", "か", "ね", "よ")


def _levels():
    from .. import japanese
    return japanese.LEVELS


def _level_samples():
    from .. import japanese
    return japanese.SAMPLES


def _grammar():
    return POINTS


def _tokenize(text):
    from .. import furigana
    return furigana.words(text)


def _readings(text):
    from .. import furigana
    return furigana.readings(text)


def _romanize(text):
    from .. import romaji
    return romaji.from_kana(text)


def _romanized(word):
    from .. import romaji
    return romaji.is_japanese(word)


def _read(text):
    """A word or a reading of it in hiragana, the kanji read out, or None when what is left is not all kana."""
    from .. import furigana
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
    levels=_levels,
    level_samples=_level_samples,
    grammar=_grammar,
    tokenize=_tokenize,
    readings=_readings,
    romanize=_romanize,
    romanized=_romanized,
    read=_read,
)
