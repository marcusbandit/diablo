import copy
import logging
import re
import threading
import time
import wave
from pathlib import Path

import httpx
import numpy as np

from hub import japanesefirst, localenv, personas

from . import bilingual, livewords, tls, whole

HALLUCINATION = re.compile(
    r"^(?:thank you(?: for watching)?|thanks for watching|bye bye?)\s*[.!?]*$",
    re.IGNORECASE,
)

_dictation_cache = {"checked": 0.0, "value": False}

log = logging.getLogger("diablo.stt")

LOCAL_TIMEOUT_S = 5.0
LOCAL_CONNECT_S = 1.0
SECOND_LOOK_S = 2.5
STRETCH_PAD_S = 0.4
BACKOFF_START_S = 30.0
BACKOFF_MAX_S = 300.0
BUSY = (409, 503)
LANGUAGE = "en"
LANGUAGES = "en,ja"
CODE = re.compile(r"^(?:auto|[a-z]{2,3})$")
_down = {"until": 0.0, "fails": 0}
_down_lock = threading.Lock()


class Busy(httpx.HTTPError):
    pass


def write_wav(audio, sample_rate, path):
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())


def is_noise(text):
    text = text.strip()
    return len(text) < 2 or bool(HALLUCINATION.match(text))


def transcribe_file(path, cfg, fallback=True):
    return transcribe(path, cfg, fallback)[0]


def transcribe(path, cfg, fallback=True, japanese=False, expect=(), meaning="", readings=None, said=None, english=False):
    """(words, path) for a wav. stt_via gvoice asks the dictation daemon on this box, and when it
    fails, with fallback, sends the clip to the hub with local skipped, so Groq takes it. stt_via
    hub always sends it to the hub, which tries diablo-stt and then Groq. path names who
    transcribed it: local, or hub plus the hub's backend. japanese says a Japanese answer was asked
    for, so what is not clearly English is heard as Japanese, expect is that answer, which the
    Japanese readings are held against (hub/japanesefirst.py), meaning its English, and readings a list that gets every way it was heard. said is what he heard last in a
    talk about Japanese, None in any other: such a line is read as a whole (voice/whole.py).
    english says he was asked for the English of something, so a short answer is not looked for Japanese."""
    if str(cfg.get("stt_via") or "gvoice").strip().lower() == "hub":
        text, backend = transcribe_via_hub(path, cfg)
        return text, f"hub {backend}"
    started = time.monotonic()
    if _local_down():
        if not fallback:
            raise httpx.ConnectError("gvoice is backed off after failing")
        reason = "local backed off"
    else:
        try:
            text = _gvoice(path, cfg, japanese, expect, meaning, readings, said, english)
        except (httpx.HTTPError, OSError, ValueError) as error:
            if not isinstance(error, Busy):
                _local_failed(not isinstance(error, (httpx.HTTPStatusError, ValueError)))
            if not fallback:
                raise
            reason = f"local failed ({type(error).__name__}: {error})"
        else:
            _local_served()
            if fallback:
                log.info("stt served by local in %.2fs", time.monotonic() - started)
            return text, "local"
    log.warning("stt %s, asking the hub", reason)
    text, backend = transcribe_via_hub(path, cfg, skip="local")
    log.warning("stt served by hub %s in %.2fs, %s", backend, time.monotonic() - started, reason)
    return text, f"hub {backend}"


def local_timeout(path, cfg):
    """The read timeout for gvoice: stt_local_timeout_s plus a second for every 10 s of audio,
    so a long clip is not cut off. gvoice runs 13 to 70 times faster than real time."""
    try:
        base = float(cfg.get("stt_local_timeout_s") or LOCAL_TIMEOUT_S)
    except (TypeError, ValueError):
        base = LOCAL_TIMEOUT_S
    return base + clip_seconds(path) / 10.0


def clip_seconds(path):
    try:
        with wave.open(str(path), "rb") as handle:
            return handle.getnframes() / float(handle.getframerate() or 1)
    except (OSError, EOFError, wave.Error):
        return 0.0


