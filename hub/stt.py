"""Speech to text for audio that reaches the hub, Telegram voice notes today.

transcription.backends is an ordered list of names, local first. Each name reads
transcription.<name>.base_url, .model, .api_key, .health and .timeout from settings; the
name cloud falls back to the older transcription_base_url, _model and _api_key keys. A
backend with health on is asked GET <base_url>/health first, with a short timeout and the
answer cached for a few seconds, so a sleeping desktop costs under a second. A backend
that fails a request is marked down for the same few seconds and the next one in the list
takes the request.

A backend's .kind says how it is asked: openai (the default, POST /audio/transcriptions) or
elevenlabs (POST /speech-to-text with the listed names of hub/hearing.py as keyterms). A caller
such as the phone can have its own order in transcription.<caller>.backends. While a practice question is
open every Whisper there is comes before ElevenLabs, whatever the order says: on 2026-12-15 ElevenLabs wrote
made-up mistakes down as the right form (食べるました as 食べました) where Whisper kept them, and the
coach has to see his mistakes.
"""

import io
import logging
import re
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor

import httpx

from . import answers, hearing, japanesefirst, parts, settings, usage

log = logging.getLogger("diablo.stt")

HEALTH_TTL = 5.0
HEALTH_TIMEOUT = 0.8
CONNECT_TIMEOUT = 2.0
WARN_EVERY = 600.0
BACKOFF_MAX = 300.0
KEYTERMS_MAX = 100
ERRORS = (httpx.HTTPError, httpx.InvalidURL, ValueError)
LEGACY = {"base_url": "transcription_base_url", "api_key": "transcription_api_key",
          "model": "transcription_model"}
CONTENT_TYPES = {"ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg", "wav": "audio/wav",
                 "mp3": "audio/mpeg", "m4a": "audio/mp4", "webm": "audio/webm", "flac": "audio/flac"}

_health = {}
_last = {"backend": "", "at": 0.0}
_refreshing = False
_warned = {}
_fails = {}
_lock = threading.Lock()
_pool = ThreadPoolExecutor(4, thread_name_prefix="stt")
BESIDE_TIMEOUT = 1.0
WARM_EVERY = 60.0
_warm = {"at": -WARM_EVERY}


def _silence(seconds=0.3):
    out = io.BytesIO()
    with wave.open(out, "wb") as clip:
        clip.setnchannels(1)
        clip.setsampwidth(2)
        clip.setframerate(16000)
        clip.writeframes(bytes(int(seconds * 16000) * 2))
    return out.getvalue()


SILENCE = _silence()


class TranscriptionError(RuntimeError):
    pass


def _values():
    return {key: value for key, value in settings.get_all().items() if key.startswith("transcription")}


def _get(values, key):
    return values.get(key) or settings.DEFAULTS.get(key, "")


def order(values=None, caller=""):
    values = values if values is not None else _values()
    raw = _get(values, f"transcription.{caller}.backends") if caller else ""
    raw = raw or _get(values, "transcription.backends")
    return [name.strip() for name in str(raw).split(",") if name.strip()]


def backend(name, values=None):
    values = values if values is not None else _values()

    def pick(field):
        value = _get(values, f"transcription.{name}.{field}")
        if not value and name == "cloud" and field in LEGACY:
            value = _get(values, LEGACY[field])
        return str(value or "").strip()

    try:
        timeout = float(pick("timeout") or 120)
    except ValueError:
        timeout = 120.0
    return {
        "name": name,
        "base_url": pick("base_url").rstrip("/"),
        "api_key": pick("api_key"),
        "model": pick("model"),
        "checked": pick("health").lower() in ("on", "true", "1", "yes"),
        "timeout": timeout,
        "kind": pick("kind").lower() or "openai",
    }


def configured(values=None, caller=""):
    values = values if values is not None else _values()
    found = (backend(name, values) for name in order(values, caller))
    return [b for b in found if b["base_url"] and b["model"] and b["api_key"]]


def available():
    return bool(configured())


