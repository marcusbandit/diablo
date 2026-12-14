"""His words on every screen while he is still saying them.

record() hands each block of a turn to a LiveWords, which has it written down by diablo-livewords
(voice/livewords_server.py) and sends the words so far to the hub (hub/livewords.py). It is for the eye
only and stands beside the real transcription: everything here runs on threads of its own, a block is
never waited for, and any failure just means no live words.

A LiveWords ends in one of two ways. hand_over() gives its id to the chat request, whose full
transcription then takes the words' place on every screen; drop() takes them down."""

import json
import logging
import os
import queue
import socket
import threading
import time
import uuid
from pathlib import Path

import numpy as np

from hub import personas
from voice import hubclient

log = logging.getLogger("ears")

RATE = 16000
LEAD_S = 1.0
BEAT_S = 2.0
LEAST_S = 0.08
RETRY_S = 0.5
MAX_S = 240.0
QUEUED = 400
LANGUAGE = "auto"
COACH = "coach"
JAPANESE = "japanese"
WHOLE_S = 1.5


def socket_path():
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "diablo-livewords.sock"


def model_dir():
    home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(os.environ.get("DIABLO_LIVEWORDS_MODEL") or Path(home) / "diablo" / "livewords-model")


def japanese_model_dir():
    home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(os.environ.get("DIABLO_LIVEWORDS_JAPANESE_MODEL") or Path(home) / "diablo" / "livewords-japanese-model")


def coach_model_dir():
    home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(os.environ.get("DIABLO_LIVEWORDS_COACH_MODEL") or Path(home) / "diablo" / "livewords-coach-model")


def grown(shown, text):
    """The words to show next. What is shown stays as it is: a reading that changed its mind about
    earlier words only adds what comes after them."""
    if text.startswith(shown):
        return text
    if " " in shown.strip() or " " in text.strip():
        more = text.split()[len(shown.split()):]
        return " ".join([shown, *more]) if more else shown
    return shown + text[len(shown):]


def connect():
    link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    link.settimeout(2)
    link.connect(str(socket_path()))
    return link