def language_params(cfg):
    """What gvoice is told about language for an ears clip. The ears never inherit the
    dictation's language: Marcus can set his dictation to Japanese or to auto, and then
    English turns came back as Japanese. stt_language is en by default, which still writes
    Japanese he says in kana and kanji; auto splits the clip at pauses and detects each part
    among stt_languages."""
    language = str(cfg.get("stt_language") or LANGUAGE).strip().lower()
    if not CODE.match(language):
        language = LANGUAGE
    params = {"lang": language}
    if language == "auto":
        langs = cfg.get("stt_languages") or LANGUAGES
        langs = [str(l).strip().lower() for l in (langs if isinstance(langs, (list, tuple)) else str(langs).split(","))]
        params["langs"] = ",".join(l for l in langs if CODE.match(l) and l != "auto") or LANGUAGES
    return params


def _ask(path, cfg, params, what="file", timeout=None, tries=3):
    token = Path(cfg["gvoice_token_path"]).read_text().strip()
    base = cfg["gvoice_base"].rstrip("/")
    timeout = httpx.Timeout(local_timeout(path, cfg) if timeout is None else timeout, connect=LOCAL_CONNECT_S)
    last_error = None
    for attempt in range(tries):
        try:
            response = httpx.get(f"{base}/{what}" + (f"/{path}" if what == "file" else ""), params=params,
                                 headers={"X-Gvoice-Token": token}, timeout=timeout, verify=tls.context())
            if response.status_code in BUSY:
                raise Busy(f"daemon busy: {response.status_code}")
            response.raise_for_status()
            return response.json()
        except Busy as error:
            last_error = error
            if attempt < tries - 1:
                time.sleep(1.2)
    raise last_error


def second_look(cfg):
    """Whether Japanese inside an English pinned clip is heard again as Japanese. stt_japanese in
    config.toml, on by default."""
    return str(cfg.get("stt_japanese", "on")).strip().lower() not in ("off", "0", "false", "no")


def names():
    """Words that look Japanese and are not: the personas and what local.env lists for the voice."""
    found = set(personas.PERSONAS)
    for key in ("DIABLO_SAY_AS", "DIABLO_SAY_ENGLISH"):
        for part in str(localenv.get(key) or "").split(","):
            word = part.partition("=")[0].strip().lower()
            if word:
                found.add(word)
    return frozenset(found)


class Gvoice:
    """The decoder voice/bilingual.py works with, over the dictation daemon. The English pass of the
    whole clip is kept, with the daemon's vocabulary applied to it. Everything after that pass shares
    SECOND_LOOK_S and a tenth of the clip's length, and never waits for a busy daemon: the English
    words are in hand by then."""

    def __init__(self, path, cfg):
        self.path, self.cfg = path, cfg
        self.english = None
        self.until = None
        self.first = None

    def _again(self, params, what="file"):
        left = self.until - time.monotonic()
        if left <= 0:
            raise httpx.ReadTimeout("the second look ran out of time")
        return _ask(self.path, self.cfg, params, what, timeout=left, tries=1)

    def _part(self, start, end):
        return {"start": f"{start:.3f}", "end": f"{end:.3f}"} if end is not None else {}

    def words(self, language, start=0.0, end=None):
        params = {"lang": language, "words": "1", **self._part(start, end)}
        whole = end is None
        if whole and language == "en" and not start and self.first is not None:
            return copy.deepcopy(self.first)
        if whole and language == "en":
            data = _ask(self.path, self.cfg, params)
            self.english = str(data.get("text", "")).strip()
            self.until = time.monotonic() + SECOND_LOOK_S + clip_seconds(self.path) / 10.0
        else:
            data = self._again(params)
        heard = bilingual.Pass(str(data.get("text" if whole else "heard") or "").strip(),
                               [bilingual.Word(*word) for word in data.get("words") or ()],
                               float(data.get("logprob") or 0.0))
        if whole and language == "en":
            self.first = copy.deepcopy(heard)
        return heard

    def pieces(self):
        return [tuple(piece) for piece in self._again({"pieces": "1"})["pieces"]]

    def language(self, start, end):
        heard = self._again({"detect": "en,ja", **self._part(start, end)})["languages"]
        return heard["en"], heard["ja"]

    def rewritten(self, text):
        return str(self._again({"text": text}, "rewrite").get("text") or text).strip()


