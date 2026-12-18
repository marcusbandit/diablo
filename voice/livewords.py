"""His words on every screen while he is still saying them.

record() hands each block of a turn to a LiveWords, which has it written down by diablo-livewords
(voice/livewords_server.py) and sends the words so far to the hub (hub/livewords.py). It is for the eye
only and stands beside the real transcription: everything here runs on threads of its own, a block is
never waited for, and any failure just means no live words.

A LiveWords ends in one of two ways. hand_over() gives its id to the chat request, whose full
transcription then takes the words' place on every screen. drop() says no request came of it: the words stay
where they are and the hub keeps them, since he did say them, unless it was noise. A line that did something on the
desktop (keep) is kept as well when no screen showed it, as in speech control, so History holds all of them."""

import difflib
import json
import logging
import os
import queue
import re
import socket
import threading
import time
import uuid
from pathlib import Path

import numpy as np

from hub import personas
from voice import deskmode, hubclient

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
WHOLE_S = 6.0
FRESH = 4
_LETTER = "\u3005-\u3007\u3040-\u30ff\u3400-\u9fff\uff66-\uff9f"
_PIECE = re.compile(f"(\\s*)([{_LETTER}][^\\w\\s]*|(?:(?![{_LETTER}])\\S)+)")
_MARKS = re.compile(r"[^\w]+")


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


def _tokens(text):
    """The text in the pieces it may change by: English words with what is written on to them, Japanese by the
    letter, each with whether a space stands before it."""
    return [(found[2], bool(found[1])) for found in _PIECE.finditer(str(text or ""))]


def _key(token):
    return _MARKS.sub("", token[0]).lower() or token[0]


def _holds(tokens, some):
    return not some or any(tokens[at:at + len(some)] == some for at in range(len(tokens) - len(some) + 1))


def settled(shown, before, reading):
    """The words to show once a reading of everything so far is in. before is the reading before it. The last FRESH
    pieces and what comes after them follow the reading at once, since the end of a line is only half heard. An
    earlier word changes when two readings in a row have it the same way, with the same words around it, so one that
    changed its mind for a moment never shows, and a comma that comes and goes does not flicker."""
    old, new, last = _tokens(shown), _tokens(reading), _tokens(before)
    if not new:
        return shown
    keys, fresh, confirmed = [_key(token) for token in new], len(old) - FRESH, [_key(token) for token in last]
    written = {token[0] for token in last}
    out, follows = [], True
    for what, a, b, c, d in difflib.SequenceMatcher(None, [_key(token) for token in old], keys, autojunk=False).get_opcodes():
        if what == "equal":
            out += [(one[0] if one[0] == other[0] or a + at < fresh and other[0] not in written else other[0],
                     other[1] if at or follows else one[1])
                    for at, (one, other) in enumerate(zip(old[a:b], new[c:d]))]
        elif b > fresh or _holds(confirmed, keys[max(0, c - 1):d + 1]):
            out += new[c:d]
        else:
            out += old[a:b]
            follows = a == b
            continue
        follows = True
    return "".join((" " if space and at else "") + piece for at, (piece, space) in enumerate(out))


def connect():
    link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    link.settimeout(2)
    link.connect(str(socket_path()))
    return link


