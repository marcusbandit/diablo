"""The line he is saying, kept outside the ears' own memory until it is handled, so a crash does not take it.

The ears were killed at their memory limit in the middle of a long line (2026-12-15) and every word of it was
gone, since the sound and the words lived only in that process. Now each line is also written, as he says it, to
$XDG_RUNTIME_DIR/diablo-ears: the sound as 16 bit samples and, beside it, who it was for and the words so far.
That folder is memory, not disk, readable by his user alone and gone when he logs out. With no such folder
nothing is kept; a line is never written to the disk instead.

A file goes the moment its line is handled: the hub has the request, or the turn ended without one. What is there
when the ears start was cut off by the end of the last run, and ears.recover() shows it to him and asks. Nothing
ever runs on it by itself. It goes once he has answered, and KEEP_S after it was last touched whatever happens.
"""

import collections
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

import numpy as np

log = logging.getLogger("diablo.caught")

RATE = 16000
LEAD_S = 10.0
MAX_S = 600.0
KEEP_S = 600.0
TRIES = 2

_open = {}
_open_lock = threading.Lock()
_state = {"held": False}


def folder():
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "diablo-ears"


def _write(path, data):
    tmp = path.with_suffix(".tmp")
    try:
        with os.fdopen(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "wb") as out:
            out.write(data)
        tmp.replace(path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _pcm(block):
    return (np.clip(block, -1.0, 1.0) * 32767).astype("<i2").tobytes()


class Line:
    """One line being said. feed() takes every block from the mic loop and keeps the last LEAD_S of it until
    he is talking; from then on the line is on file. about is what recovery needs to know: kind (wake,
    follow-up, loop, loop-name, practice, dictation), persona, slack. also are the Left lines this one takes over,
    which go when it does."""

    def __init__(self, line_id="", **about):
        self.id = line_id or f"ears-{uuid.uuid4()}"
        self.about = {"id": self.id, "at": time.time(), "said": "", "words": "", "tries": 0, **about}
        self._lock = threading.Lock()
        self._lead, self._lead_n, self._bytes = collections.deque(), 0, 0
        self._fd, self._over, self._kept = None, False, False
        self.also = []

    @property
    def _sound(self):
        return folder() / f"{self.id}.pcm"

    @property
    def _note(self):
        return folder() / f"{self.id}.json"

    def feed(self, block, spoke=True):
        with self._lock:
            if self._over:
                return
            if self._fd is None:
                self._lead.append(block)
                self._lead_n += len(block)
                while len(self._lead) > 1 and self._lead_n - len(self._lead[0]) >= LEAD_S * RATE:
                    self._lead_n -= len(self._lead.popleft())
                if not spoke:
                    return
                block = np.concatenate(list(self._lead))
                self._lead.clear()
                self._lead_n = 0
                if not self._start():
                    return
            data = _pcm(block)
            if self._bytes + len(data) > MAX_S * RATE * 2:
                return
            try:
                self._bytes += os.write(self._fd, data)
            except OSError as error:
                self._fail(error)

    def words(self, text):
        """The words so far, for when the sound cannot be read again."""
        with self._lock:
            if self._fd is not None and not self._over and text:
                self.about["words"] = str(text)
                self._save()

    def settle(self, text):
        """The sound so far is text now (a dictation, piece by piece): the text is kept and the sound let go."""
        with self._lock:
            if self._over:
                return
            self._lead.clear()
            self._lead_n = 0
            self.about.update(said=str(text or ""), words="")
            if self._fd is None and not (text and self._start()):
                return
            try:
                os.ftruncate(self._fd, 0)
                self._bytes = 0
            except OSError as error:
                self._fail(error)
                return
            self._save()

    def done(self):
        """The line is handled: nothing of it stays."""
        if _state["held"]:
            return
        with self._lock:
            self._over = True
            self._lead.clear()
            self._close()
            with _open_lock:
                _open.pop(self.id, None)
            kept, self._kept = self._kept, False
            also, self.also = self.also, []
        for line in also:
            line.done()
        if kept:
            for path in (self._sound, self._note):
                path.unlink(missing_ok=True)

    def _start(self):
        with _open_lock:
            _open[self.id] = self
        try:
            if not folder().parent.is_dir():
                raise FileNotFoundError(f"no {folder().parent}")
            folder().mkdir(mode=0o700, exist_ok=True)
            sweep()
            self._kept = True
            self.about["at"] = time.time()
            _write(self._note, json.dumps(self.about).encode())
            self._fd = os.open(self._sound, os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600)
        except OSError as error:
            self._fail(error)
            return False
        return True

    def _save(self):
        try:
            _write(self._note, json.dumps(self.about).encode())
        except OSError as error:
            log.debug("the words of a line were not kept: %s", error)

    def _fail(self, error):
        """Nothing more of the line can be written. What is on file stays until done(), like any other line's."""
        log.warning("the rest of this line is not kept, a crash would lose it: %s", error)
        self._over = True
        self._close()

    def _close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def handled(line_id):
    """The hub has the line with this id, or said why not: it is not kept any more."""
    with _open_lock:
        line = _open.get(str(line_id))
    if line is not None:
        line.done()


def open_lines():
    """How many lines are on file and not handled yet."""
    with _open_lock:
        return len(_open)


def hold():
    """The ears are being stopped: a line still open stays on file for the next run, whatever the turn's own
    clean up says on the way out."""
    _state["held"] = True


class Left:
    """A line the last run never finished."""

    def __init__(self, note):
        self.note = note
        self.about = json.loads(note.read_text())
        if not isinstance(self.about, dict):
            raise ValueError("not a line")
        self.id = str(self.about.get("id") or note.stem)
        self.kind = str(self.about.get("kind") or "wake")
        self.persona = str(self.about.get("persona") or "diablo")
        self.said = str(self.about.get("said") or "")
        self.words = str(self.about.get("words") or "")
        self.read = bool(self.about.get("read"))
        self.slack = float(self.about.get("slack") or 0.0)

    def audio(self):
        try:
            data = self.note.with_suffix(".pcm").read_bytes()
        except OSError:
            return np.zeros(0, dtype=np.float32)
        return np.frombuffer(data[:len(data) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0

    def keep(self, words):
        """What was read of it, so that another crash before he answers does not cost it a second time."""
        self.said, self.words, self.read = "", words, True
        self.about.update(said="", words=words, read=True)
        self._save()
        self.note.with_suffix(".pcm").unlink(missing_ok=True)

    def _save(self):
        try:
            _write(self.note, json.dumps(self.about).encode())
        except OSError:
            return False
        return True

    def again(self):
        """Counts this try at reading it. False when it was tried often enough: a line that takes the ears
        down with it must not do so for ever."""
        self.about["tries"] = int(self.about.get("tries") or 0) + 1
        return self._save() and self.about["tries"] <= TRIES

    def done(self):
        for path in (self.note.with_suffix(".pcm"), self.note):
            path.unlink(missing_ok=True)


def left():
    """The lines the last run never finished, oldest first. Called before this run hears anything."""
    sweep()
    found = []
    for note in folder().glob("*.json"):
        try:
            found.append(Left(note))
        except (OSError, ValueError, TypeError):
            note.unlink(missing_ok=True)
            note.with_suffix(".pcm").unlink(missing_ok=True)
    return sorted(found, key=lambda each: float(each.about.get("at") or 0))


def sweep(now=None):
    """Removes what is older than KEEP_S."""
    now = time.time() if now is None else now
    for path in folder().glob("*"):
        try:
            if now - path.stat().st_mtime > KEEP_S:
                path.unlink(missing_ok=True)
        except OSError:
            continue
