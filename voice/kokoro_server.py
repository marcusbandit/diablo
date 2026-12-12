"""diablo-kokoro: Kokoro-82M on 127.0.0.1:8769, the ears' local voice in a process of its own.

It holds about 2 GB with torch and the readers loaded, so it runs under its own memory cap
(deploy/diablo-kokoro.service) and a crash or an OOM here costs one line in Piper's voice,
never the ears. The model loads once at start and stays.

    POST /say     {"text", "voice", "speed"}  16 bit mono PCM at 24 kHz; X-Words holds
                                              [[word, start, end], ...] in seconds
    POST /warm    {"voices": [...]}           loads those voices and says a word in each
    POST /health  {}                          {"ready", "ja"}
"""

import json
import logging
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from voice import kokoro

log = logging.getLogger("diablo.kokoro")
ENGINE = kokoro.Engine()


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
                pcm, words = ENGINE.say(text, voice, float(body.get("speed") or 1.0))
                words = json.dumps([[w, round(a, 3), round(b, 3)] for w, a, b in words], ensure_ascii=True)
                return self._reply(200, pcm, "audio/L16; rate=24000", [("X-Words", words)])
            if self.path == "/warm":
                ok = ENGINE.warm([str(v) for v in body.get("voices") or ()])
                return self._reply(200 if ok else 503, json.dumps({"ok": ok}).encode())
            if self.path == "/health":
                return self._reply(200, json.dumps({"ready": ENGINE.ready, "ja": ENGINE.speaks("ja")}).encode())
        except kokoro.Unavailable as error:
            return self._reply(503, json.dumps({"error": str(error)}).encode())
        except ValueError as error:
            return self._reply(400, json.dumps({"error": str(error)}).encode())
        except Exception as error:
            log.exception("kokoro failed on %s", self.path)
            return self._reply(500, json.dumps({"error": type(error).__name__}).encode())
        return self._reply(404, b'{"error": "not found"}')


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    port = int((argv or sys.argv[1:] or [8769])[0])
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    log.info("kokoro listening on 127.0.0.1:%d", port)

    def warm():
        if not ENGINE.warm(("bm_george", "af_heart", "jm_kumo", "jf_alpha")):
            log.error("kokoro could not load; exiting so systemd starts it again")
            server.shutdown()

    threading.Thread(target=warm, name="kokoro-warm", daemon=True).start()
    server.serve_forever()
    return 1


if __name__ == "__main__":
    sys.exit(main())
