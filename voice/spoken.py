"""Everything he has said at this desk, kept to be heard again (docs/ears.md, Reading a message aloud).

One Opus file per line under $XDG_DATA_HOME/diablo/spoken, named by the persona and the line's words,
with a json beside it holding the text, when it was said and the time of every word. A line another
voice stood in for is kept as `-local` and never read back, so an outage is not replayed. Nothing here
leaves the box. Past CAP_BYTES the lines heard longest ago go first. DIABLO_SPOKEN moves it (a path)
or turns it off (`off`). A line is named by the words the voice was sent, its exclamation marks calmed
(hub/saying.py), so audio made while a ! still reached the voice is never read back.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from hub import personas, saying, sentences, visuals

from . import mouth

log = logging.getLogger("diablo.spoken")

RATE = 48000
BITRATE = "64k"
CAP_BYTES = 8 * 1024 ** 3
MIN_BYTES = 200
TIMEOUT_S = 20
READ_CHARS = 12000
JOIN_CHARS = 800
JOIN_MOST = 8
_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_MARKS = re.compile(r"\*\*|__|`|(?<!\w)[*_](?=\w)|(?<=\w)[*_](?!\w)")
_lock = threading.Lock()


def root():
    where = os.environ.get("DIABLO_SPOKEN", "").strip()
    if where.lower() in ("off", "0", "no", "false"):
        return None
    if where:
        return Path(where).expanduser()
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "diablo" / "spoken"


def name(text, persona):
    if not sentences.key(text):
        return None
    words = " ".join(_MARKS.sub("", saying.calm(text).translate(_QUOTES).lower()).split())
    who = personas.valid(persona) or personas.DIABLO
    return f"{who}-{hashlib.sha256(words.encode()).hexdigest()[:32]}"


def has(text, persona):
    folder, key = root(), name(text, persona)
    return bool(folder and key) and (folder / f"{key}.opus").exists()


def _ffmpeg(args, data):
    tool = shutil.which("ffmpeg")
    if tool is None:
        return None
    try:
        done = subprocess.run([tool, "-nostdin", "-v", "error", *args], input=data, capture_output=True, timeout=TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as error:
        log.warning("ffmpeg failed: %s", type(error).__name__)
        return None
    return done.stdout if done.returncode == 0 and done.stdout else None


def keep(text, persona, wav):
    """Writes one line. True when it is on disk."""
    folder, key = root(), name(text, persona)
    if not folder or not key or not wav:
        return False
    if getattr(wav, "local", False) or getattr(wav, "standin", False):
        key += "-local"
    sound = _ffmpeg(["-i", "pipe:0", "-c:a", "libopus", "-b:a", BITRATE, "-f", "ogg", "pipe:1"], bytes(wav))
    if sound is None or len(sound) < MIN_BYTES:
        return False
    about = {"text": text, "persona": personas.valid(persona) or personas.DIABLO, "at": round(time.time(), 1),
             "seconds": round(mouth.seconds(wav), 2), "model": getattr(wav, "model", None),
             "words": [list(word) for word in getattr(wav, "words", None) or []]}
    with _lock:
        try:
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            for suffix, data in ((".json", json.dumps(about, ensure_ascii=False).encode()), (".opus", sound)):
                temp = folder / f".{key}{suffix}.tmp"
                temp.write_bytes(data)
                os.replace(temp, folder / f"{key}{suffix}")
            _prune(folder)
        except OSError as error:
            log.warning("a spoken line was not kept: %s", error)
            return False
    return True


def keep_soon(text, persona, wav):
    if root() is not None and wav:
        threading.Thread(target=keep, args=(text, persona, wav), daemon=True, name="keep-spoken").start()


def load(text, persona):
    """(pcm, rate, words) of a kept line, or None."""
    folder, key = root(), name(text, persona)
    if not folder or not key:
        return None
    path = folder / f"{key}.opus"
    try:
        sound = path.read_bytes()
        about = json.loads((folder / f"{key}.json").read_text(encoding="utf-8"))
        words = [(str(w), float(a), float(b)) for w, a, b in about.get("words") or []]
        os.utime(path)
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    pcm = _ffmpeg(["-i", "pipe:0", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"], sound)
    return (pcm, RATE, words or None) if pcm else None


def _prune(folder):
    files = []
    for path in folder.glob("*.opus"):
        try:
            stat = path.stat()
        except OSError:
            continue
        files.append((stat.st_mtime, stat.st_size, path))
    used = sum(size for _, size, _ in files)
    if used <= CAP_BYTES:
        return
    for _, size, path in sorted(files):
        path.unlink(missing_ok=True)
        path.with_suffix(".json").unlink(missing_ok=True)
        used -= size
        if used <= CAP_BYTES * 0.9:
            return


def bare(text):
    """A message's Markdown without its marks and pictures, the line breaks kept so lists and code still show as such."""
    return _MARKS.sub("", _URL.sub("", _LINK.sub(r"\1", visuals.unspoken(text))))


def lines(text, persona):
    """The lines to say for a message: its sentences, with neighbours joined again wherever he said
    them as one line, so the kept audio is found."""
    parts = sentences.split(bare(text)[:READ_CHARS])
    out, at = [], 0
    while at < len(parts):
        runs = [" ".join(parts[at:to]) for to in range(at + 1, min(at + JOIN_MOST, len(parts)) + 1)]
        count = next((n for n in range(len(runs), 1, -1) if len(runs[n - 1]) <= JOIN_CHARS and has(runs[n - 1], persona)), 1)
        out.append(runs[count - 1])
        at += count
    return out
