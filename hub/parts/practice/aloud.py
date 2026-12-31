"""His practice words and their example sentences as sound, for the play buttons beside them.

A word comes from the accent part, which says it with a Tokyo pitch that was checked, and a sentence in the voice he
practises with. Slower is the same recording stretched here, so no voice is asked twice. Only what practice shows can be
asked for, and each recording is made once and kept beside the database. A word whose pitch could not be checked, with the
accent part away, is said by the voice for now and made again after UNCHECKED_S.
"""

import hashlib
import logging
import os
import subprocess
import threading
import time
from pathlib import Path

from ... import db, parts, personas, tts
from . import coach, pitch, store, teaching

logger = logging.getLogger("diablo.hub.practice")

SLOW = 0.7
KEPT = 600
WORK_S = 30
UNCHECKED_S = 3600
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


def _path(text):
    return _folder() / f"{hashlib.sha256(text.encode()).hexdigest()[:24]}.wav"


def _slow(path):
    return path.with_stem(f"{path.stem}-slow")


def _keep(path, sound):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_bytes(sound)
    new.replace(path)
    for old in sorted(path.parent.glob("*.wav"), key=lambda one: one.stat().st_mtime)[:-KEPT]:
        old.unlink(missing_ok=True)


def _spoken(text, reading):
    """The sound of a text at its own speed, and whether it may be kept: its pitch was checked, or nobody can say more of it."""
    accent, contour = parts.other("accent", "accent"), pitch.of(text, reading or text)
    if accent and accent.on() and contour:
        sound = accent.sound(accent.correct(text, contour))
        if sound:
            return sound, True
    final = not contour or bool(accent) and accent.refused(text, contour)
    return tts.whole_wav(tts.speak(f"{text}。", language=coach.language(), origin="practice", persona=personas.DIABLO)), final


def _recorded(text, reading):
    """The file with the sound of a text at its own speed."""
    path = _path(text)
    unchecked = path.with_stem(f"{path.stem}-unchecked")
    if path.exists() or unchecked.exists() and time.time() - unchecked.stat().st_mtime < UNCHECKED_S:
        return path if path.exists() else unchecked
    try:
        sound, checked = _spoken(text, reading)
    except Exception:
        if not unchecked.exists():
            raise
        logger.exception("practice could not say a line anew, so its last recording stands")
        return unchecked
    made = path if checked else unchecked
    _slow(made).unlink(missing_ok=True)
    _keep(made, sound)
    return made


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
        path = _recorded(text, known.get(text, ""))
        if slow and not _slow(path).exists():
            _keep(_slow(path), _stretched(path.read_bytes()))
        return (_slow(path) if slow else path).read_bytes()
