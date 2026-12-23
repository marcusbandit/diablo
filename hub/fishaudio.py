"""Fish Audio text to speech, the voice that goes first once a key is set (docs/voice.md).

One request per line on Fish's documented streaming endpoint with word timestamps,
POST /v1/tts/stream/with-timestamp: server sent events, each with a base64 chunk of raw 16 bit
mono PCM and the latest alignment snapshot of its text chunk. The PCM is read as it arrives and
asked for at speechjoin.RATE, so a line drops into the same splicing and playback path as
Cartesia's. Plain httpx, the same client the rest of the hub uses: the official SDK would add a
package the Pi's hub venv cannot install and the ears do not need, and the endpoint it wraps is
this one.

Billing is per UTF-8 byte of text (S3 Pro, about $15 per million), so `bytes_of` is what the
usage log counts. A 402 means the API credit ran out.

Fish takes 5 requests at a time on pay as you go, all keys and processes of the account together, and
answers the rest with a 429 without Retry-After. `speak` takes one of PLACES first and says a line that
was refused in passing again itself, so a full moment never reaches the choice of voice.
"""

import base64
import email.utils
import json
import logging
import os
import random
import shutil
import subprocess
import threading
import time

import httpx

from . import cues, oggopus, personas, slots, speechjoin

log = logging.getLogger("diablo.fish")

BASE = "https://api.fish.audio"
MODEL = personas.FISH_MODEL
VOICE = personas.FISH_DEFAULTS[personas.DIABLO]
MILIM_VOICE = personas.FISH_DEFAULTS[personas.MILIM]
PRICE_PER_BYTE = 15.0 / 1_000_000
WALLET_SCOPE = "billing:read"
FREE = ("s3-pro-free", "s2.1-pro-free")
PAID_RETRY_S = 600
LATENCIES = ("low", "normal", "balanced")
SPEED = float(personas.FISH_SPEED_DEFAULTS[personas.DIABLO])
MILIM_SPEED = float(personas.FISH_SPEED_DEFAULTS[personas.MILIM])
SPEEDS = (0.5, 2.0)
VOLUMES = (-20.0, 20.0)
KEYRING = ("service", "diablo", "account", "fish-audio")
KEY_SETTINGS = ("fish.api_key", "fish_api_key")
KEYRING_TTL = 300
# One place under the account's 5, left to the other box that speaks with the same key.
PLACES = slots.Slots(4)
# How long a line is tried again after its first refusal: when Fish is full, and when it fails.
BUSY_S = 6.0
FAULT_S = 2.0
RETRY_S = (0.15, 0.8)
# A paid line's audio starts in about 130 ms and keeps coming, so this long without any is a dead request.
TIMEOUT = httpx.Timeout(15, connect=5)
FREE_TIMEOUT = 60

_keyring = {"at": 0.0, "value": ""}
_keyring_lock = threading.Lock()
_shared = {}
_shared_lock = threading.Lock()
_paid = {"refused_until": 0.0}


def _client():
    """One kept-alive client per process, so a line after the first skips the TLS handshake."""
    with _shared_lock:
        if "client" not in _shared:
            _shared["client"] = httpx.Client(timeout=60, limits=httpx.Limits(max_keepalive_connections=4,
                                                                             keepalive_expiry=90))
        return _shared["client"]


WARM_S = 60.0
_warmed = {"at": 0.0}


def warm(client=None, clock=time.monotonic):
    """Opens the kept-alive connection now, so the next line does not pay for the TLS handshake (about a
    quarter of a second). Once every WARM_S at most. True when Fish was reached."""
    if _warmed["at"] and clock() - _warmed["at"] < WARM_S:
        return False
    _warmed["at"] = clock()
    try:
        (client or _client()).get(f"{BASE}/", timeout=5)
        return True
    except (httpx.HTTPError, OSError):
        _warmed["at"] = 0.0
        return False


class Error(Exception):
    """Fish refused or broke off a line. status is the HTTP status when there was one."""

    def __init__(self, message, status=None, credits=False, retry_after=None):
        super().__init__(message)
        self.status = status
        self.credits = credits
        self.retry_after = retry_after


def bytes_of(text):
    return len(str(text or "").encode("utf-8"))


def free(name):
    return str(name or "").endswith("-free")


