"""diablo-accent.service: hears how a Japanese line was said, for the hub on the tailnet (docs/pronunciation.md).

POST /judge takes a wav, or 16 kHz mono s16le samples, with {"line", "contour"} as percent-encoded JSON in X-Line, and answers
what judge() found, with his pitch on every mora. POST /say takes {"line", "contour"} and answers a wav of the line said
right (accent/voice.py), with who says it in X-Voice and where each mora of it starts and ends in X-Times ([[start, end], ...] in
seconds), or 422 when there is none that is sure to be. GET /health answers {"ok", "loaded", "waiting"}.

Only the tailnet may ask. A recording lives in memory for as long as it is looked at and is never written down, and
nothing of it is logged. One is looked at at a time and WAITING may wait; a further one is told busy (503). The models
load on the first request and go with the process after DIABLO_ACCENT_IDLE seconds without one: it ends, and systemd
starts an empty one."""

import contextlib
import io
import ipaddress
import json
import logging
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import numpy as np

from . import sounds
from .sounds import Unsaid

log = logging.getLogger("diablo.accent")

PORT = 8761
TAILNET = ipaddress.ip_network("100.64.0.0/10")
MODELS = Path(os.environ.get("DIABLO_ACCENT_MODELS") or Path.home() / ".local/share/diablo-accent/models")
NATIVES = Path(os.environ.get("DIABLO_ACCENT_NATIVES") or Path.home() / ".local/share/diablo-accent/natives/lib/ogg")
IDLE = float(os.environ.get("DIABLO_ACCENT_IDLE") or 900)
RATE = 16000
SAID_RATE = 24000
MOST_BYTES = 2_000_000
MOST_S = 16.0
RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)
MOST_PHRASES, MOST_MORAE = 12, 60
WAITING = 4
READ_S = 10.0
LAST_S = 30.0


class Busy(RuntimeError):
    """More recordings are waiting than may."""


class Unheard(ValueError):
    """What came is not a recording that can be read."""


class Desk:
    """The models and the queue in front of them."""

    def __init__(self, models=MODELS, natives=NATIVES, clock=time.monotonic):
        self.models, self.natives = Path(models), natives
        self.clock = clock
        self.used = clock()
        self.tools = self.listed = self.voice = None
        self.room = threading.BoundedSemaphore(WAITING + 1)
        self.turn = threading.Lock()
        self.count = threading.Lock()
        self.inside = self.asking = 0

    @contextlib.contextmanager
    def request(self):
        """Counts a request from its first byte to its last, so the process does not end under one."""
        with self.count:
            self.asking += 1
        try:
            yield
        finally:
            with self.count:
                self.used = self.clock()
                self.asking -= 1

    def in_turn(self, work):
        if not self.room.acquire(blocking=False):
            raise Busy
        with self.count:
            self.inside += 1
        try:
            with self.turn:
                return work()
        finally:
            with self.count:
                self.used = self.clock()
                self.inside -= 1
            self.room.release()

    def _load(self):
        if self.tools is None:
            from . import accents, align, beats, falls, judge, track, voice

            aligner = align.Aligner(self.models / "phonemes.onnx", align.tokens(self.models / "phonemes.txt"))
            self.listed = accents.Accents(self.models / "accents.txt")
            self.voice = voice.Voice(self.natives)
            self.tools = judge.Tools(aligner, track.Tracker(), falls.load(), beats.load())

    def judge(self, body, line, contour):
        """What judge() finds in a recording, a wav or bare samples as bytes."""
        from . import judge

        def work():
            audio = samples(body) if isinstance(body, bytes) else body
            self._load()
            return judge.judge(audio, contour, self.tools, self.listed.accepted(line, contour, judge.accent_of))

        return self.in_turn(work)

    def say(self, line, contour):
        """(a wav of the line, native or drawn, [start, end] in seconds of every mora in it)."""
        from . import voice

        def work():
            self._load()
            samples, who, times = self.voice.say(line, contour, self.tools)
            return voice.wav(voice.resampled(samples, RATE, SAID_RATE), SAID_RATE), who, times

        return self.in_turn(work)

    def idle(self):
        return self.tools is not None and not self.inside and not self.asking and self.clock() - self.used > IDLE


