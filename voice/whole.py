"""One reading of everything he has said so far, English with the Japanese in it in its own script.

A streaming reader writes each sound once and never looks back, and a reader that cuts a line at its pauses knows
only that phrase. Whisper hears the whole stretch at once, and told by its prompt that the talk is about Japanese it
writes a Japanese word inside an English sentence as Japanese, in one pass. The prompt ends with what was last said to
him: a word that stood in the question is the one he is most likely to take up. It never holds an answer he has
not heard.

The model is the one of diablo-stt on this box (voice/stt_server.py), apart from his dictation, so a reading never
waits in front of it. The live words go through here (voice/livewords_server.py) and so does the finished line in
coach mode (voice/stt.py). read() gives None when there is no reading to trust: the service is away or has no
room on the GPU, or the model ran on in circles or only said the prompt back.
"""

import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote

import httpx
import numpy as np

log = logging.getLogger("diablo.whole")

RATE = 16000
PORT = 8757
TOKEN = Path(os.environ.get("DIABLO_STT_TOKEN", Path.home() / ".config/diablo-stt/token"))
TIMEOUT_S = 6.0
AWAY_S = 20.0
FULL_S = 60.0
SAID_CHARS = 260
ECHO_WORDS = 4
TURNS = 4
JAPANESE = ("We're talking about Japanese. What does はな mean? It's a flower. The word 高い is expensive, and は and へ are particles. "
            "「はじめまして」 is nice to meet you.")
SCRIPT = re.compile("[぀-ヿ㐀-鿿々]")
_WORD = re.compile("[぀-ヿ㐀-鿿々ー]+|[^\\W぀-ヿ㐀-鿿]+(?:'\\w+)?")
_RUN = re.compile("[぀-ヿ㐀-鿿々ー]+")
_KATAKANA = re.compile("[゠-ヿ]+")
_ROUND = re.compile(r"(.{2,40}?)[\s,.、。!?…]*(?:\1[\s,.、。!?…]*){%d,}" % TURNS, re.S)
_PARTICLES = {"o": "を", "wo": "を", "お": "を", "ga": "が", "wa": "は", "わ": "は", "ni": "に", "de": "で", "no": "の", "mo": "も", "と": "と"}
_NAMED = re.compile(r"\b(particles?)(\s+)(%s)(?![\w])" % "|".join(name if name != "no" else r"no(?=\s*(?:[.,?!;:]|$|(?:is|means|goes|comes|between|marks)\b))" for name in _PARTICLES), re.I)
_NAMING = re.compile(r"(?<![\w])(%s)(\s+)(particles?)\b" % "|".join(name if name != "no" else r"(?<=the )no" for name in _PARTICLES), re.I)
_lock = threading.Lock()
_state = {"until": 0.0, "base": "", "client": None}


def prompt(said=""):
    """What the model is told before it listens to a line in coach mode. said is what was last said to him."""
    said = " ".join(str(said or "").split())
    if len(said) > SAID_CHARS:
        said = said[-SAID_CHARS:].partition(" ")[2]
    return f"{JAPANESE} {said}".strip()


def words(text):
    return [word.lower() for word in _WORD.findall(str(text or ""))]


def circles(text):
    """Whether a reading says one thing over and over, as Whisper does when it has lost the thread."""
    return bool(_ROUND.search(str(text or "")))


def twice(text):
    """Whether a reading says a stretch of words twice over. Of a line that is cut off in the middle that is most likely the
    model filling in the end, so it wants a second reading that has it too (voice/livewords_server.py)."""
    said = words(text)
    return any(said[at:at + size] == said[at + size + gap:at + 2 * size + gap]
               for size in range(2, len(said) // 2 + 1) for gap in (0, 1) for at in range(len(said) - 2 * size - gap + 1))


def echoes(text, told):
    """Whether a reading is only the prompt read back."""
    said, held = words(text), words(told)
    return len(said) >= ECHO_WORDS and any(held[at:at + len(said)] == said for at in range(len(held) - len(said) + 1))


def particles(text):
    """A particle he names is written as the particle: it sounds like a letter or another kana to the model."""
    text = _NAMED.sub(lambda m: f"{m[1]}{m[2]}{_PARTICLES[m[3].lower()]}", text)
    return _NAMING.sub(lambda m: f"{_PARTICLES[m[1].lower()]}{m[2]}{m[3]}", text)


def mostly_english(text):
    """Whether a reading holds a sentence of English, so it is more than an attempt at a Japanese word."""
    return sum(not SCRIPT.search(word) for word in words(text)) >= ECHO_WORDS


def misheard(text):
    """Whether a reading may be a short Japanese answer taken for English: a word or two, none of it in Japanese script."""
    return bool(words(text)) and not SCRIPT.search(text) and not mostly_english(text)


def prompted(text, said):
    """Whether the Japanese in a reading may come from the prompt and not from him: words that stand in it, or only a
    sound spelled in katakana. An unclear English word is easily written as the Japanese one the question holds."""
    left, told = str(text or ""), prompt(said)
    if not SCRIPT.search(left):
        return False
    left = _RUN.sub(lambda run: " " if len(run[0]) > 1 and run[0] in told else run[0], left)
    for word in sorted({found for found in _RUN.findall(told) if len(found) > 1}, key=len, reverse=True):
        left = left.replace(word, " ")
    return not SCRIPT.search(_KATAKANA.sub(" ", left))


def japanese_alone(text):
    """Whether a reading is Japanese and nothing else."""
    said = words(text)
    return sum(map(len, said)) > 1 and all(SCRIPT.search(word) for word in said)


def _base():
    """Where diablo-stt listens: DIABLO_STT_URL, or this box's own tailnet address."""
    if not _state["base"]:
        given = os.environ.get("DIABLO_STT_URL", "").rstrip("/")
        if not given:
            found = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=3).stdout.split()
            given = f"http://{found[0]}:{PORT}" if found else ""
        _state["base"] = given
    return _state["base"]


def _post(audio, told, timeout):
    base = _base()
    if not base:
        raise OSError("diablo-stt has no address")
    if _state["client"] is None:
        _state["client"] = httpx.Client()
    response = _state["client"].post(
        f"{base}/v1/read", content=(np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes(),
        headers={"Authorization": f"Bearer {TOKEN.read_text().strip()}", "X-Prompt": quote(told)}, timeout=httpx.Timeout(timeout, connect=1.0))
    response.raise_for_status()
    return response.json()


def away():
    with _lock:
        return time.monotonic() < _state["until"]


def read(audio, said=None, timeout=TIMEOUT_S, post=_post):
    """The words of the audio, or None. said, when it is not None, says the talk is about Japanese and what he
    heard last."""
    if away():
        return None
    told = "" if said is None else prompt(said)
    try:
        text = " ".join(str(post(audio, told, timeout).get("text") or "").split())
    except (httpx.HTTPError, OSError, ValueError, AttributeError, subprocess.SubprocessError) as error:
        full = isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 503
        with _lock:
            _state["until"] = time.monotonic() + (FULL_S if full else AWAY_S)
        log.info("no reading of the whole line for now (%s)", type(error).__name__)
        return None
    if circles(text) or told and echoes(text, told):
        return None
    return particles(text) if said is not None else text


def warm(post=_post):
    """Has the model loaded, on a thread, so it is there when he talks."""
    threading.Thread(target=read, args=(np.zeros(0, dtype=np.float32),), kwargs={"timeout": 20.0, "post": post},
                     name="whole-warm", daemon=True).start()
