"""The head start: a line goes to the hub while the ears still wait to be sure he is done.

The waits that decide he has finished (voice/endturn.py) are 1 to 7 seconds of quiet, and none of them gets
shorter. What gets shorter is what comes after. Once the words so far leave nothing open, the line is sent
as "tentative": the hub thinks and writes and changes nothing, the first sentence it writes is made into
sound, and nothing of it is shown or heard. When the quiet has lasted long enough the ears say keep, and the
answer goes on from where it is. When he goes on talking they say drop, at once, and the next pause may try
again, MOST times a line.

A hub that does not say `"tentative": true` on /v1/health is never sent one. A line that was not kept, for
whatever reason, goes out the ordinary way, so a head start can fail and cost nothing but its own work. When keep
got no answer the hub may be answering already: the line goes out under the same client id, which it runs once.

ears.head_start 0 turns it off.
"""

import json
import logging
import queue
import socket
import threading
import time

import httpx

from hub import sentences

from . import tls

log = logging.getLogger("diablo.headstart")

MOST = 2
SETTLE_S = 3.0
DROPPED_S = 1.0
READ_S = 960
"""A streamed answer can be quiet between its first line and its end for as long as a hub turn may run (hub/brains.py
TURN_SECONDS), plus a margin."""
_client = {}
_client_lock = threading.Lock()


def on(cfg):
    return str((cfg or {}).get("ears.head_start", "1")).strip().lower() not in ("0", "false", "off", "no")


def client():
    """One kept-alive client for the head starts and what settles them."""
    with _client_lock:
        if "client" not in _client:
            _client["client"] = httpx.Client(verify=tls.context(), limits=httpx.Limits(max_keepalive_connections=3,
                                                                                       keepalive_expiry=60))
        return _client["client"]


def _headers(cfg):
    return {"X-Diablo-Token": cfg.get("hub_token", "")}


def _url(cfg, path):
    return f"{str(cfg.get('hub_url') or '').rstrip('/')}{path}"


def allowed(cfg):
    """Whether the hub takes a tentative line, asked at every wake. Opens the connection too."""
    try:
        response = client().get(_url(cfg, "/v1/health"), headers=_headers(cfg), timeout=5)
        response.raise_for_status()
        return response.json().get("tentative") is True
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


