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
"""

import base64
import json
import os
import shutil
import subprocess
import threading
import time

import httpx

from . import speechjoin

BASE = "https://api.fish.audio"
MODEL = "s3-pro"
VOICE = "4ded85577e3243dcae310903d0ae75cc"
MILIM_VOICE = "91f2fedea8bc4465a6c668b2776be809"
PRICE_PER_BYTE = 15.0 / 1_000_000
LATENCIES = ("low", "normal", "balanced")
KEYRING = ("service", "diablo", "account", "fish-audio")
KEY_SETTINGS = ("fish.api_key", "fish_api_key")
KEYRING_TTL = 300

_keyring = {"at": 0.0, "value": ""}
_keyring_lock = threading.Lock()
_shared = {}
_shared_lock = threading.Lock()


def _client():
    """One kept-alive client per process, so a line after the first skips the TLS handshake."""
    with _shared_lock:
        if "client" not in _shared:
            _shared["client"] = httpx.Client(timeout=60, limits=httpx.Limits(max_keepalive_connections=4,
                                                                             keepalive_expiry=90))
        return _shared["client"]


class Error(Exception):
    """Fish refused or broke off a line. status is the HTTP status when there was one."""

    def __init__(self, message, status=None, credits=False):
        super().__init__(message)
        self.status = status
        self.credits = credits


def bytes_of(text):
    return len(str(text or "").encode("utf-8"))


def cost(units):
    return round(float(units or 0) * PRICE_PER_BYTE, 6)


def _from_keyring():
    """The key kept in the desktop keyring (secret-tool), read at most every KEYRING_TTL seconds."""
    if os.environ.get("DIABLO_KEYRING", "").strip().lower() in ("off", "0", "no", "false"):
        return ""
    with _keyring_lock:
        if time.monotonic() - _keyring["at"] < KEYRING_TTL and _keyring["at"]:
            return _keyring["value"]
        value = ""
        tool = shutil.which("secret-tool")
        if tool:
            try:
                found = subprocess.run([tool, "lookup", *KEYRING], capture_output=True, text=True, timeout=3)
                value = found.stdout.strip() if found.returncode == 0 else ""
            except (OSError, subprocess.SubprocessError):
                value = ""
        _keyring.update(at=time.monotonic(), value=value)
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


def credit_refusal(status, body=""):
    if status == 402:
        return True
    text = str(body or "").lower()
    return status in (400, 403, 429) and any(word in text for word in ("credit", "balance", "insufficient"))


def events(lines, clock=time.monotonic, started=None):
    """(pcm, [(word, start, end)], first_audio_s) out of the stream's lines. Audio chunks are
    joined in arrival order; the alignment kept per chunk_seq is the newest snapshot, shifted by
    its chunk's offset. first_audio_s is the time from `started` to the first audio chunk."""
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
    if not pcm:
        raise Error("the speech stream ended with no audio")
    words = []
    for seq in sorted(snapshots):
        offset, segments = snapshots[seq]
        for segment in segments:
            text = str(segment.get("text") or "").strip()
            if text:
                words.append((text, float(segment.get("start") or 0.0) + offset,
                              float(segment.get("end") or 0.0) + offset))
    return bytes(pcm[:len(pcm) - len(pcm) % 2]), words, first


def body(text, voice, language="en", speed=1.0, lag="balanced", rate=speechjoin.RATE):
    out = {
        "text": text,
        "format": "pcm",
        "sample_rate": rate,
        "latency": lag,
        "normalize": True,
        "language": language,
    }
    if voice:
        out["reference_id"] = voice
    if speed and abs(float(speed) - 1.0) > 1e-3:
        out["prosody"] = {"speed": max(0.5, min(2.0, float(speed)))}
    return out


def say(text, api_key, voice, language="en", speed=1.0, lag="balanced", name=MODEL, timeout=60,
        client=None, stats=None):
    """(pcm, words) of one line at speechjoin.RATE. Raises Error on a refusal or a broken stream
    and httpx.HTTPError when Fish cannot be reached. stats, a dict, gets first_audio_s and
    total_s."""
    started = time.monotonic()
    headers = {"Authorization": f"Bearer {api_key}", "model": name, "Content-Type": "application/json"}
    payload = body(text, voice, language, speed, lag)
    stream = (client or _client()).stream("POST", f"{BASE}/v1/tts/stream/with-timestamp", headers=headers,
                                      json=payload, timeout=timeout)
    with stream as response:
        if response.status_code >= 400:
            try:
                response.read()
                said = response.text
            except Exception:
                said = ""
            raise Error(f"fish answered {response.status_code}", response.status_code,
                        credit_refusal(response.status_code, said))
        pcm, words, first = events(response.iter_lines(), started=started)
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
    spend limit. {"wallet": {...} or None, "key": {...} or None}."""
    out = {"wallet": None, "key": None}
    try:
        out["wallet"] = balance(api_key, timeout)
    except httpx.HTTPStatusError as error:
        if error.response.status_code not in (401, 403):
            raise
        out["key"] = spend(api_key, timeout)
    return out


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
