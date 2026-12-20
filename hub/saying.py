"""Words the speech voice says wrong in Latin letters, rewritten just before they go to the TTS.

The owner asked on 2026-11-23 that his machines with Japanese names reach the TTS in katakana, so the
voice says them as Japanese words instead of an English guess. Only the text sent to speech
changes; chat, cards and logs keep the plain names. The words are box values, not repo values:
DIABLO_SAY_AS in ~/.config/diablo/local.env, as word=reading pairs split by commas.
On Cartesia a reading in Japanese script is sent in a ja request of its own (hub/pronunciation.py,
spoken); Fish gets it in place inside the whole reply (pronunciation.whole).
"""

import re
from functools import lru_cache

from . import localenv
from .lang import ja


_SHOUTS = "!！‼⁉⁈❗❕﹗"
_ASKS = "?？⁉⁈⁇﹖"
_RUN = re.compile(f"[{_ASKS}]*[{_SHOUTS}][{_SHOUTS}{_ASKS}︎️]*|¡")
_STOPS = ".．。…,，、;；:："
_CLOSERS = "\"'”’»)]}）］」』】〉》*_"
_JAPANESE = ja.PROFILE.script
_OPENED = re.compile(r"(?:[(\[{=&|,;?:`]|\b(?:if|elif|while|until|return|and|or|not|assert|let|then|case))\s*\Z")
_ALONE = re.compile(r"[\w$.()\[\]]+\s*(?:\Z|[&|=?;)])")
_MACRO = re.compile(r"\b(?:e?print(?:ln)?|format|vec|panic|assert|todo|unimplemented|unreachable|writeln|write|dbg|matches|"
                    r"[a-z]+_[a-z_]+)\Z")
_GOES_ON = re.compile(r"[\"'”’)\]]*[ \t]+[a-z]")


def _operator(before, run, after):
    """Whether the mark is code and not the end of something said: !=, !important, !ready, !!on, #!/bin/sh,
    println!(x)."""
    if run not in ("!", "!!"):
        return False
    if run == "!" and (after.startswith("=") or before.endswith("#") and after.startswith("/")
                       or re.match(r"important\b", after) and before[-1:].isspace()
                       or after[:1] in ("(", "[", "{") and _MACRO.search(before)):
        return True
    if not re.match(r"[A-Za-z_$(]", after):
        return False
    return bool(_OPENED.search(before) or not before.strip() and _ALONE.match(after))


def _calmed(found):
    before, run, after = found.string[:found.start()], found.group(0), found.string[found.end():]
    if run == "¡":
        return ""
    if _operator(before, run, after):
        return run
    word = before.rstrip(_CLOSERS + _STOPS)[-1:]
    japanese = bool(_JAPANESE.match(word)) or bool(set(run) & set("！？﹗﹖")) and bool(_JAPANESE.search(found.string))
    if set(run) & set(_ASKS):
        return "？" if japanese else "?"
    if not re.search(r"\w", before) or before[-1] in _STOPS or after[:1] and after[0] in _STOPS:
        return ""
    if re.match(r"['’][a-z]", after) or before[-1].isspace() and re.match(r"\w", after):
        return ""
    if japanese:
        return "。"
    glued = before[-1].isalnum() and after[:1].isascii() and after[:1].isalnum()
    return "," if glued or _GOES_ON.match(after) else "."


def calm(text):
    """The text with no exclamation mark a voice would shout: a full stop at the end of a sentence, a comma
    where it goes on, a question mark for ?! and one mark for a run of them. A voice reads the mark as an
    order to raise itself, so every line passes here right before the engine, while the screens keep it as
    written. A word never comes or goes, so word times still line up. A ! that is code stays."""
    return _RUN.sub(_calmed, str(text or ""))


@lru_cache(maxsize=4)
def _table(raw):
    pairs = {}
    for part in str(raw or "").split(","):
        word, _, reading = part.partition("=")
        word, reading = word.strip(), reading.strip()
        if word and reading:
            pairs[word.lower()] = reading
    if not pairs:
        return pairs, None
    pattern = re.compile(r"\b(" + "|".join(re.escape(w) for w in sorted(pairs, key=len, reverse=True)) + r")\b",
                         re.IGNORECASE)
    return pairs, pattern


def table():
    """localenv read local.env at import, so a change to the list takes a restart of the hub or ears."""
    return _table(localenv.get("DIABLO_SAY_AS"))


def for_speech(text):
    """The text as the TTS should get it."""
    if not text:
        return text
    text = calm(text)
    pairs, pattern = table()
    if pattern is None:
        return text
    return pattern.sub(lambda match: pairs[match.group(1).lower()], text)
