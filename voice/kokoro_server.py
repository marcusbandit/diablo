"""diablo-kokoro: Kokoro-82M on 127.0.0.1:8769, the ears' local voice in a process of its own.

It holds about 2 GB with torch and the readers loaded, so it runs under its own memory cap
(deploy/diablo-kokoro.service) and a crash or an OOM here costs one line in Piper's voice,
never the ears. The model loads lazily on the first /say or /warm request and is dropped after
DIABLO_KOKORO_IDLE seconds without one by exiting, so the CUDA context and heap return to the OS
and systemd starts a fresh, empty process.

    POST /say     {"text", "voice", "speed"}  16 bit mono PCM at 24 kHz; X-Words holds
                                              [[word, start, end], ...] in seconds
    POST /warm    {"voices": [...]}           loads those voices and says a word in each
    POST /health  {}                          {"ready", "ja"}
"""

import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from voice import kokoro

log = logging.getLogger("diablo.kokoro")
IDLE = float(os.environ.get("DIABLO_KOKORO_IDLE", "300"))
REAP_EVERY = 10.0
ENGINE = kokoro.Engine()


class Activity:
    """Tracks in-flight requests and last use so the reaper exits only when idle."""

    def __init__(self, engine=None, idle=IDLE, clock=time.monotonic):
        self.engine = ENGINE if engine is None else engine
        self.idle = idle
        self.clock = clock
        self.inflight = 0
        self.used = 0.0
        self.lock = threading.Lock()

    def enter(self):
        with self.lock:
            self.inflight += 1
            self.used = self.clock()

    def leave(self):
        with self.lock:
            self.inflight = max(0, self.inflight - 1)
            self.used = self.clock()

    def reap(self, now=None, then=None):
        now = self.clock() if now is None else now
        with self.lock:
            if (self.idle > 0 and self.engine.ready and self.inflight == 0
                    and self.used > 0 and now - self.used >= self.idle):
                log.info("kokoro idle for %.0f s; exiting so CUDA context and heap return to the OS", now - self.used)
                if then is not None:
                    then()
                return True
        return False


ACTIVITY = Activity(ENGINE)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, status, body, content_type="application/json", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}") if length else {}
        except ValueError:
            return self._reply(400, b'{"error": "bad json"}')
        try:
            if self.path == "/say":
                text, voice = str(body.get("text") or ""), str(body.get("voice") or "")
                if not text.strip() or not voice:
                    return self._reply(400, b'{"error": "text and voice"}')
                ACTIVITY.enter()
                try:
                    pcm, words = ENGINE.say(text, voice, float(body.get("speed") or 1.0))
                finally:
                    ACTIVITY.leave()
                words = json.dumps([[w, round(a, 3), round(b, 3)] for w, a, b in words], ensure_ascii=True)
                return self._reply(200, pcm, "audio/L16; rate=24000", [("X-Words", words)])
            if self.path == "/warm":
                ACTIVITY.enter()
                try:
                    ok = ENGINE.warm([str(v) for v in body.get("voices") or ()])
                finally:
                    ACTIVITY.leave()
                return self._reply(200 if ok else 503, json.dumps({"ok": ok}).encode())
            if self.path == "/health":
                ja = ENGINE.speaks("ja") if ENGINE.ready else kokoro.has_japanese()
                return self._reply(200, json.dumps({"ready": ENGINE.ready, "ja": ja}).encode())
        except kokoro.Unavailable as error:
            return self._reply(503, json.dumps({"error": str(error)}).encode())
        except ValueError as error:
            return self._reply(400, json.dumps({"error": str(error)}).encode())
        except Exception as error:
            log.exception("kokoro failed on %s", self.path)
            return self._reply(500, json.dumps({"error": type(error).__name__}).encode())
        return self._reply(404, b'{"error": "not found"}')


def _leave(leave):
    logging.shutdown()
    leave(0)


def reaper(activity=None, every=REAP_EVERY, leave=os._exit):
    activity = ACTIVITY if activity is None else activity
    while True:
        time.sleep(every)
        activity.reap(then=lambda: _leave(leave))


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    port = int((argv or sys.argv[1:] or [8769])[0])
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    log.info("kokoro listening on 127.0.0.1:%d (lazy load, idle %.0f s)", port, ACTIVITY.idle)
    threading.Thread(target=reaper, args=(ACTIVITY,), name="kokoro-reaper", daemon=True).start()
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
