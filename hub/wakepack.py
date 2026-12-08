"""The wake word models the phone listens with: the same ones the desk's ears use.

The ears on the desk train one small model per name ("diablo", "milim") on openWakeWord's
features (voice/wake.py). After each training they hand the hub the two openWakeWord feature
models and every trained name with its threshold and patience (PUT /v1/wake/<file>, the hub
token only). The phone asks GET /v1/wake for what is here and downloads what changed with
GET /v1/wake/<file>, so it hears his names exactly the way the desk does. The models are trained
on his voice, so they stay on the hub and never go into the repo or a release.
"""

import hashlib
import json
import re
import threading
from pathlib import Path

DIR = Path.home() / ".local/state/diablo/wake"
FEATURES = ("melspectrogram.onnx", "embedding_model.onnx")
NAME = re.compile(r"^[a-z]{2,20}$")
MAX_BYTES = 8 * 1024 * 1024
PATIENCE = 2

_lock = threading.Lock()


class Refused(ValueError):
    pass


def _word_of(file):
    """The name a file belongs to: "diablo" for diablo.onnx and diablo.json, None for the rest."""
    stem, _, ext = file.rpartition(".")
    if ext in ("onnx", "json") and NAME.match(stem) and file not in FEATURES:
        return stem
    return None


def allowed(file):
    return file in FEATURES or _word_of(file) is not None


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _meta(word):
    """Threshold and patience of a trained name, from the json its training wrote."""
    try:
        data = json.loads((DIR / f"{word}.json").read_text())
    except (OSError, ValueError):
        return None
    try:
        threshold = float(data.get("threshold"))
        patience = int(data.get("patience") or PATIENCE)
    except (TypeError, ValueError):
        return None
    if not 0 < threshold < 1 or patience < 1:
        return None
    return {"threshold": threshold, "patience": patience}


def manifest():
    """What the phone needs to hear: the files with their hashes, and each name ready to use.

    A name counts once its model and its threshold are both here; ready is false until the
    feature models and at least one name are.
    """
    with _lock:
        files = {}
        if DIR.is_dir():
            for path in sorted(DIR.iterdir()):
                if path.is_file() and path.suffix == ".onnx" and allowed(path.name):
                    files[path.name] = {"sha256": _sha(path), "size": path.stat().st_size}
        words = {}
        for name in files:
            word = _word_of(name)
            if word is None:
                continue
            meta = _meta(word)
            if meta is not None:
                words[word] = {"file": name, **meta}
        ready = all(f in files for f in FEATURES) and bool(words)
        return {"ready": ready, "files": files, "words": words}


def path(file):
    """The file on disk to hand out, or None."""
    if not allowed(file):
        return None
    target = DIR / file
    return target if target.is_file() else None


def put(file, data):
    """Keeps one file the ears sent. Raises Refused for a name or content that does not belong here."""
    if not allowed(file):
        raise Refused("not a wake file")
    if not data or len(data) > MAX_BYTES:
        raise Refused("empty or too large")
    if file.endswith(".json"):
        try:
            json.loads(data)
        except ValueError:
            raise Refused("not json")
    with _lock:
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = DIR / f".{file}.part"
        tmp.write_bytes(data)
        tmp.replace(DIR / file)