class Head:
    """One tentative line. body() gives the chat request, made on the thread that sends it. voice(item, persona,
    spec) is called with the first thing the hub writes that is to be said, and gives what let_go(it) takes."""

    def __init__(self, cfg, text, client_id, body, voice=None, let_go=None):
        self.cfg, self.text, self.client_id = cfg, text, client_id
        self._body, self._voice, self._let_go = body, voice, let_go
        self.began = time.monotonic()
        self.said_at = None
        self.failed = None
        self.settled = threading.Event()
        self._ahead = None
        self._persona = self._spec = None
        self._lines = queue.Queue()
        self._lock = threading.Lock()
        self._over = False
        self._response = None
        threading.Thread(target=self._run, daemon=True, name="head-start").start()

    @property
    def alive(self):
        return not self._over and self.failed is None

    def _run(self):
        try:
            body = {**self._body(), "stream": True, "tentative": True}
            if self._over:
                return
            with client().stream("POST", _url(self.cfg, "/v1/chat"), headers=_headers(self.cfg), json=body,
                                 timeout=httpx.Timeout(600, read=READ_S)) as response:
                self._response = response
                if self._over:
                    return
                response.raise_for_status()
                if "ndjson" not in response.headers.get("content-type", ""):
                    raise ValueError("the hub did not stream a tentative line")
                for line in response.iter_lines():
                    if line.strip():
                        self._heard(line)
        except Exception as error:
            if not self._over:
                log.info("a head start came to nothing (%s)", type(error).__name__)
            self.failed = error
        finally:
            self._lines.put(None)

    def _heard(self, line):
        item = json.loads(line)
        if isinstance(item, dict):
            if "persona" in item:
                self._persona, self._spec = item["persona"], item.get("voice") or self._spec
            elif "voice" in item:
                self._spec = item["voice"]
            elif "say" in item and self.said_at is None and str(item["say"] or "").strip():
                self.said_at = time.monotonic()
                if self._voice is not None and not self._over:
                    self._ahead = self._voice(item, self._persona, self._spec)
                    if self._over:
                        self._quiet()
        self._lines.put(line)

    def fits(self, text):
        return sentences.key(text) == sentences.key(self.text)

    def _settle(self, keep, **more):
        response = client().post(_url(self.cfg, "/v1/chat/settle"), headers=_headers(self.cfg),
                                 json={"client_id": self.client_id, "keep": keep, **more}, timeout=SETTLE_S)
        response.raise_for_status()
        return str(response.json().get("state") or "")

    def keep(self, text, speech_end_ms_ago=None, voice=""):
        """He is done and this is the line: True when the answer goes on as an ordinary turn (lines()). False when
        it has to be sent the ordinary way. None when the hub gave no answer, asked twice: it may have kept it and be
        answering, so the line is sent the ordinary way under the same client id, and lines() or leave() come after."""
        with self._lock:
            if self._over:
                return False
            if self.failed is not None or not self.fits(text):
                self._drop()
                return False
            state = self._keep({"text": text, **({"voice": voice} if voice else {}), **({"speech_end_ms_ago": int(speech_end_ms_ago)}
                                                 if speech_end_ms_ago is not None else {})})
            if state is None:
                self.settled.set()
                return None
            if state is False:
                self._drop()
                return False
            if state != "kept":
                log.info("the hub let the head start go (%s)", state or "no answer")
                self._over = True
                self.settled.set()
                self._quiet()
                return False
            self.settled.set()
            return True

    def _keep(self, more):
        """The hub's word on it. The answer may be lost where the question was not, so it is asked once more: False when
        the hub refused it, None when both answers were lost."""
        for left in (1, 0):
            try:
                return self._settle(True, **more)
            except (httpx.HTTPError, ValueError, AttributeError) as error:
                log.warning("no answer to keeping a head start (%s)%s", type(error).__name__, ", asking again" if left else "")
                if isinstance(error, httpx.HTTPStatusError) and error.response.status_code < 500:
                    return False
        return None

    def leave(self):
        """The answer came another way. The hub is told nothing, since this line may be the one it answered, and the
        sound made ahead stays, since the answer may well begin with those words."""
        self._over = True
        self._hang_up()

    def drop(self):
        """He is not done, or the line was not one for the hub: nothing of it is left anywhere."""
        with self._lock:
            if not self._over and not self.settled.is_set():
                self._drop()

    def _drop(self):
        self._over = True

        def tell():
            try:
                if self._settle(False) != "dropped":
                    self._hang_up()
            except (httpx.HTTPError, ValueError, AttributeError) as error:
                log.debug("a head start could not be dropped (%s), its connection is closed", type(error).__name__)
                self._hang_up()
            finally:
                self.settled.set()

        threading.Thread(target=tell, daemon=True, name="head-drop").start()
        self._quiet()

    def _hang_up(self):
        """The socket is shut first: closing it under the thread that reads it tells the hub nothing until the next line comes."""
        response = self._response
        if response is not None:
            try:
                stream = response.extensions.get("network_stream")
                sock = stream.get_extra_info("socket") if stream is not None else None
                if sock is not None:
                    sock.shutdown(socket.SHUT_RDWR)
                response.close()
            except Exception:
                log.debug("closing a head start failed", exc_info=True)

    def _quiet(self):
        ahead, self._ahead = self._ahead, None
        if ahead is not None and self._let_go is not None:
            self._let_go(ahead)

    def lines(self):
        """The hub's lines from the first one on, those that are in and those still coming. The brain's start asks
        for no beat when there is already something to say."""
        while True:
            line = self._lines.get()
            if line is None:
                if self.failed is not None:
                    raise self.failed if isinstance(self.failed, (httpx.HTTPError, ValueError)) else ValueError(str(self.failed))
                return
            if self.said_at is not None and '"brain"' in line:
                item = json.loads(line)
                if "brain" in item:
                    line = json.dumps({**item, "beat": False})
            yield line


class Tries:
    """The head starts of one line. start(text) sends it and gives a Head, or None when the line is not one for
    the hub. may() is whether the hub takes them, None while that is not known yet."""

    def __init__(self, start, may, most=MOST):
        self._start, self._may, self._left = start, may, most
        self.head = None

    def begin(self, text):
        """The words so far leave nothing open. True once that is dealt with, False to be asked again in a moment."""
        may = self._may()
        if may is None:
            return False
        if self.head is not None and self.head.alive and self.head.fits(text):
            return True
        self.off()
        if not may or self._left <= 0:
            return True
        if self.head is not None and not self.head.settled.is_set():
            return False
        try:
            head = self._start(text)
        except Exception:
            log.exception("a head start did not begin")
            head = None
        if head is not None:
            self._left -= 1
            self.head = head
        return True

    def off(self):
        """He goes on talking, or the turn went another way."""
        if self.head is not None:
            self.head.drop()

    def take(self, text):
        """The head start for the line he said, or None. One for other words is let go, and the hub has heard so
        before the line goes out the ordinary way."""
        head = self.head
        if head is None:
            return None
        if head.alive and head.fits(text):
            self.head = None
            return head
        head.drop()
        head.settled.wait(DROPPED_S)
        return None
