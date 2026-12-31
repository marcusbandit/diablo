"""How he said his Japanese: his clips on their way to diablo-accent, and what came of them (docs/pronunciation.md).

A lesson never waits for any of this. The clip of an answer comes from the phone with its speech to text, or from the
ears right after his line; practice says what that line was. Once both are here they go on a short queue of one thread,
which asks the service (accent/service.py) on the box that is always on, as this one has no room for it. When the
service is away, slow or busy the clip is dropped and practice goes on as if it had never been: nothing is tried twice.

A clip is never written down. It is in memory until it has been looked at or is CLIP_S old, whichever comes first. A clip that
practice puts beside a tone stays in memory as his take for as long as a tone shows it (keep_take(), keep_only()), so a screen
can play his try beside the line said right (GET /v1/coach/take/{key}); practice drops them all when its session ends
(drop_takes()), and a clip of that session still on its way is not kept. What stays is what was measured,
in japanese_said: the word, whether it was said right, what was off, and the drawing. A clip that gave no verdict leaves
nothing. This history is apart from the cards and the colours: knowing a word and saying it well are two things."""

import json
import logging
import secrets
import threading
import time
from collections import OrderedDict, deque
from urllib.parse import quote, urlparse

import httpx

from ... import localenv, parts, settings
from ..practice import pitch
from ..practice import store
from ...lang import ja

logger = logging.getLogger("diablo.hub.accent")

PORT = 8761
MOST_BYTES = 2_000_000
CLIP_S = 45.0
CLIPS = 4
WAITING = 4
ASK_S = 12.0
UNSURE = 422
AWAY_S = 60.0
MODELS = 6
TAKES = 4
RIGHT, OFF = "right", "off"
AGAIN_S = (300.0, 20 * 3600.0)
KEPT_DAYS = 120

_lock = threading.Lock()
_clips, _lines, _models, _takes = OrderedDict(), OrderedDict(), OrderedDict(), OrderedDict()
_model_times = {}
_refused = set()
_ended = deque(maxlen=8)
_queue = deque()
_work = {"thread": None, "away": 0.0}


def on(get=settings.get):
    from ... import components

    return str(get("japanese.accent") or "on").strip().lower() not in ("off", "0", "false", "no") and bool(base()) and components.on("accent")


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
    if found:
        job["clip"] = {"audio": audio, "times": found.get("times")}
        del audio
        for hook in parts.hooks("clip judged"):
            hook(job, contour, found)


def judge(audio, line, contour):
    """What the service found in a clip, or None when it is too busy or could not read it."""
    asked = quote(json.dumps({"line": line, "contour": contour}, ensure_ascii=False))
    response = httpx.post(f"{base()}/judge", content=audio, headers={"X-Line": asked, "Content-Type": "application/octet-stream"}, timeout=ASK_S)
    if response.status_code in (400, 413, 503):
        return None
    response.raise_for_status()
    found = response.json()
    return found if isinstance(found, dict) and found.get("verdict") else None


def keep_take(clip, session):
    """Keeps a clip that was looked at as his take, in memory only, once practice puts it beside a tone, and returns its
    key. A clip from a session that is over is not kept: "" then."""
    if not clip or not clip.get("audio") or not session:
        return ""
    key = secrets.token_hex(6)
    with _lock:
        if session in _ended:
            return ""
        _takes[key] = {"audio": clip["audio"], "times": _timed(clip.get("times")), "session": session}
    return key


def keep_only(keys):
    """Forgets every take no tone shows any more, then the oldest past TAKES."""
    keys = {str(key) for key in keys if key}
    with _lock:
        for key in [key for key in _takes if key not in keys]:
            del _takes[key]
        while len(_takes) > TAKES:
            _takes.popitem(last=False)


def take(key):
    """The wav of one of his takes, or None once it is gone."""
    with _lock:
        found = _takes.get(str(key or ""))
        return found["audio"] if found else None


def drop_takes(session=None):
    """Forgets every take: the session they were from is over, and a clip of it still being looked at is not kept."""
    with _lock:
        _takes.clear()
        if session:
            _ended.append(session)