def read_japanese(audio, connect=connect, expect=()):
    """What diablo-livewords hears in a finished clip told it is Japanese, as {text, second, told}: text of its
    first reader, "" when there is no speech, second of the reader for short words, and told of that one
    when it is told the words of expect. None when it cannot say. A service from before it could reads the clip as any
    other and marks no line "whole", which is no answer."""
    try:
        with connect() as link:
            link.settimeout(WHOLE_S)
            link.sendall(json.dumps({"language": JAPANESE, "whole": True, "expect": list(expect)[:4]}).encode() + b"\n")
            link.sendall((np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes())
            link.shutdown(socket.SHUT_WR)
            data = b""
            while more := link.recv(65536):
                data += more
        reply = json.loads(data.splitlines()[-1])
        return {key: str(reply.get(key) or "") for key in ("text", "second", "told")} if reply.get("whole") else None
    except (OSError, ValueError, IndexError, AttributeError):
        return None


class LiveWords:
    """The words of one utterance as he says it. coach says coach mode is on, so he may mix Japanese
    into it, and japanese that a Japanese answer was asked for. shows(text), when given, says whether
    words may be shown at all yet."""

    def __init__(self, cfg, persona="diablo", section="diablo", coach=False, japanese=False, shows=None,
                 connect=connect, send=None):
        self.id = f"ears-{uuid.uuid4()}"
        self.cfg, self.persona, self.section = cfg, persona, section
        self.asks = {"language": COACH if coach else LANGUAGE}
        if japanese:
            self.asks = {"language": JAPANESE, "without_coach": "ja"}
        self.shows = shows
        self._connect, self._send = connect, send or hubclient.live_words
        self._blocks = queue.Queue(QUEUED)
        self._lead, self._lead_n = [], 0
        self._new = threading.Condition()
        self._text, self._spoke, self._over, self._sent = "", False, False, False
        self._started, self._link = False, None

    def feed(self, block, speech=True, spoke=True):
        """A block of the turn, from the mic loop. Nothing is written down before there is speech in it,
        and nothing is sent before `spoke`, when record() itself takes it for talk."""
        if self._over:
            return
        if spoke and not self._spoke:
            with self._new:
                self._spoke = True
                self._new.notify_all()
        if not self._started:
            self._lead.append(block)
            self._lead_n += len(block)
            while len(self._lead) > 1 and self._lead_n - len(self._lead[0]) >= LEAD_S * RATE:
                self._lead_n -= len(self._lead.pop(0))
            if not speech:
                return
            self._started = True
            block, self._lead = np.concatenate(self._lead), []
            threading.Thread(target=self._listen, name="livewords", daemon=True).start()
        try:
            self._blocks.put_nowait(block)
        except queue.Full:
            self.drop()

    def hand_over(self):
        """The chat request goes out now, under this id; its text replaces the words."""
        self._end()
        return self.id

    def drop(self):
        """The turn came to nothing: the words go away. Nothing happens once they are handed over."""
        if self._end() and self._sent:
            threading.Thread(target=self._take_down, name="livewords-drop", daemon=True).start()

    def _end(self):
        with self._new:
            first, self._over = not self._over, True
            self._new.notify_all()
        try:
            self._blocks.put_nowait(None)
        except queue.Full:
            pass
        return first

    def _take_down(self):
        for wait in (0, RETRY_S, RETRY_S * 2):
            time.sleep(wait)
            try:
                self._send(self.cfg, self.id, over=True)
                return
            except Exception as error:
                log.debug("live words not taken down yet: %s", error)

    def _listen(self):
        try:
            link = self._link = self._connect()
        except OSError as error:
            log.debug("no live words: %s", error)
            self._over = True
            return
        threading.Thread(target=self._read, args=(link,), name="livewords-read", daemon=True).start()
        threading.Thread(target=self._tell, name="livewords-tell", daemon=True).start()
        try:
            link.sendall(json.dumps(self.asks).encode() + b"\n")
            while not self._over:
                block = self._blocks.get()
                if block is None:
                    break
                link.sendall((np.clip(block, -1.0, 1.0) * 32767).astype("<i2").tobytes())
        except OSError as error:
            log.debug("live words stopped: %s", error)
        finally:
            try:
                link.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            link.close()

    def _read(self, link):
        held = b""
        try:
            link.settimeout(None)
            while data := link.recv(65536):
                *lines, held = (held + data).split(b"\n")
                for line in lines:
                    reading = json.loads(line)
                    text = str(reading.get("text") or "")
                    with self._new:
                        self._text = text if reading.get("revise") else grown(self._text, text)
                        self._new.notify_all()
        except (OSError, ValueError, AttributeError):
            pass

    def _tell(self):
        """Sends the newest words, one request at a time, and says they still stand while he pauses."""
        told, seq, began, at = "", 0, time.monotonic(), 0.0
        while True:
            with self._new:
                self._new.wait_for(lambda: self._over or self._ready(told), timeout=BEAT_S)
                if self._over or time.monotonic() - began > MAX_S:
                    break
                text = self._text if self._ready(told) else told
                if not text:
                    continue
                self._sent = True
            seq += 1
            try:
                taken = self._send(self.cfg, self.id, text, seq, self._said_to(text), self.section)
                told = text
            except Exception as error:
                log.debug("live words not sent: %s", error)
                time.sleep(RETRY_S)
                continue
            if not taken:
                break
            time.sleep(LEAST_S)

    def _said_to(self, text):
        """Who the words are for: the one he calls by name, as the request's own words decide it."""
        return self.persona if self.section == "practice" else personas.named(text) or self.persona

    def _ready(self, told):
        return bool(self._spoke and self._text and self._text != told and (self.shows is None or self.shows(self._text)))
