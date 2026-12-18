"""How he said his Japanese: his clips on their way to diablo-accent, and what came of them (docs/pronunciation.md).

A lesson never waits for any of this. The clip of an answer comes from the phone with its speech to text, or from the
ears right after his line; practice says what that line was. Once both are here they go on a short queue of one thread,
which asks the service (accent/service.py) on the box that is always on, as this one has no room for it. When the
service is away, slow or busy the clip is dropped and practice goes on as if it had never been: nothing is tried twice.

A clip is never written down. It is in memory until it has been looked at or is CLIP_S old, whichever comes first. A clip that was
looked at stays in memory as his take, the newest TAKES of them, so a screen can play his try beside the line said right
(GET /v1/coach/take/{key}); practice drops them all when its session ends (drop_takes()). What stays is what was measured,
in japanese_said: the word, whether it was said right, what was off, and the drawing. A clip that gave no verdict leaves
nothing. This history is apart from the cards and the colours: knowing a word and saying it well are two things."""

import io
import json
import logging
import secrets
import threading
import wave
import time
from collections import OrderedDict, deque
from urllib.parse import quote, urlparse

import httpx

from . import db, localenv, pitch, settings
from .lang import ja

logger = logging.getLogger("diablo.hub.accent")

PORT = 8761
MOST_BYTES = 2_000_000
CLIP_S = 45.0
CLIPS = 4
WAITING = 4
ASK_S = 12.0
AWAY_S = 60.0
MODELS = 6
TAKES = 3
RIGHT, OFF = "right", "off"
AGAIN_S = (300.0, 20 * 3600.0)
KEPT_DAYS = 120

_lock = threading.Lock()
_clips, _lines, _models, _takes = OrderedDict(), OrderedDict(), OrderedDict(), OrderedDict()
_model_times = {}
_queue = deque()
_work = {"thread": None, "away": 0.0}
listener = {"tell": None}


def on(get=settings.get):
    return str(get("japanese.accent") or "on").strip().lower() not in ("off", "0", "false", "no") and bool(base())


def base():
    """DIABLO_ACCENT_URL, else the service's port on the standby hub's box, where it runs."""
    url = localenv.get("DIABLO_ACCENT_URL")
    if not url:
        standby = urlparse(localenv.get("DIABLO_STANDBY_URL"))
        url = f"{standby.scheme}://{standby.hostname}:{PORT}" if standby.hostname else ""
    return url.rstrip("/")


def _fresh(kept, now):
    """Drops what nothing came for in time."""
    while kept and (len(kept) > CLIPS or now - next(iter(kept.values()))["at"] > CLIP_S):
        kept.popitem(last=False)


def sweep():
    """Forgets the clips that are too old, also when no other clip follows."""
    with _lock:
        now = time.monotonic()
        for kept in (_clips, _lines):
            _fresh(kept, now)
        while _queue and now - _queue[0]["at"] > CLIP_S:
            _queue.popleft()


def _named(text):
    """A line by its letters alone, since a client may trim it between its recording and its answer."""
    return "".join(letter for letter in str(text or "").lower() if letter.isalnum())


def clip(text, audio):
    """Takes the recording of a line, known by its words. It waits here for practice to say what the line was."""
    text = _named(text)
    if text and audio and len(audio) <= MOST_BYTES and on():
        _meet(_clips, _lines, text, {"audio": audio})


def said(text, job):
    """Takes what practice made of a line of his: {line, reading, word, item, session, own, again}."""
    text = _named(text)
    if text and job and on():
        _meet(_lines, _clips, text, {"job": job})


def _meet(mine, other, text, what):
    now = time.monotonic()
    with _lock:
        _fresh(_clips, now)
        _fresh(_lines, now)
        match = other.pop(text, None)
        if match is None:
            mine[text] = {**what, "at": now}
            _fresh(mine, now)
            return
        found = {**match, **what}
        _queue.append({**found["job"], "audio": found["audio"], "at": now if "audio" in what else match["at"]})
        while len(_queue) > WAITING:
            _queue.popleft()
        if _work["thread"] is None:
            _work["thread"] = threading.Thread(target=_run, name="accent", daemon=True)
            _work["thread"].start()


def _run():
    while True:
        with _lock:
            if not _queue:
                _work["thread"] = None
                return
            job = _queue.popleft()
        try:
            _look(job)
        except Exception as error:
            logger.warning("a clip was not looked at: %s", type(error).__name__)


def _look(job):
    now = time.monotonic()
    audio = job.pop("audio")
    if now - job["at"] > CLIP_S or now < _work["away"]:
        return
    contour = pitch.once(job["line"], job["reading"])
    if not contour:
        return
    try:
        found = judge(audio, job["line"], contour)
    except (httpx.HTTPError, ValueError) as error:
        _work["away"] = time.monotonic() + AWAY_S
        logger.warning("diablo-accent did not answer: %s", type(error).__name__)
        return
    if found and listener["tell"]:
        job["take"] = _take(audio, found.get("times"), job.get("session"))
        del audio
        listener["tell"](job, contour, found)


def judge(audio, line, contour):
    """What the service found in a clip, or None when it is too busy or could not read it."""
    asked = quote(json.dumps({"line": line, "contour": contour}, ensure_ascii=False))
    response = httpx.post(f"{base()}/judge", content=audio, headers={"X-Line": asked, "Content-Type": "application/octet-stream"}, timeout=ASK_S)
    if response.status_code in (400, 413, 503):
        return None
    response.raise_for_status()
    found = response.json()
    return found if isinstance(found, dict) and found.get("verdict") else None