def _samples(path):
    with wave.open(str(path), "rb") as handle:
        return np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2").astype(np.float32) / 32768.0


def _as_a_whole(path, said):
    """One reading of the whole clip on a thread of its own, as a function that waits for it. It gives "" when there is none
    to trust."""
    found = {}

    def listen():
        try:
            found["text"] = whole.read(_samples(path), said, timeout=SECOND_LOOK_S + clip_seconds(path) / 10.0) or ""
        except (OSError, EOFError, ValueError, wave.Error) as error:
            log.warning("no reading of the whole line (%s: %s)", type(error).__name__, error)

    reader = threading.Thread(target=listen, name="whole", daemon=True)
    reader.start()

    def text():
        reader.join()
        return found.get("text", "")

    return text


def _mixed(decoder, path, said, readings=None, asked_english=False):
    """A line of a talk about Japanese that is not asked to be Japanese, or "": the whole reading, which writes his
    Japanese as Japanese, with the plain English one kept beside it. A word or two
    without any Japanese in it is left to the reader that tells the languages apart by ear. asked_english says the question
    was after the English of something: a short answer then stands as the plain English reading has it, unless the whole one holds Japanese that is his
    own and not from the question (#1138)."""
    read = _as_a_whole(path, said)
    english = decoder.words("en").text
    text = read()
    if asked_english and english and not whole.SCRIPT.search(english) and not whole.mostly_english(english) and not whole.mostly_english(text) \
            and (not whole.SCRIPT.search(text) or whole.prompted(text, said)):
        if readings is not None:
            readings += [one for one in dict.fromkeys((english, text)) if one and not whole.SCRIPT.search(one)]
        return english
    if not text:
        return ""
    try:
        text = decoder.rewritten(text)
    except (httpx.HTTPError, OSError, ValueError) as error:
        log.info("the whole reading stands without the vocabulary (%s)", type(error).__name__)
    if readings is not None:
        readings += [one for one in dict.fromkeys((text, english)) if one]
    return "" if whole.misheard(text) else text


def _japanese_first(decoder, path, expect, meaning, readings=None, said=None):
    """The clip while expect, the Japanese asked for, is open: the livewords box's two Japanese readers, then
    gvoice told it is Japanese, on the whole clip and, when those two were not both there, on the speech alone. When one of them comes close, the
    reading that leans to the word asked for counts too. A sentence of English with Japanese in it is taken from the reading
    of the whole clip (said), which the others are no good at."""
    mixed = _as_a_whole(path, said) if said is not None else str
    local = {}

    def listen():
        try:
            local.update(livewords.read_japanese(_samples(path), expect=expect) or {})
        except (OSError, EOFError, ValueError, wave.Error) as error:
            log.warning("no Japanese reading (%s: %s)", type(error).__name__, error)

    reader = threading.Thread(target=listen, name="japanese", daemon=True)
    reader.start()
    first = decoder.words("en")

    def sense():
        reader.join()
        return (local["text"], None) if local else None

    def second():
        return (local["second"], None) if local.get("second") else None

    def told():
        return (local["told"], None) if local.get("told") else None

    def clip():
        heard = decoder.words("ja")
        return heard.text, heard.logprob

    def speech():
        if local.get("text") and local.get("second"):
            return None
        pieces = decoder.pieces()
        if not pieces:
            return None
        heard = decoder.words("ja", max(0.0, pieces[0][0] - STRETCH_PAD_S), pieces[-1][1] + STRETCH_PAD_S)
        return heard.text, heard.logprob

    def careful(read):
        def reading():
            try:
                return read()
            except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, wave.Error) as error:
                log.warning("no Japanese reading (%s: %s)", type(error).__name__, error)
                return None

        return reading

    heard = japanesefirst.pick(first.text, [careful(read) for read in (sense, second, clip, speech)], expect,
                               first.logprob, clip_seconds(path), biased=told, meaning=meaning, faithful=2, kept=readings)
    text = mixed()
    if not whole.mostly_english(text):
        return heard
    if readings is not None and text not in readings:
        readings.insert(0, text)
    return text if whole.mostly_english(heard) else heard