def cost(units, name=MODEL):
    return 0.0 if free(name) else round(float(units or 0) * PRICE_PER_BYTE, 6)


def _from_keyring():
    """The key kept in the desktop keyring (secret-tool), read at most every KEYRING_TTL seconds."""
    if os.environ.get("DIABLO_KEYRING", "").strip().lower() in ("off", "0", "no", "false"):
        return ""
    with _keyring_lock:
        if _keyring["at"]:
            if time.monotonic() - _keyring["at"] > KEYRING_TTL and not _keyring.get("busy"):
                _keyring["busy"] = True
                threading.Thread(target=_read_keyring, name="fish-keyring", daemon=True).start()
            return _keyring["value"]
    return _read_keyring()


def _read_keyring():
    """Asks secret-tool for the key. The first ask waits; later ones run on a thread, so a line
    never waits on a locked keyring."""
    value = ""
    tool = shutil.which("secret-tool")
    if tool:
        try:
            found = subprocess.run([tool, "lookup", *KEYRING], capture_output=True, text=True, timeout=3)
            value = found.stdout.strip() if found.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            value = ""
    with _keyring_lock:
        _keyring.update(at=time.monotonic(), value=value, busy=False)
    return value


def key(get, keyring=True):
    """The API key: the hub setting fish.api_key, fish_api_key in config.toml, FISH_API_KEY in
    the environment, then the keyring entry `secret-tool store service diablo account fish-audio`.
    Empty when none is set, which leaves Fish out of the voice order."""
    for name in KEY_SETTINGS:
        value = str(get(name) or "").strip()
        if value:
            return value
    value = os.environ.get("FISH_API_KEY", "").strip()
    if value:
        return value
    return _from_keyring() if keyring else ""


def latency(get):
    value = str(get("fish.latency") or "").strip().lower()
    return value if value in LATENCIES else "balanced"


def model(get):
    return str(get("fish.model") or "").strip() or MODEL


def _number(get, key, default, bounds):
    try:
        value = float(str(get(key) or "").strip() or default)
    except (TypeError, ValueError):
        value = default
    return max(bounds[0], min(bounds[1], value))


def speed(get):
    """fish.speed, Fish's own pace (prosody.speed, 0.5 to 2.0), from settings narrowed to one
    persona (personas.voiced). Fish reads faster than Cartesia at the same multiplier, so it has its
    own setting rather than sharing speech_rate."""
    return _number(get, "fish.speed", SPEED, SPEEDS)


def volume(get):
    """fish.volume in decibels (prosody.volume), 0 leaves it alone."""
    return _number(get, "fish.volume", 0.0, VOLUMES)


def credit_refusal(status, body=""):
    if status == 402:
        return True
    text = str(body or "").lower()
    return status in (400, 403, 429) and any(word in text for word in ("credit", "balance", "insufficient"))


def _retry_after(response):
    """Seconds the answer asks to wait, from Retry-After as a number or a date, or None."""
    value = str((getattr(response, "headers", None) or {}).get("retry-after") or "").strip()
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, email.utils.parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError):
        return None


def down(error):
    """True when Fish itself is full, failing or out of reach, False when it refused this one line."""
    if isinstance(error, Error):
        return not error.credits and (error.status is None or error.status in (408, 429) or error.status >= 500)
    return isinstance(error, httpx.TransportError)


def retry_in(error, tries, since):
    """Seconds until the line is tried again in the same voice, or None to give up. since is the time gone
    since the first refusal. A dead request already cost TIMEOUT and is not repeated."""
    if not down(error) or isinstance(error, httpx.TimeoutException):
        return None
    left = (BUSY_S if getattr(error, "status", None) == 429 else FAULT_S) - since
    wait = max(getattr(error, "retry_after", None) or 0.0,
               min(RETRY_S[1], RETRY_S[0] * 2 ** (tries - 1)) * random.uniform(0.8, 1.2))
    return wait if wait <= left else None


def _placed(snapshots):
    """[(word, start, end)] of the newest snapshot of every chunk, from the start of the line."""
    words = []
    for seq in sorted(snapshots):
        offset, segments = snapshots[seq]
        for segment in segments:
            text = str(segment.get("text") or "").strip()
            if text:
                words.append((text, float(segment.get("start") or 0.0) + offset,
                              float(segment.get("end") or 0.0) + offset))
    return words


