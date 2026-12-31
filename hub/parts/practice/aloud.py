"""His practice words and their example sentences as sound, for the play buttons beside them.

A word comes from the accent part, which says it with a Tokyo pitch that was checked, and a sentence in the voice he
practises with. Slower is the same recording stretched here, so no voice is asked twice. Only what practice shows can be
asked for, and each recording is made once and kept beside the database.
"""

import hashlib
import logging
import os
import subprocess
import threading
from pathlib import Path

from ... import db, parts, personas, tts
from . import coach, pitch, store, teaching

logger = logging.getLogger("diablo.hub.practice")

SLOW = 0.7
KEPT = 600
WORK_S = 30
DIRECTORY = "practice-audio"
_making = threading.Lock()


def link(text, slow=False):
    """Where a screen gets the sound of a text."""
    from urllib.parse import quote

    return f"/v1/coach/say?text={quote(text, safe='')}{'&slow=1' if slow else ''}"


def _known():
    """{word or line: its reading} of everything practice may ask."""
    out = {word["word"]: word["reading"] for item in coach.bank() for word in item["words"]}
    out.update({item["line"]: item["reading"] for item in coach.bank()})
    out.update({row["word"]: row["reading"] for row in store.japanese_words(coach.language())})
    return out


def _folder():
    return Path(os.path.dirname(db.path()) or ".") / DIRECTORY


def _path(text, slow=False):
    name = hashlib.sha256(text.encode()).hexdigest()[:24]
    return _folder() / f"{name}{'-slow' if slow else ''}.wav"


def _keep(path, sound):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_bytes(sound)
    new.replace(path)
    for old in sorted(path.parent.glob("*.wav"), key=lambda one: one.stat().st_mtime)[:-KEPT]:
        old.unlink(missing_ok=True)


def _spoken(text, reading):
    """The sound of a text at its own speed, and whether its pitch was checked."""
    accent, contour = parts.other("accent", "accent"), pitch.of(text, reading or text)
    if accent and accent.on() and contour:
        sound = accent.sound(accent.correct(text, contour))
        if sound:
            return sound
    return tts.whole_wav(tts.speak(f"{text}。", language=coach.language(), origin="practice", persona=personas.DIABLO))


def _stretched(sound):
    done = subprocess.run([tts._ffmpeg(), "-v", "error", "-i", "pipe:0", "-filter:a", f"atempo={SLOW}", "-f", "wav", "pipe:1"],
                          input=sound, capture_output=True, timeout=WORK_S, check=True)
    return tts.whole_wav(done.stdout)


def wav(text, slow=False):
    """The recording of a word or an example, or None for a text practice does not have."""
    text = str(text or "").strip()
    known = _known()
    if text not in known and not teaching.is_example(text):
        return None
    with _making:
        path = _path(text)
        if not path.exists():
            _keep(path, _spoken(text, known.get(text, "")))
        if slow and not _path(text, True).exists():
            _keep(_path(text, True), _stretched(path.read_bytes()))
        return _path(text, slow).read_bytes()