def _timed(times):
    """[[start, end], ...] in seconds as the service gave them, None in place of a span that does not make sense, or None
    when they are missing altogether."""
    try:
        spans = list(times)
    except TypeError:
        return None
    out = []
    for span in spans:
        try:
            start, end = (float(at) for at in span)
        except (TypeError, ValueError):
            out.append(None)
            continue
        out.append([start, end] if 0 <= start < end else None)
    return out if any(out) else None


def _riff(sound):
    """(fmt chunk, data) of a wav, any sample format, or None when it is not one."""
    if len(sound) < 12 or sound[:4] != b"RIFF" or sound[8:12] != b"WAVE":
        return None
    at, fmt, data = 12, None, None
    while at + 8 <= len(sound):
        name, size = sound[at:at + 4], int.from_bytes(sound[at + 4:at + 8], "little")
        body = sound[at + 8:at + 8 + size]
        if name == b"fmt ":
            fmt = body
        elif name == b"data":
            data = body
        at += 8 + size + (size & 1)
    return (fmt, data) if fmt and len(fmt) >= 16 and data is not None else None


def mora(sound, times, index):
    """The wav of one mora of a recording, from its times, or None when the times are not known or the mora is not there.
    Cut over the raw data, so a float wav is cut the same as an integer one."""
    if sound is None or not times or not 0 <= index < len(times) or not times[index]:
        return None
    found = _riff(sound)
    if not found:
        return None
    fmt, data = found
    rate, block = int.from_bytes(fmt[4:8], "little"), int.from_bytes(fmt[12:14], "little")
    if not rate or not block:
        return None
    frames = len(data) // block
    start, end = (min(frames, max(0, round(at * rate))) for at in times[index])
    if end <= start:
        return None
    samples = data[start * block:end * block]
    body = b"WAVE" + b"fmt " + len(fmt).to_bytes(4, "little") + fmt + (b"\0" if len(fmt) & 1 else b"") + b"data" + len(samples).to_bytes(4, "little") + samples
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def take_mora(key, index):
    """One mora of a take, or None."""
    with _lock:
        found = _takes.get(str(key or ""))
    return mora(found["audio"], found["times"], index) if found else None


def model_mora(key, index):
    """One mora of the line said right, or None."""
    with _lock:
        return mora(_models.get(str(key or "")), _model_times.get(str(key or "")), index)


def _model_key(line, contour):
    return f"{abs(hash((line, json.dumps(contour)))):x}"


def refused(line, contour):
    """Whether correct() was told that no version of the line is sure to be right, and not that the service was away or busy."""
    return _model_key(line, contour) in _refused


def correct(line, contour):
    """The id of the line said right, for GET /v1/coach/model/{id}, or "" when there is no version that is sure to be."""
    key = _model_key(line, contour)
    with _lock:
        if key in _models:
            _models.move_to_end(key)
            return key
    try:
        response = httpx.post(f"{base()}/say", json={"line": line, "contour": contour}, timeout=ASK_S)
        if response.status_code == UNSURE:
            _refused.add(key)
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
    return store.japanese_said_add({
        "word": job["word"], "line": job["line"], "reading": job["reading"], "at": time.time() if now is None else now, "session": job.get("session"),
        "right": int(right), "problem": problem.get("kind", ""), "mora": problem.get("mora"), "sure": problem.get("sure"),
        "again": job.get("again"), "detail": detail}, ja.PROFILE.code)


def standing(rows=None):
    """How he says each word, {word: {right, off, last, problem, at, streak}}: last is right or off, problem what was
    off the last time it was, streak how often in a row it has been what it is now."""
    out = {}
    for row in store.japanese_said(lang=ja.PROFILE.code) if rows is None else rows:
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
    rows = store.japanese_said(word, detail=True, limit=40, lang=ja.PROFILE.code)
    return {"word": word, "standing": standing(rows).get(word), "said": [
        {"id": row["id"], "at": row["at"], "line": row["line"], "right": bool(row["right"]), "problem": row["problem"], "again": row["again"],
         **row["detail"]} for row in rows]}