def events(lines, clock=time.monotonic, started=None, on_audio=None):
    """(pcm, [(word, start, end)], first_audio_s) out of the stream's lines. Audio chunks are
    joined in arrival order; the alignment kept per chunk_seq is the newest snapshot, shifted by
    its chunk's offset. first_audio_s is the time from `started` to the first audio chunk. on_audio
    gets (all the pcm so far, the words so far) with every chunk, for a line played while it is made."""
    pcm, snapshots, first = bytearray(), {}, None
    for line in lines:
        if not line or not line.startswith("data:"):
            continue
        try:
            event = json.loads(line[5:].strip())
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("error") or event.get("event") == "error":
            raise Error(str(event.get("error") or event.get("message") or "speech failed"))
        chunk = event.get("audio_base64")
        if chunk:
            if first is None and started is not None:
                first = clock() - started
            pcm += base64.b64decode(chunk)
        aligned = event.get("alignment")
        if isinstance(aligned, dict):
            snapshots[int(event.get("chunk_seq") or 0)] = (float(event.get("chunk_audio_offset_sec") or 0.0),
                                                           aligned.get("segments") or [])
        if chunk and on_audio is not None:
            on_audio(bytes(pcm[:len(pcm) - len(pcm) % 2]), _placed(snapshots))
    if not pcm:
        raise Error("the speech stream ended with no audio")
    return bytes(pcm[:len(pcm) - len(pcm) % 2]), _placed(snapshots), first


def body(text, voice, language="en", speed=1.0, lag="balanced", rate=speechjoin.RATE, volume=0.0, opus=False):
    out = {
        "text": text,
        "format": "pcm",
        "sample_rate": rate,
        "latency": lag,
        "normalize": True,
        "language": language,
    }
    if opus:
        out.update(format="opus", sample_rate=oggopus.RATE, opus_bitrate=oggopus.BITRATE)
    if voice:
        out["reference_id"] = voice
    prosody = {}
    if speed and abs(float(speed) - 1.0) > 1e-3:
        prosody["speed"] = max(SPEEDS[0], min(SPEEDS[1], float(speed)))
    if volume and abs(float(volume)) > 1e-3:
        prosody["volume"] = max(VOLUMES[0], min(VOLUMES[1], float(volume)))
    if prosody:
        out["prosody"] = prosody
    return out


def sounds(lines):
    """The sound of a stream's lines, piece by piece as it comes, as Fish sent it."""
    for line in lines:
        if not line or not line.startswith("data:"):
            continue
        try:
            event = json.loads(line[5:].strip())
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("error") or event.get("event") == "error":
            raise Error(str(event.get("error") or event.get("message") or "speech failed"))
        if event.get("audio_base64"):
            yield base64.b64decode(event["audio_base64"])


def _refused(response):
    try:
        response.read()
        said = response.text
    except Exception:
        said = ""
    return Error(f"fish answered {response.status_code}", response.status_code,
                 credit_refusal(response.status_code, said), _retry_after(response))


def say(text, api_key, voice, language="en", speed=1.0, lag="balanced", name=MODEL, timeout=60,
        client=None, stats=None, volume=0.0, on_audio=None):
    """(pcm, words) of one line at speechjoin.RATE. Raises Error on a refusal or a broken stream
    and httpx.HTTPError when Fish cannot be reached. stats, a dict, gets first_audio_s and
    total_s."""
    started = time.monotonic()
    headers = {"Authorization": f"Bearer {api_key}", "model": name, "Content-Type": "application/json"}
    payload = body(text, voice, language, speed, lag, volume=volume)
    stream = (client or _client()).stream("POST", f"{BASE}/v1/tts/stream/with-timestamp", headers=headers,
                                      json=payload, timeout=timeout)
    with stream as response:
        if response.status_code >= 400:
            raise _refused(response)
        pcm, words, first = events(response.iter_lines(), started=started, on_audio=on_audio)
    if stats is not None:
        stats.update(first_audio_s=first, total_s=time.monotonic() - started)
    return pcm, words