def _cache_key(b):
    return (b["name"], b["base_url"])


def _mark(b, ok, now=None, ttl=HEALTH_TTL):
    with _lock:
        _health[_cache_key(b)] = (ok, now if now is not None else time.monotonic(), ttl)


def _cached(b):
    with _lock:
        return _health.get(_cache_key(b))


def _fresh(cached, now=None):
    return bool(cached) and (now if now is not None else time.monotonic()) - cached[1] < cached[2]


def _json(response):
    body = response.json()
    if not isinstance(body, dict):
        raise ValueError("answer is not a JSON object")
    return body


def healthy(b):
    if not b["checked"]:
        return True
    now = time.monotonic()
    cached = _cached(b)
    if _fresh(cached, now):
        return cached[0]
    try:
        response = httpx.get(f"{b['base_url']}/health", headers=_auth(b), timeout=HEALTH_TIMEOUT)
        if response.status_code in (401, 403):
            _refused(b, response.status_code)
        ok = response.status_code == 200 and bool(_json(response).get("ok", False))
    except ERRORS:
        ok = False
    _mark(b, ok, now)
    return ok


def _refused(b, code):
    now = time.monotonic()
    with _lock:
        last = _warned.get(b["name"], -WARN_EVERY)
        if now - last < WARN_EVERY:
            return
        _warned[b["name"]] = now
    log.warning("stt backend %s refused the key (%s); set transcription.%s.api_key to its token",
                b["name"], code, b["name"])


def _hard(error):
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code in (401, 403, 502, 503, 504)
    return not isinstance(error, ValueError)


def _failed(b, error):
    with _lock:
        count = _fails.get(_cache_key(b), 0) + 1
        _fails[_cache_key(b)] = count
    if b["checked"] and (_hard(error) or count >= 2):
        _mark(b, False, ttl=min(HEALTH_TTL * 2 ** (count - 1), BACKOFF_MAX))


def _served(b):
    with _lock:
        _fails.pop(_cache_key(b), None)


LANGUAGES = {"eng": "en", "dan": "da", "swe": "sv", "nor": "no", "nob": "no", "deu": "de", "ger": "de",
             "fra": "fr", "fre": "fr", "spa": "es", "ita": "it", "nld": "nl", "dut": "nl", "por": "pt",
             "jpn": "ja", "kor": "ko", "zho": "zh", "chi": "zh", "cmn": "zh"}


def _language(value):
    code = str(value or "en").strip().lower()
    code = LANGUAGES.get(code, code)
    return code if len(code) == 2 and code.isalpha() else "en"


def _auth(b):
    return {"Authorization": f"Bearer {b['api_key']}"} if b["api_key"] else {}


def _content_type(filename):
    return CONTENT_TYPES.get(filename.rsplit(".", 1)[-1].lower(), "application/octet-stream")


def _keyterms():
    terms = []
    for right in hearing.terms():
        term = re.sub(r"[<>{}\[\]\\]", "", right).strip()
        if term and len(term) <= 50 and len(term.split()) <= 5 and term not in terms:
            terms.append(term)
    return terms[:KEYTERMS_MAX]


def _request(b, filename, language="", words=(), prompt=""):
    """URL, headers and form fields for one clip, in the backend's own dialect. language tells it what
    is spoken and words what it may hear. prompt is the listed names, for a Whisper backend."""
    if b["kind"] == "elevenlabs":
        fields = [("model_id", b["model"]), ("tag_audio_events", "false")]
        fields += [("language_code", language)] if language else []
        terms = [word for word in words if 0 < len(word) <= 50]
        fields += [("keyterms", term) for term in [*terms, *_keyterms()][:KEYTERMS_MAX]]
        return f"{b['base_url']}/speech-to-text", {"xi-api-key": b["api_key"]}, fields
    fields = [("model", b["model"])]
    fields += [("language", language)] if language else []
    prompt = "\u3001".join(words) if words else prompt
    fields += [("prompt", prompt)] if prompt else []
    return f"{b['base_url']}/audio/transcriptions", _auth(b), fields