def warm(language=None, connect=connect):
    """Pokes diablo-livewords in the background so its model loads while the user starts speaking."""
    def go():
        try:
            with connect() as link:
                link.settimeout(1.0)
                payload = {"warm": True}
                if language:
                    payload["language"] = language
                link.sendall(json.dumps(payload).encode() + b"\n")
        except OSError:
            pass

    thread = threading.Thread(target=go, name="livewords-warm", daemon=True)
    thread.start()
    return thread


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
    into it, japanese that a Japanese answer was asked for, and said is then what he heard last. shows(text), when
    given, says whether words may be shown at all yet."""

    def __init__(self, cfg, persona="diablo", section="diablo", coach=False, japanese=False, shows=None,
                 connect=connect, send=None, said=""):
        self.id = f"ears-{uuid.uuid4()}"
        self.cfg, self.persona, self.section = cfg, persona, section
        self.asks = {"language": COACH if coach else LANGUAGE}
        if japanese:
            self.asks = {"language": JAPANESE, "without_coach": "ja"}
        if coach or japanese:
            self.asks["said"] = str(said or "")
        self.shows = shows
        self.caught = None
        self._connect, self._send = connect, send or hubclient.live_words
        self._blocks = queue.Queue(QUEUED)
        self._lead, self._lead_n = [], 0
        self._new = threading.Condition()
        self._text, self._spoke, self._over, self._sent = "", False, False, False
        self._started, self._link, self._behind, self._handed = False, None, False, False
        self.keep = False
        self.outcome = ""
        self.desk = None

    def feed(self, block, speech=True, spoke=True):
        """A block of the turn, from the mic loop. Nothing is written down before there is speech in it,
        and nothing is sent before `spoke`, when record() itself takes it for talk. caught, a caught.Line, keeps
        every block whatever becomes of the words."""
        if self.caught is not None:
            self.caught.feed(block, spoke)
        if self.desk is not None and not self._over:
            self.desk.hear(self.id, block)
        if self._over or self._behind:
            return
        if spoke and not self._spoke:
            with self._new:
                self._spoke = True
                ready_text = self._text
                self._new.notify_all()
            if ready_text and self.desk is not None and not self._over:
                self.desk.words(self.id, ready_text)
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
            self._behind = True

    def hand_over(self):
        """The chat request goes out now, under this id; its text replaces the words."""
        self._handed = True
        self._end()
        return self.id

    def drop(self, text="", noise=False):
        """The turn came to nothing. What he said is kept by the hub, as text when there is a full transcription of it,
        and only noise goes away. Nothing happens once the words are handed over."""
        ours = self._end()
        if not self._handed and self.caught is not None:
            # Also when the words themselves ended early, with the service away.
            self.caught.done()
        if noise:
            deskmode.unsay(self.id)
        if ours and (self._sent or self.keep and not noise and (str(text or "").strip() or self._text)):
            threading.Thread(target=self._leave, args=(str(text or "").strip() or self._text, noise), name="livewords-drop", daemon=True).start()

    def _end(self):
        with self._new:
            first, self._over = not self._over, True
            self._new.notify_all()
        try:
            self._blocks.put_nowait(None)
        except queue.Full:
            pass
        return first

    def _leave(self, text, noise):
        for wait in (0, RETRY_S, RETRY_S * 2):
            time.sleep(wait)
            try:
                if self.outcome:
                    try:
                        self._send(self.cfg, self.id, text, persona=self._said_to(text), section=self.section, over=True, noise=noise, outcome=self.outcome)
                    except TypeError:
                        self._send(self.cfg, self.id, text, persona=self._said_to(text), section=self.section, over=True, noise=noise)
                else:
                    self._send(self.cfg, self.id, text, persona=self._said_to(text), section=self.section, over=True, noise=noise)
                return
            except Exception as error:
                log.debug("the hub has not kept the words yet: %s", error)

    def _listen(self):
        try:
            link = self._link = self._connect()
        except OSError as error:
            log.debug("no live words: %s", error)
            self._over = True
            return
        threading.Thread(target=self._read, args=(link,), name="livewords-read", daemon=True).start()
        threading.Thread(target=self._tell, name="livewords-tell", daemon=True).start()
        if self.section != "practice":
            threading.Thread(target=self._field, name="livewords-field", daemon=True).start()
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
                    if self.caught is not None:
                        self.caught.words(self._text)
                    if self.desk is not None and self._spoke and not self._over:
                        self.desk.words(self.id, self._text)
        except (OSError, ValueError, AttributeError):
            pass

    def _field(self):
        """Writes the newest words into the input field on his own desk (voice/deskmode.py), which takes them while
        he works the computer by voice. They go there from here, not by way of the hub, so they are there at once."""
        told, began = "", time.monotonic()
        while time.monotonic() - began <= MAX_S:
            with self._new:
                self._new.wait_for(lambda: self._over or self._spoke and self._text and self._text != told, timeout=BEAT_S)
                if self._over:
                    break
                text = self._text
            if text and text != told and self._spoke:
                deskmode.words(self.id, text, self._said_to(text))
                told = text
                time.sleep(LEAST_S / 2)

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