def allowed(address):
    """The tailnet and this box itself may ask; nobody else."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip in TAILNET


def asked(raw):
    """(line, contour) of a request. ValueError when it is not one."""
    found = json.loads(raw)
    line, contour = found["line"], found["contour"]
    if not isinstance(line, str) or not isinstance(contour, list) or not 0 < len(contour) <= MOST_PHRASES:
        raise ValueError("no line")
    count = 0
    for phrase in contour:
        if not phrase["moras"] or not all(isinstance(mora, str) and high in (0, 1) for mora, high in phrase["moras"]):
            raise ValueError("no contour")
        count += len(phrase["moras"])
    if count > MOST_MORAE:
        raise ValueError("too long")
    return line, contour


def samples(body):
    """The audio of a request as float32 at RATE, no more of it than judge() needs to call it too long. Unheard when it is a
    wav that cannot be read, or one no microphone makes."""
    if body[:4] != b"RIFF":
        return np.frombuffer(body[:len(body) // 2 * 2], "<i2")[:int(MOST_S * RATE)].astype(np.float32) / 32768
    import soundfile

    from . import voice

    try:
        with soundfile.SoundFile(io.BytesIO(body)) as file:
            rate = file.samplerate
            if rate not in RATES or file.channels > 2:
                raise Unheard(f"{rate} Hz, {file.channels} channels")
            audio = file.read(int(MOST_S * rate), dtype="float32")
    except soundfile.LibsndfileError as error:
        raise Unheard("no wav") from error
    return voice.resampled(audio.mean(1) if audio.ndim > 1 else audio, rate)


def handler_for(desk):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "diablo-accent"
        timeout = READ_S

        def log_message(self, fmt, *args):
            log.debug("%s %s", self.client_address[0], fmt % args)

        def _send(self, code, body, media="application/json", **more):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for name, value in more.items():
                self.send_header(name.replace("_", "-"), value)
            if code >= 400:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not allowed(self.client_address[0]):
                return self._send(403, {"detail": "tailnet only"})
            if self.path != "/health":
                return self._send(404, {"detail": "not found"})
            self._send(200, {"ok": True, "loaded": desk.tools is not None, "waiting": desk.inside})

        def do_POST(self):
            with desk.request():
                self._answer()

        def _answer(self):
            if not allowed(self.client_address[0]):
                return self._send(403, {"detail": "tailnet only"})
            if self.path not in ("/judge", "/say"):
                return self._send(404, {"detail": "not found"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if not 0 < length <= MOST_BYTES:
                self.rfile.read(min(max(length, 0), 2 * MOST_BYTES))
                return self._send(413 if length > 0 else 400, {"detail": "no body, or one that is too long"})
            body = self.rfile.read(length)
            try:
                line, contour = asked(unquote(self.headers.get("X-Line") or "") if self.path == "/judge" else body)
            except (ValueError, KeyError, TypeError):
                return self._send(400, {"detail": "no line with a contour"})
            started = time.monotonic()
            try:
                if self.path == "/say":
                    sound, who, times = desk.say(line, contour)
                    return self._send(200, sound, "audio/wav", X_Voice=who, X_Times=json.dumps(times))
                found = desk.judge(body, line, contour)
            except Busy:
                return self._send(503, {"detail": "busy"})
            except Unheard:
                return self._send(400, {"detail": "no recording that can be read"})
            except (Unsaid, sounds.Unknown):
                return self._send(422, {"detail": "no version of the line that is sure to be right"})
            except Exception as error:
                log.warning("%s failed: %s", self.path, type(error).__name__)
                return self._send(500, {"detail": type(error).__name__})
            found["took"] = round(time.monotonic() - started, 2)
            log.info("judged in %.2f s", found["took"])
            self._send(200, found)

    return Handler


def tailscale_ip():
    try:
        out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.split()[0] if out.split() else ""


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    bind = os.environ.get("DIABLO_ACCENT_BIND") or tailscale_ip()
    if not bind:
        raise SystemExit("no tailnet address yet: set DIABLO_ACCENT_BIND or bring tailscale up")
    desk = Desk()
    server = ThreadingHTTPServer((bind, int(os.environ.get("DIABLO_ACCENT_PORT") or PORT)), handler_for(desk))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("listening on port %s", server.server_address[1])
    while not desk.idle():
        time.sleep(5)
    log.info("idle, letting the models go")
    server.shutdown()
    time.sleep(0.5)
    until = time.monotonic() + LAST_S
    while desk.asking and time.monotonic() < until:
        time.sleep(0.1)


if __name__ == "__main__":
    main()
