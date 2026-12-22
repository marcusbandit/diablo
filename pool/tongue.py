"""The languages the pool may answer in: DIABLO_LANGUAGES, two-letter codes split by commas."""

from hub import localenv

DEFAULT = "en,ja,da"
NAMES = {
    "da": "Danish", "de": "German", "en": "English", "es": "Spanish", "fi": "Finnish", "fr": "French",
    "it": "Italian", "ja": "Japanese", "ko": "Korean", "nl": "Dutch", "no": "Norwegian", "pl": "Polish",
    "pt": "Portuguese", "ru": "Russian", "sv": "Swedish", "uk": "Ukrainian", "zh": "Chinese",
}


def codes():
    found = [code.strip().lower() for code in localenv.get("DIABLO_LANGUAGES", DEFAULT).split(",")]
    return [code for code in found if code] or DEFAULT.split(",")


def spoken(comma=False):
    """The languages in words, "English, Japanese or Danish", with a comma before the "or" when asked."""
    names = [NAMES.get(code, code) for code in codes()]
    if len(names) < 3:
        return " or ".join(names)
    return ", ".join(names[:-1]) + (", or " if comma else " or ") + names[-1]
