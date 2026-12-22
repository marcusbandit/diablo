"""The ears' end of a live session (docs/live-session.md): starts voice/modules/live/live.py, hands it his words as they are heard,
and says what became of each line.

Only his own talk gets that far. A line's words wait here until his voiceprint passes what was heard of it, which is
asked again with every new word, so somebody else in the room moves nothing. Talk too short to tell passes, as it does
in speech control; the session can only do what is easy to take back."""

import json
import logging
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from ... import reflex

from ... import deskmode
from ... import state as vstate

log = logging.getLogger("ears")

REPO = Path(__file__).resolve().parents[3]
READY_S = 12.0
# A live session and its claude processes, measured at about 650 MB, in a scope of their own beside the ears.
LIVE_MEMORY = "1500M"
ANSWER_S = 5.2
LAST_S = 8.0
# The plain commands (voice/commands.py) a line may still run when nothing in the window was meant by it. Nothing in
# here sends, closes or types.
PLAIN = frozenset((
    "workspace", "focus_window", "focus_left", "focus_right", "focus_up", "focus_down", "next_tab", "previous_tab", "new_tab", "browser_tab",
    "volume_up", "volume_down", "volume_set", "mute", "unmute", "play", "pause", "next", "previous", "page_up", "page_down", "scroll_up",
    "scroll_down", "top", "bottom", "fullscreen", "find", "go_back"))
_NAME = r"(?:(?:hey|hi|ok|okay)\W+)?(?:diablo|milim)\W+"
WANTED = re.compile(
    rf"^\W*(?:{_NAME})?(?:(?:please|can you|could you|let's|lets)\W+)*(?:(?:start|begin|open|turn on|switch on|go into|enter) (?:(?:a|the|your) )?live(?: (?:session|mode|control))?|"
    rf"(?:go )live|live (?:session|mode|control))(?:\W+(?:please|now|on))*\W*$|^\W*{_NAME}(?:go )?(?:live|life|alive)(?:\W+(?:please|now|on))*\W*$", re.I)
AFTER_NAME = re.compile(r"^\W*(?:go )?(?:live|life|alive)(?:\W+(?:please|now|on))*\W*$", re.I)


def _ring_off(pid, path=None):
    """One that died could not take its ring down. Only its own: a newer session may be on by now."""
    path = path or deskmode.STATE_DIR / "live.json"
    try:
        said = json.loads(path.read_text())
        if said.get("on") and said.get("pid") == pid:
            path.write_text(json.dumps({"on": False, "ring": None, "intro": None}))
    except (OSError, ValueError, AttributeError):
        pass


def wanted(text, named=False):
    """Whether the whole line only asks for a live session: "Diablo, live". named: his name opened the line and is not
    in its words, so a bare "live" asks for it too."""
    text = " ".join(str(text or "").split())
    return bool(WANTED.match(text) or named and AFTER_NAME.match(text))


class Voice:
    """Whether one line is his, judged on what was heard of it so far, on a thread of its own."""

    def __init__(self, line, check, send):
        self.line, self.check, self.send = line, check, send
        self.lock = threading.Lock()
        self.audio, self.text, self.his, self.busy, self.told = [], "", False, False, ""

    def hear(self, block):
        with self.lock:
            self.audio.append(block)

    def words(self, text):
        with self.lock:
            self.text = text
            if self.his:
                self._tell()
                return
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self._judge, name="live-voice", daemon=True).start()

    def _tell(self):
        if self.text != self.told:
            self.told = self.text
            self.send(self.line, self.text)

    def _judge(self):
        while True:
            with self.lock:
                heard, text = np.concatenate(self.audio) if self.audio else np.zeros(0, np.float32), self.text
            try:
                ok, score = self.check(heard)
            except Exception as error:
                log.warning("live: the voice check failed: %s", error)
                ok, score = False, None
            with self.lock:
                self.his = bool(ok and score is not None)
                if ok:
                    self._tell()
                if self.his or self.text == text:
                    self.busy = False
                    return


