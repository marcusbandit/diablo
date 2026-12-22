"""Language gate for Diablo's replies: the languages named as arguments, two-letter codes, nothing else.

Reads text on stdin, exits 0 when the reply may pass, 1 when it is the wrong
language. Detection is conservative: when uncertain, the reply passes, because
dropping a good reply is worse than a rare slip through. Kana says it is Japanese;
Danish counts Norwegian and Swedish as kin. Without arguments: English, Japanese, Danish.
"""

import sys

SPOKEN = ("en", "ja", "da")
KIN = {"da": ("no", "sv")}
SCRIPTS = {"ru": (0x0400, 0x04FF), "uk": (0x0400, 0x04FF), "bg": (0x0400, 0x04FF), "sr": (0x0400, 0x04FF),
           "ko": (0xAC00, 0xD7AF), "ar": (0x0600, 0x06FF), "fa": (0x0600, 0x06FF), "ur": (0x0600, 0x06FF),
           "he": (0x0590, 0x05FF), "th": (0x0E00, 0x0E7F), "el": (0x0370, 0x03FF), "hi": (0x0900, 0x097F)}

# Common English and Danish signals that beat a bad short-text guess.
SIGNS = (
    " the ", " and ", " is ", " it ", " my ", " sir", " lord", " not ",
    " that ", " this ", " have ", " will ", " jeg ", " ikke", " og ",
    " har ", " det ", " til ", " med ", " for ",
)


def has_kana(text):
    return any("\u3040" <= ch <= "\u30ff" for ch in text)


def has_han(text):
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def wrong_script(text, spoken=SPOKEN):
    own = [SCRIPTS[code] for code in spoken if code in SCRIPTS]
    for ch in text:
        if any(first <= ord(ch) <= last for first, last in own):
            continue
        if (
            "\u0400" <= ch <= "\u04ff"   # Cyrillic
            or "\uac00" <= ch <= "\ud7af"  # Hangul
            or "\u0600" <= ch <= "\u06ff"  # Arabic
            or "\u0590" <= ch <= "\u05ff"  # Hebrew
            or "\u0e00" <= ch <= "\u0e7f"  # Thai
            or "\u0370" <= ch <= "\u03ff"  # Greek
            or "\u0900" <= ch <= "\u097f"  # Devanagari
            or "\u0980" <= ch <= "\u09ff"  # Bengali
            or "\u0a00" <= ch <= "\u0a7f"  # Gurmukhi
            or "\u0a80" <= ch <= "\u0aff"  # Gujarati
            or "\u0b00" <= ch <= "\u0b7f"  # Oriya
            or "\u0b80" <= ch <= "\u0bff"  # Tamil
            or "\u0c00" <= ch <= "\u0c7f"  # Telugu
            or "\u0c80" <= ch <= "\u0cff"  # Kannada
            or "\u0d00" <= ch <= "\u0d7f"  # Malayalam
        ):
            return True
    return False


def detect(text):
    try:
        from langdetect import DetectorFactory, detect_langs
        DetectorFactory.seed = 0
        return detect_langs(text)
    except Exception:
        return []


def main(spoken=()):
    spoken = tuple(spoken) or SPOKEN
    allowed = {*spoken, *(kin for code in spoken for kin in KIN.get(code, ()))}
    text = sys.stdin.read().strip()
    if not text or len(text) < 12:
        return 0
    if has_kana(text):
        return 0 if "ja" in allowed else 1
    if wrong_script(text, spoken):
        return 1
    padded = f" {text.lower()} "
    if any(sign in padded for sign in SIGNS):
        return 0
    # Han without kana is usually Chinese: judge it directly, any length.
    if has_han(text):
        guesses = detect(text)
        bad = bool(guesses) and guesses[0].lang.split("-")[0] not in allowed and guesses[0].prob >= 0.9
        if bad:
            print(f"wrong language: {guesses[0].lang}", file=sys.stderr)
        return 1 if bad else 0
    if len(text) < 40:
        return 0
    guesses = detect(text)
    if not guesses:
        return 0
    top = guesses[0]
    if top.lang.split("-")[0] in allowed:
        return 0
    if any(g.lang.split("-")[0] in allowed and g.prob >= 0.4 for g in guesses):
        return 0
    if top.prob < 0.9:
        return 0
    print(f"wrong language: {top.lang} ({top.prob:.2f})", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