def _post(b, data, filename, language="", words=(), prompt=""):
    url, headers, fields = _request(b, filename, language, words, prompt)
    response = httpx.post(
        url,
        headers=headers,
        files=[("file", (filename, data, _content_type(filename)))] + [(k, (None, v)) for k, v in fields],
        timeout=httpx.Timeout(b["timeout"], connect=min(CONNECT_TIMEOUT, b["timeout"])),
    )
    try:
        body = _json(response) if response.is_success else {}
    except ValueError:
        body = None
    model = str((body or {}).get("model") or b["model"])
    paid = usage.service_for(b["base_url"]) in usage.SERVICES + usage.STT_ONLY
    usage.record_transcription(b["base_url"], model, data, filename, response.headers,
                               ok=response.is_success and body is not None, service=None if paid else b["name"])
    response.raise_for_status()
    if body is None:
        raise ValueError("answer is not a JSON object")
    return str(body.get("text", "")).strip(), _language(body.get("language") or body.get("language_code")), model


def _biased(b, data, filename):
    """One plain reading, with Whisper told the listed names. Not in coach mode, where a prompt in
    Latin letters would pull his Japanese away from its own script. A reading with nothing in it
    but the prompt's words is taken again without it, and that one stands."""
    told = "" if b.get("kind") == "elevenlabs" or parts.ask("coaching") else hearing.prompt()
    if not told:
        return _post(b, data, filename)
    heard = _post(b, data, filename, prompt=told)
    return _post(b, data, filename) if hearing.echoes(heard[0], told) else heard


def _tidies(b):
    """Whether a backend may write down what he meant to say instead of what he said."""
    return b.get("kind") == "elevenlabs"


def _quietly(b, data, filename, language="", words=()):
    """One more reading that nothing depends on, or ""."""
    try:
        return _post({**b, "timeout": BESIDE_TIMEOUT}, data, filename, language, words)[0]
    except ERRORS as error:
        log.warning("no second reading from %s: %s", b["name"], type(error).__name__)
        return ""


def _heard(b, data, filename, expect, meaning, readings=None, enough=None):
    """(text, language, model) from one backend. While expect, the Japanese asked for, is open, the
    clip is heard as Japanese and as English side by side, so what was plainly English stays so. While he is asked for
    a meaning, a line that is not enough by itself is heard as Japanese too, for the tutor to read beside it."""
    if not expect:
        heard = _biased(b, data, filename)
        if enough is not None and readings is not None and not _tidies(b) and heard[0] and not enough(heard[0]):
            japanese = _quietly(b, data, filename, "ja")
            if japanesefirst.believable(japanese) and japanese != heard[0]:
                readings[:] = [heard[0], japanese]
        return heard

    def told():
        try:
            return _post(b, data, filename, "ja", expect)[0], None
        except ERRORS as error:
            log.warning("no reading told the word from %s: %s", b["name"], type(error).__name__)
            return None

    beside = _pool.submit(_post, b, data, filename, "ja")
    english = _post(b, data, filename, "en")[0]
    japanese, _, model = beside.result()
    text = japanesefirst.pick(english, [lambda: (japanese, None)], expect, biased=None if _tidies(b) else told, meaning=meaning, kept=readings,
                              referee=lambda: _quietly(b, data, filename))
    return text, "ja" if answers.SCRIPT.search(text) else "en", model


def transcribe(data, filename):
    text, language, _ = transcribe_from(data, filename)
    return text, language


def _practising(backends):
    """The backends while a practice question is open: Whisper first, the default order's too."""
    names = [b["name"] for b in backends]
    return sorted([*backends, *(b for b in configured() if b["name"] not in names)], key=_tidies)