def _take(audio, times, session):
    """Keeps a clip that was looked at as his take, in memory only, and returns its key."""
    key = secrets.token_hex(6)
    with _lock:
        _takes[key] = {"audio": audio, "times": _timed(times), "session": session}
        while len(_takes) > TAKES:
            _takes.popitem(last=False)
    return key


def take(key):
    """The wav of one of his takes, or None once it is gone."""
    with _lock:
        found = _takes.get(str(key or ""))
        return found["audio"] if found else None


def forget_take(key):
    """Forgets one take, one from a session that is over."""
    with _lock:
        _takes.pop(str(key or ""), None)


def drop_takes():
    """Forgets every take: the session they were from is over."""
    with _lock:
        _takes.clear()


def _timed(times):
    """[[start, end], ...] in seconds as the service gave them, or None when they are missing or do not make sense."""
    try:
        out = [[float(start), float(end)] for start, end in times]
    except (TypeError, ValueError):
        return None
    return out if out and all(0 <= start < end for start, end in out) else None


def mora(sound, times, index):
    """The wav of one mora of a recording, from its times, or None when the times are not known or the mora is not there."""
    if sound is None or not times or not 0 <= index < len(times):
        return None
    try:
        with wave.open(io.BytesIO(sound)) as file:
            rate, width, channels = file.getframerate(), file.getsampwidth(), file.getnchannels()
            frames = file.getnframes()
            start, end = (min(frames, max(0, round(at * rate))) for at in times[index])
            if end <= start:
                return None
            file.setpos(start)
            samples = file.readframes(end - start)
    except (wave.Error, EOFError):
        return None
    out = io.BytesIO()
    with wave.open(out, "wb") as cut:
        cut.setnchannels(channels)
        cut.setsampwidth(width)
        cut.setframerate(rate)
        cut.writeframes(samples)
    return out.getvalue()


def take_mora(key, index):
    """One mora of a take, or None."""
    with _lock:
        found = _takes.get(str(key or ""))
    return mora(found["audio"], found["times"], index) if found else None


def model_mora(key, index):
    """One mora of the line said right, or None."""
    with _lock:
        return mora(_models.get(str(key or "")), _model_times.get(str(key or "")), index)


def correct(line, contour):
    """The id of the line said right, for GET /v1/coach/model/{id}, or "" when there is no version that is sure to be."""
    key = f"{abs(hash((line, json.dumps(contour)))):x}"
    with _lock:
        if key in _models:
            _models.move_to_end(key)
            return key
    try:
        response = httpx.post(f"{base()}/say", json={"line": line, "contour": contour}, timeout=ASK_S)
        if response.status_code != 200 or response.content[:4] != b"RIFF":
            return ""
    except httpx.HTTPError:
        return ""
    try:
        times = _timed(json.loads(response.headers.get("x-times") or "null"))
    except ValueError:
        times = None
    with _lock:
        _models[key] = response.content
        _model_times[key] = times
        while len(_models) > MODELS:
            _model_times.pop(_models.popitem(last=False)[0], None)
    return key


def sound(key):
    """The wav of correct(), or None."""
    with _lock:
        return _models.get(str(key or ""))


def note(job, right, problem, detail, now=None):
    """Keeps how he said a word. Returns its id."""
    problem = problem or {}
    return db.japanese_said_add({
        "word": job["word"], "line": job["line"], "reading": job["reading"], "at": time.time() if now is None else now, "session": job.get("session"),
        "right": int(right), "problem": problem.get("kind", ""), "mora": problem.get("mora"), "sure": problem.get("sure"),
        "again": job.get("again"), "detail": detail}, ja.PROFILE.code)


def standing(rows=None):
    """How he says each word, {word: {right, off, last, problem, at, streak}}: last is right or off, problem what was
    off the last time it was, streak how often in a row it has been what it is now."""
    out = {}
    for row in db.japanese_said(lang=ja.PROFILE.code) if rows is None else rows:
        one = out.setdefault(row["word"], {"right": 0, "off": 0, "last": "", "problem": "", "at": 0.0, "streak": 0})
        verdict = RIGHT if row["right"] else OFF
        one[verdict] += 1
        one["streak"] = one["streak"] + 1 if one["last"] == verdict else 1
        one["last"], one["at"] = verdict, row["at"]
        if row["problem"]:
            one["problem"] = row["problem"]
    return out


def returning(now, held=None):
    """The words to say again because they went wrong, the ones that wait longest first: minutes after the first
    time, and a day later when it was off more than once in a row. One that he has said right since is left alone."""
    found = [(one["at"], word) for word, one in (standing() if held is None else held).items()
             if one["last"] == OFF and now - one["at"] >= AGAIN_S[one["streak"] > 1] and now - one["at"] < KEPT_DAYS * 86400]
    return [word for _, word in sorted(found)]


def history(word):
    """How he has said a word over time, newest last, for a screen: {word, standing, said: [{at, right, problem, again, ...the drawing}]}."""
    rows = db.japanese_said(word, detail=True, limit=40, lang=ja.PROFILE.code)
    return {"word": word, "standing": standing(rows).get(word), "said": [
        {"id": row["id"], "at": row["at"], "line": row["line"], "right": bool(row["right"]), "problem": row["problem"], "again": row["again"],
         **row["detail"]} for row in rows]}
