"""Kana to the phonemes the aligner knows (accent/align.py), mora by mora.

The line comes as it is written, so a few morae may be said in two ways: は as わ, へ as え, the う of おう as a long o
and the い of えい as a long e, and an i or u between voiceless sounds with no voice at all. ways() gives every way of a
mora, and the recording decides which one it was."""

_ROWS = {
    "": "あいうえお", "k": "かきくけこ", "g": "がぎぐげご", "s": "さ すせそ", "z": "ざ ずぜぞ", "t": "た  てと", "d": "だ  でど",
    "n": "なにぬねの", "h": "はひ へほ", "b": "ばびぶべぼ", "p": "ぱぴぷぺぽ", "m": "まみむめも", "r": "らりるれろ",
}
VOWELS = "aiueo"
SILENT = {"i": "I", "u": "U"}
VOICELESS = {"k", "ky", "ch", "ts", "sh", "s", "hy", "h", "f", "py", "p", "t", "cl"}
REST, NASAL, STOP, LONG = "pau", "N", "cl", "long"

TABLE = {kana: ([row] if row else []) + [VOWELS[at]] for row, kanas in _ROWS.items() for at, kana in enumerate(kanas) if kana != " "}
TABLE.update({"し": ["sh", "i"], "ち": ["ch", "i"], "つ": ["ts", "u"], "ふ": ["f", "u"], "じ": ["j", "i"], "ぢ": ["j", "i"], "づ": ["z", "u"],
              "や": ["y", "a"], "ゆ": ["y", "u"], "よ": ["y", "o"], "わ": ["w", "a"], "を": ["o"], "ゔ": ["v", "u"],
              "うぃ": ["w", "i"], "うぇ": ["w", "e"], "うぉ": ["w", "o"], "しぇ": ["sh", "e"], "ちぇ": ["ch", "e"], "じぇ": ["j", "e"],
              "てぃ": ["t", "i"], "でぃ": ["d", "i"], "でゅ": ["dy", "u"], "とぅ": ["t", "u"], "どぅ": ["d", "u"],
              "つぁ": ["ts", "a"], "つぃ": ["ts", "i"], "つぇ": ["ts", "e"], "つぉ": ["ts", "o"]})
for _kana, _row in {"き": "ky", "ぎ": "gy", "に": "ny", "ひ": "hy", "び": "by", "ぴ": "py", "み": "my", "り": "ry", "し": "sh", "ち": "ch", "じ": "j"}.items():
    TABLE.update({_kana + small: [_row, vowel] for small, vowel in zip("ゃゅょ", "auo")})
for _small, _vowel in zip("ぁぃぇぉ", "aieo"):
    TABLE["ふ" + _small], TABLE["ゔ" + _small] = ["f", _vowel], ["v", _vowel]


class Unsaid(ValueError):
    """There is no version of a line that is sure to be right."""


class Unknown(ValueError):
    """A mora the aligner has no sound for."""


def _vowel(phones):
    return phones[-1].lower() if phones and phones[-1].lower() in VOWELS else ""


def ways(morae):
    """For each mora the ways it may be said, the likeliest first, each a list of phonemes."""
    out, before = [], ""
    for at, mora in enumerate(morae):
        if mora == "っ":
            found = [[STOP]]
        elif mora == "ん":
            found = [[NASAL]]
        elif mora == "ー":
            if not before:
                raise Unknown(mora)
            found = [[before]]
        elif mora not in TABLE:
            raise Unknown(mora)
        else:
            found = [TABLE[mora]]
        if mora == "は" and at:
            found.append(["w", "a"])
        if mora == "へ" and at:
            found.append(["e"])
        if mora == "う" and before == "o":
            found.insert(0, ["o"])
        if mora == "い" and before == "e":
            found.insert(0, ["e"])
        out.append(found)
        before = _vowel(found[0])
    for at, found in enumerate(out):
        ahead = out[at + 1][0][0] if at + 1 < len(out) else REST
        for way in list(found):
            if len(way) == 2 and way[0] in VOICELESS and way[1] in SILENT and (ahead in VOICELESS or ahead == REST):
                found.append([way[0], SILENT[way[1]]])
    return out


def holds(morae):
    """For each mora whether it only holds the sound before it: ー, the う of おう, っ and ん."""
    out, before = [], ""
    for mora in morae:
        vowel = _vowel(TABLE.get(mora, [])) or before
        alone = mora in ("っ", "ん", "ー") or len(TABLE.get(mora, [])) == 1 and bool(before) and (vowel == before or (before, vowel) in (("o", "u"), ("e", "i")))
        out.append(alone)
        before = "" if mora in ("っ", "ん") else vowel
    return out