class Desk:
    """One session: the process, the words into it and the answers out of it."""

    def __init__(self, check, command=None, env=None, open_mic=True):
        self.check, self.ended, self.proc = check, None, None
        default_cmd = [reflex.python(), "-P", "-m", "voice.modules.live.live", "run"] + (["--open-mic"] if open_mic else [])
        self.command = command or default_cmd
        self.env = env
        self.ready = threading.Event()
        self.answers, self.voices = {}, {}
        self.audio_triggers = set()
        self.lock = threading.Condition()
        self.todo = queue.Queue()
        self.threads = []

    def start(self):
        """Starts the program. It is ready a moment later; words that come before wait in its pipe."""
        env = {**os.environ, "PYTHONPATH": str(REPO), **(self.env or {})}
        try:
            self.proc = subprocess.Popen(vstate.own_scope(self.command, "diablo-live", LIVE_MEMORY), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         text=True, env=env, cwd=str(REPO), bufsize=1)
        except OSError as error:
            log.warning("live: it did not start: %s", error)
            self.ended = "it did not start"
            return False
        threading.Thread(target=self._read, name="live-read", daemon=True).start()
        return True

    def _read(self):
        for line in self.proc.stdout:
            try:
                said = json.loads(line)
            except ValueError:
                continue
            if said.get("ready"):
                self.ready.set()
            if isinstance(said.get("audio_triggers"), list):
                with self.lock:
                    self.audio_triggers = {str(t) for t in said["audio_triggers"] if t}
            if said.get("line"):
                with self.lock:
                    self.answers[said["line"]] = said
                    self.lock.notify_all()
            if said.get("ended"):
                self._over(str(said["ended"]))
        self._over("it broke off")

    def _over(self, why):
        with self.lock:
            self.ended = self.ended or why
            self.lock.notify_all()
        self.ready.set()

    def running(self):
        return self.ended is None

    def _send(self, body):
        try:
            self.proc.stdin.write(json.dumps(body) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError, AttributeError):
            self._over("it broke off")

    # His words, from voice/livewords.py.

    def voice(self, line):
        return self.voices.setdefault(line, Voice(line, self.check, lambda line, text: self._send({"line": line, "text": text})))

    def hear(self, line, block):
        self.voice(line).hear(block)

    def words(self, line, text):
        self.voice(line).words(text)

    def over(self, line, text, timeout=ANSWER_S):
        """The line is over and was his: text is its full transcription. What became of it, {} when nothing was said in time."""
        self.voices.pop(line, None)
        self._send({"line": line, "text": text, "over": True})
        with self.lock:
            self.lock.wait_for(lambda: line in self.answers or self.ended, timeout=timeout)
            return self.answers.pop(line, {})

    def drop(self, line):
        self.voices.pop(line, None)
        self._send({"drop": line})

    def trigger(self, kind):
        if self.running():
            self._send({"event": "audio_trigger", "kind": str(kind)})

    def run(self, job, *args):
        """Deals with a finished line beside the next one."""
        self.threads = [t for t in self.threads if t.is_alive()] + [threading.Thread(target=job, args=args, name="live-line", daemon=True)]
        self.threads[-1].start()

    def settle(self, seconds=LAST_S):
        """Waits for the lines that are still being read, so what he said last is not lost with the session."""
        until = time.monotonic() + seconds
        for thread in self.threads:
            thread.join(max(0.0, until - time.monotonic()))

    def stop(self, why):
        if self.running():
            self._send({"stop": why})
        if self.proc is not None:
            try:
                self.proc.stdin.close()
            except (OSError, ValueError):
                pass
            threading.Thread(target=self._reap, name="live-reap", daemon=True).start()

    def _reap(self):
        """It writes its log on the way out, which asks the plan's numbers; after that it has to be gone."""
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        _ring_off(self.proc.pid)


def wait_ready(desk, seconds=READY_S, clock=time.monotonic):
    until = clock() + seconds
    while desk.running() and not desk.ready.is_set() and clock() < until:
        desk.ready.wait(0.1)
    return desk.running()


class LazyDesk:
    """Starts a live session mid-utterance on an ordinary woken turn the instant partials look like a computer order."""

    def __init__(self, factory, trigger=deskmode.is_action_order):
        self.factory = factory
        self.trigger = trigger
        self.lock = threading.Lock()
        self.desk = None
        self.active = False
        self.closed = False
        self.buffered = {}

    def hear(self, line, block):
        with self.lock:
            if self.closed:
                return
            if self.desk is not None:
                desk = self.desk
            else:
                self.buffered.setdefault(line, []).append(block)
                return
        desk.hear(line, block)

    def words(self, line, text):
        with self.lock:
            if self.closed:
                return
            desk = self.desk
            if desk is None:
                if not self.trigger(text):
                    return
                desk = self.factory()
                if desk is None or not desk.start():
                    self.closed = True
                    return
                self.desk = desk
                self.active = True
                blocks = self.buffered.pop(line, [])
            else:
                blocks = ()
        for block in blocks:
            desk.hear(line, block)
        desk.words(line, text)

    def over(self, line, text):
        with self.lock:
            self.closed = True
            desk = self.desk
            self.buffered.clear()
        if desk is None:
            return {}
        try:
            try:
                return desk.over(line, text, timeout=max(ANSWER_S, 15.0))
            except TypeError:
                return desk.over(line, text)
        finally:
            desk.stop("turn finished")

    def drop(self, line):
        with self.lock:
            self.closed = True
            desk = self.desk
            self.buffered.clear()
        if desk is not None:
            desk.drop(line)
            desk.stop("turn dropped")