def _gvoice(path, cfg, japanese=False, expect=(), meaning="", readings=None, said=None, english=False):
    params = language_params(cfg)
    asked = japanese and bool(expect)
    if not second_look(cfg) or params["lang"] != "en" and not asked:
        return str(_ask(path, cfg, params).get("text", "")).strip()
    decoder = Gvoice(path, cfg)
    if asked:
        return _japanese_first(decoder, path, expect, meaning, readings, said)
    try:
        mixed = _mixed(decoder, path, said, readings, english) if said is not None else ""
        if mixed:
            return mixed
        text, how = bilingual.transcribe(decoder, japanese, names())
        return decoder.rewritten(text) if how != "en" else text
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError) as error:
        if decoder.english is None:
            raise
        log.warning("no second look for Japanese (%s: %s)", type(error).__name__, error)
        return decoder.english


def _local_down():
    with _down_lock:
        return time.monotonic() < _down["until"]


def _local_failed(hard):
    """A refused connection, a timeout or a missing token backs gvoice off at once; an error
    answer or a bad body only when it happens twice in a row, so one bad clip does not."""
    with _down_lock:
        _down["fails"] += 1
        if hard or _down["fails"] >= 2:
            wait = min(BACKOFF_START_S * 2 ** (_down["fails"] - 1), BACKOFF_MAX_S)
            _down["until"] = time.monotonic() + wait


def _local_served():
    with _down_lock:
        _down.update(until=0.0, fails=0)


def transcribe_via_hub(path, cfg, skip=""):
    """(words, backend) from the hub's POST /v1/stt. skip names backends for the hub to try last."""
    data = Path(path).read_bytes()
    headers = {"X-Diablo-Token": cfg.get("hub_token", ""), "Content-Type": "audio/wav",
               "X-Filename": Path(path).name}
    if skip:
        headers["X-Stt-Skip"] = skip
    for attempt in range(2):
        try:
            response = httpx.post(
                f"{cfg['hub_url'].rstrip('/')}/v1/stt",
                headers=headers,
                content=data,
                timeout=httpx.Timeout(45, connect=4),
                verify=tls.context(),
            )
        except httpx.ConnectError:
            if attempt:
                raise
            time.sleep(0.5)
            continue
        response.raise_for_status()
        body = response.json()
        return str(body.get("text", "")).strip(), str(body.get("backend") or "unknown")


def dictation_status(cfg, timeout=1.0):
    """The dictation daemon's /status. Raises OSError when it is not set up or not up."""
    token_path = Path(cfg.get("gvoice_token_path", ""))
    if not token_path.is_file():
        raise FileNotFoundError(f"no gvoice token at {token_path}")
    response = httpx.get(f"{cfg['gvoice_base'].rstrip('/')}/status",
                         headers={"X-Gvoice-Token": token_path.read_text().strip()}, timeout=timeout, verify=tls.context())
    response.raise_for_status()
    return response.json()


def is_dictating(cfg, ttl=1.0):
    now = time.monotonic()
    if now - _dictation_cache["checked"] < ttl:
        return _dictation_cache["value"]
    try:
        token = Path(cfg["gvoice_token_path"]).read_text().strip()
        base = cfg["gvoice_base"].rstrip("/")
        response = httpx.get(
            f"{base}/status",
            headers={"X-Gvoice-Token": token},
            timeout=2,
            verify=tls.context(),
        )
        response.raise_for_status()
        value = bool(response.json().get("listening", False))
    except Exception:
        value = False
    _dictation_cache["checked"] = now
    _dictation_cache["value"] = value
    return value