def transcribe_from(data, filename, skip=(), caller="", expect=(), meaning="", readings=None, enough=None, own=False):
    """(text, language, backend). skip names backends the caller already knows are likely out,
    the desk's own Whisper after gvoice failed; they are tried last instead of first. caller, such
    as phone, picks transcription.<caller>.backends when that is set, so a paid service can serve
    the phone while the desk stays on the free ones. expect is the Japanese an open practice question
    asks for, meaning its English, and readings a list that gets every way the clip was heard. enough, given
    while a practice question is open, says whether a text answers it by itself. own asks only a box of his own, never a paid or a counted
    service, for a clip he may still be in the middle of."""
    skipped = []
    empty = None
    backends = configured(caller=caller)
    if expect or enough is not None:
        backends = _practising(backends)
    if own:
        backends = [b for b in backends if b["checked"]]
    backends = [b for b in backends if b["name"] not in skip] + [b for b in backends if b["name"] in skip]
    for b in backends:
        if not healthy(b):
            skipped.append(f"{b['name']} unhealthy")
            continue
        start = time.monotonic()
        try:
            text, language, model = _heard(b, data, filename, expect, meaning, readings, enough)
        except ERRORS as error:
            _failed(b, error)
            if isinstance(error, httpx.HTTPStatusError) and error.response.status_code in (401, 403):
                _refused(b, error.response.status_code)
            skipped.append(f"{b['name']} failed ({type(error).__name__})")
            continue
        took = time.monotonic() - start
        _served(b)
        if not text:
            empty = empty or (b, language, model, took)
            skipped.append(f"{b['name']} heard nothing")
            continue
        return _done(b, text, language, model, took, skipped)
    if empty:
        b, language, model, took = empty
        return _done(b, "", language, model, took, skipped)
    reason = "; ".join(skipped) or "no transcription backend is set up"
    log.warning("stt failed on every backend: %s", reason)
    raise TranscriptionError(reason)


def _done(b, text, language, model, took, skipped):
    with _lock:
        _last.update(backend=b["name"], at=time.time())
    note = f", after {'; '.join(skipped)}" if skipped else ""
    log.info("stt served by %s (%s) in %.2fs%s", b["name"], model, took, note)
    return hearing.fix(text), language, b["name"]


def warm():
    """Has the Whisper of his own box load its model now, on a thread, for a line that is about to come: it lets go of it after ten
    minutes without one, and takes 2 to 8 s to load it."""
    now = time.monotonic()
    with _lock:
        if now - _warm["at"] < WARM_EVERY:
            return
        _warm["at"] = now
    threading.Thread(target=_load, name="stt-warm", daemon=True).start()


def _load():
    for b in configured():
        if not b["checked"] or not healthy(b):
            continue
        url, headers, fields = _request(b, "warm.wav", "en")
        try:
            httpx.post(url, headers=headers, files=[("file", ("warm.wav", SILENCE, "audio/wav"))] + [(k, (None, v)) for k, v in fields],
                       timeout=httpx.Timeout(b["timeout"], connect=CONNECT_TIMEOUT)).raise_for_status()
        except ERRORS as error:
            log.info("%s was not warmed: %s", b["name"], type(error).__name__)


def _known(b):
    if not b["checked"]:
        return True
    cached = _cached(b)
    return cached[0] if cached else None


def _refresh(backends):
    global _refreshing
    try:
        for b in backends:
            healthy(b)
    finally:
        with _lock:
            _refreshing = False


def _view(wait):
    global _refreshing
    values = _values()
    backends = configured(values)
    if wait:
        for b in backends:
            healthy(b)
    elif any(b["checked"] and not _fresh(_cached(b)) for b in backends):
        with _lock:
            start, _refreshing = not _refreshing, True
        if start:
            threading.Thread(target=_refresh, args=(backends,), daemon=True).start()
    rows = [{"name": b["name"], "model": b["model"], "healthy": _known(b), "checked": b["checked"]}
            for b in backends]
    first = next((row["name"] for row in rows if row["healthy"]), "")
    return rows, first, order(values)


def active():
    try:
        return _view(False)[1]
    except Exception:
        log.exception("stt status failed")
        return ""


def status(wait=False):
    rows, first, names = _view(wait)
    with _lock:
        last = dict(_last)
    return {"order": names, "active": first, "backends": rows, "last": last}