def spend(api_key, timeout=10):
    """{limit, spent, reset} in USD of the key itself (GET /apikey/self). A scoped key, the kind
    Fish hands out by default, can read this but not the wallet; limit is None without a cap."""
    answer = httpx.get(f"{BASE}/apikey/self", headers={"Authorization": f"Bearer {api_key}"}, timeout=timeout)
    answer.raise_for_status()
    data = answer.json()

    def money(field):
        try:
            return float(data[field]) if data.get(field) not in (None, "") else None
        except (TypeError, ValueError):
            return None

    return {"limit": money("spend_limit_usd"), "spent": money("spend_current_usd"),
            "reset": str(data.get("spend_limit_reset") or "")}


def account(api_key, timeout=10):
    """What Fish says about the account: the wallet when the key may read it, else the key's own
    spend limit. {"wallet": {...} or None, "key": {...} or None}, plus "needs" naming the scope when
    the wallet was refused for want of it, or "refused" when it was refused for any other reason."""
    out = {"wallet": None, "key": None}
    try:
        out["wallet"] = balance(api_key, timeout)
    except httpx.HTTPStatusError as error:
        if error.response.status_code not in (401, 403):
            raise
        if error.response.status_code == 403 and "scope" in error.response.text.lower():
            out["needs"] = WALLET_SCOPE
        else:
            out["refused"] = True
        try:
            out["key"] = spend(api_key, timeout)
        except httpx.HTTPError:
            if "needs" not in out:
                raise
    return out


def tiers(name, now=None):
    """The models to ask, in order: the paid one unless it refused for want of credit in the last
    PAID_RETRY_S, then the free tier (s3-pro-free, then s2.1-pro-free). Once the account has credit
    the next retry of the paid model works and the free tier is left again."""
    if free(name):
        return [name]
    paid = [] if (now or time.monotonic()) < _paid["refused_until"] else [name]
    return paid + [model for model in FREE if model != name]


def speak(text, api_key, voice, language="en", speed=1.0, lag="balanced", name=MODEL, timeout=None, client=None,
          stats=None, now=None, volume=0.0, turn=None, on_audio=None):
    """say() in one of PLACES, again after a passing refusal (retry_in), on the models of tiers(name). turn,
    a slots.Turn, says whether the line is spoken now or made ahead. stats gets the model that spoke, the
    text it was sent, how many tries it took and waited_s, the time before the try that worked. Raises the
    last refusal, its credits flag set when the paid model was refused for want of credit, when none of
    them would say the line. on_audio, as in events(), is only called for the paid model, and a line that
    breaks off after its first call is not tried again here: some of it may have been heard."""
    turn = turn or slots.Turn()
    asked, first_refusal, tries, broke = time.monotonic(), None, 0, False
    begun = []

    def growing(pcm, words):
        begun.append(True)
        on_audio(pcm, words)

    try:
        while True:
            tries += 1
            try:
                with PLACES.place(turn):
                    began = time.monotonic()
                    said = _by_tier(text, api_key, voice, language, speed, lag, name, timeout, client, stats, now,
                                    volume, growing if on_audio is not None else None)
                if stats is not None:
                    stats.update(tries=tries, waited_s=began - asked)
                return said
            except (Error, httpx.TransportError) as error:
                broke = broke or getattr(error, "unpaid", False)
                first_refusal = first_refusal or time.monotonic()
                wait = retry_in(error, tries, time.monotonic() - first_refusal)
                if wait is None or begun:
                    if broke and isinstance(error, Error):
                        error.credits = True
                    raise
                log.info("fish refused a line in passing (%s), trying again in %.2f s",
                         getattr(error, "status", None) or type(error).__name__, wait)
                if getattr(error, "retry_after", None):
                    PLACES.shut(error.retry_after)
                PLACES.rest(turn, wait)
    finally:
        PLACES.settle(turn)


def stream(text, api_key, voice, language="en", speed=1.0, lag="balanced", name=MODEL, stats=None, volume=0.0):
    """speak() for a listener who hears it as it is made: pieces of an Ogg Opus stream, the first as soon as Fish
    has it, about 0.15 s in. The same places, tries and models as speak(). Once a piece is out the line stays
    in that voice, so what breaks off after it is raised and not said again. stats gets the model and the text it was sent."""
    turn = slots.Turn()
    first_refusal, tries, broke = None, 0, False
    try:
        while True:
            tries += 1
            begun = False
            try:
                with PLACES.place(turn):
                    for piece in _pieces(text, api_key, voice, language, speed, lag, name, stats, volume):
                        begun = True
                        yield piece
                return
            except (Error, httpx.TransportError) as error:
                broke = broke or getattr(error, "unpaid", False)
                first_refusal = first_refusal or time.monotonic()
                wait = None if begun else retry_in(error, tries, time.monotonic() - first_refusal)
                if wait is None:
                    if broke and isinstance(error, Error):
                        error.credits = True
                    raise
                log.info("fish refused a line in passing (%s), trying again in %.2f s",
                         getattr(error, "status", None) or type(error).__name__, wait)
                if getattr(error, "retry_after", None):
                    PLACES.shut(error.retry_after)
                PLACES.rest(turn, wait)
    finally:
        PLACES.settle(turn)


def _pieces(text, api_key, voice, language, speed, lag, name, stats, volume):
    """One try of stream() on the models of tiers(name), handed on as _by_tier does until one makes a sound."""
    last, unpaid = Error("no fish model to ask"), False
    for model in tiers(name):
        sent, begun = cues.for_model(text, model), False
        headers = {"Authorization": f"Bearer {api_key}", "model": model, "Content-Type": "application/json"}
        payload = body(sent, voice, language, speed, "balanced" if free(model) and lag == "low" else lag, volume=volume, opus=True)
        try:
            with _client().stream("POST", f"{BASE}/v1/tts/stream/with-timestamp", headers=headers, json=payload,
                                  timeout=FREE_TIMEOUT if free(model) else TIMEOUT) as response:
                if response.status_code >= 400:
                    raise _refused(response)
                for piece in sounds(response.iter_lines()):
                    if not begun and stats is not None:
                        stats.update(model=model, text=sent)
                    if not begun and model == name:
                        _paid["refused_until"] = 0.0
                    begun = True
                    yield piece
            if not begun:
                raise Error("the speech stream ended with no audio")
            return
        except Error as error:
            last = error
            if not begun and model == name and error.credits:
                unpaid = True
                _paid["refused_until"] = time.monotonic() + PAID_RETRY_S
                continue
            if not begun and free(model) and (error.credits or error.status == 429):
                continue
            error.unpaid = unpaid
            raise
    last.unpaid = unpaid
    raise last


def _by_tier(text, api_key, voice, language, speed, lag, name, timeout, client, stats, now, volume, on_audio=None):
    """One try on the models of tiers(name): a credit refusal or a fair-use 429 of a free model moves to the
    next. The refusal raised has unpaid set when the paid model wanted credit."""
    last, unpaid = None, False
    for model in tiers(name, now):
        sent = cues.for_model(text, model)
        if stats is not None:
            stats.update(model=model, text=sent)
        try:
            said = say(sent, api_key, voice, language, speed, "balanced" if free(model) and lag == "low" else lag,
                       model, timeout or (FREE_TIMEOUT if free(model) else TIMEOUT), client, stats, volume,
                       **({"on_audio": on_audio} if on_audio is not None and not free(model) else {}))
        except Error as error:
            last = error
            if model == name and error.credits:
                unpaid = True
                _paid["refused_until"] = time.monotonic() + PAID_RETRY_S
                continue
            if free(model) and (error.credits or error.status == 429):
                continue
            error.unpaid = unpaid
            raise
        if model == name:
            _paid["refused_until"] = 0.0
        return said
    if last is None:
        raise Error("no fish model to ask")
    last.unpaid = unpaid
    raise last


def model_info(api_key, voice_id, timeout=10):
    """{title, languages, tags} of a voice from GET /model/{id}."""
    answer = httpx.get(f"{BASE}/model/{voice_id}", headers={"Authorization": f"Bearer {api_key}"}, timeout=timeout)
    answer.raise_for_status()
    data = answer.json()
    return {"title": str(data.get("title") or ""), "languages": list(data.get("languages") or []),
            "tags": list(data.get("tags") or [])}


def balance(api_key, timeout=10):
    """{credit, topped_up, status} in USD from GET /wallet/self/api-credit."""
    answer = httpx.get(f"{BASE}/wallet/self/api-credit", headers={"Authorization": f"Bearer {api_key}"},
                       timeout=timeout)
    answer.raise_for_status()
    data = answer.json()

    def money(field):
        try:
            return float(data.get(field) or 0)
        except (TypeError, ValueError):
            return 0.0

    return {"credit": money("credit"), "topped_up": money("cumulative_top_up"),
            "status": str(data.get("balance_status") or "")}
