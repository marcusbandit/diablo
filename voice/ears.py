"""Diablo's ears: say his name, hear a chime, talk, hear a second chime, he answers.

Two names wake them: "Diablo", and "Milim", the everyday voice of the same assistant. The turn
goes to whichever name was said, and the answer is spoken in that persona's voice.

One wake gives one turn. He sleeps on the wake word model (voice/wake.py), and when it
fires and the voice is Marcus's, he plays the listening chime and records until Marcus
has been quiet long enough (voice/endturn.py). The done chime says he stopped listening. The words
go to the hub's POST /v1/chat, the same brain and the same conversation as the desktop
app, and the reply is spoken. Then he sleeps until the next "Diablo".

    python -m voice.ears            the service (diablo-ears.service runs this at login)

The setup and the live meter are on the Voice page of the desktop app, served from here
by voice/ears_api.py on 127.0.0.1:8758. State for faces: ~/.local/state/diablo/ears.json,
one of asleep, waking, listening, thinking, speaking, untrained, training, off.
"""

import atexit
import collections
import contextlib
import functools
import itertools
import json
import logging
import os
import queue
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import httpx
import numpy as np

from . import burst, captions, caught, chime, clips, commands, deskmode, duck, echo, tour, ears_api, endturn, feedback, floor, goeson, headstart, hubaway, hubclient, jevfast, kokoro, modules, mouth, ownsound, ownvoice, panel, phrases, platform, playback, practice, presence, quick, recordings, speakers, stt, surroundings, textonly, timeline, tls, voiceid, wake, window
from . import spoken as kept
from . import livewords, visuals, whole
from . import state as vstate
from hub import cues, feelings, fishaudio, owner, personas, sentences, voices
from hub import visuals as hubvisuals
from .dictation import NAME as DIABLO_SAID
from .config import load_config
from .platform import standing

clap, livedesk, nearmiss = modules.Later("modules.live.clap"), modules.Later("modules.live.livedesk"), modules.Later("modules.nearmiss.nearmiss")
talkover = modules.Later("modules.talkover.talkover")
teach = modules.Later("modules.talkover.teach")

# Either name as Whisper spells it: Diablo's spellings, and Milim's (Melim, Mellim, Milym...).
SAID_NAME = re.compile(f"(?:{DIABLO_SAID.pattern})|(?:{personas.SAID[personas.MILIM].pattern})", re.I)
NAME_WORDS = r"(?:diablo|m(?:i|ee|e|y)l{1,2}(?:i|y|ee)m{1,2})"

log = logging.getLogger("diablo.ears")

STATE_DIR = Path.home() / ".local/state/diablo"
STATE_FILE = STATE_DIR / "ears.json"
OFF_FILE = STATE_DIR / "ears.off"
NOTIFIED = STATE_DIR / "ears-untrained-notified"
TMP = Path("/tmp/opencode")

NO_SPEECH_S = 6.0
# The voice loop: each listen waits this long for talk before it starts over, a line is cut
# at LOOP_TURN_MAX_S so music that slips past the voice check cannot hold the mic, and the
# loop ends by itself after ears.loop_idle_s with nothing said.
LOOP_LISTEN_S = 30.0
LOOP_TURN_MAX_S = 90
LOOP_IDLE_S = 300.0
LOOP, LIVE_SESSION, STOP, CUT = "loop", "live", "stop", "cut"
# An answer not back within this long is left thinking in the background, and the ears go
# back to listening for his name: he can ask the next thing while Diablo still works.
INLINE_WAIT_S = 1.5
# Speech control waits up to LOOP_LISTEN_S for his next line. An answer that lands meanwhile
# used to wait for that line and then come out as if it answered it: the centering replies
# kept playing after each new order (2026-11-13). The wait now ends once he has been quiet
# this long and an answer is ready.
INTERRUPT_QUIET_S = 0.5
# A piece this likely to be speech already holds a ready answer back: the first syllable of his
# next line often scores under SPEECH_PROB.
ONSET_PROB = 0.3
TURN_READ_S = headstart.READ_S
# How often a line that had a head start is asked for again while the hub works on it, and how many
# lost connections that survives.
AGAIN_S = 1.0
AGAIN_MOST = 3
# Streamed sentences are spoken as one reply while the next keeps coming within this long. A tool
# starting ends the reply once the lines in hand are said: the ears never sit in speaking while
# the work runs, and what the turn says after it comes as its own reply (2026-11-22, #114).
FOLLOW_S = 8.0
# "That's all", "dismiss", "thanks, Diablo", "go away": he is done talking. Said after an answer,
# or straight after the name, it closes the conversation here, with no brain turn: a short
# goodbye, his reply cards gone, and no follow-up window.
DISMISS_PHRASE = (
    r"(?:(?:ok(?:ay)?|alright|right|no|nah)\W+)?"
    r"(?:dismiss(?:ed)?|go away|you can go|leave it|shut up|be quiet|quiet|hush|silence|stop talking|that will do|"
    r"never ?mind|forget it|die|drop dead|be ?gone|begone|get lost|piss off|fuck off|"
    r"that'?s enough|that'?s all|that is all|that'?ll be all|that will be all|that'?s it|that is it|i'?m done|"
    r"we'?re done|i'?m good|nothing else|no more|thanks?|thank you|cheers|bye|goodbye|good night|see you|later)"
    r"(?:\W+(?:thanks?|thank you|" + NAME_WORDS + r"|sir|mate|for now|for today|then|please))*"
)
DISMISS = re.compile(r"^\W*(?:" + NAME_WORDS + r"\W+)?" + DISMISS_PHRASE + r"(?:\W+" + DISMISS_PHRASE + r")*\W*$", re.I)
# Lines that may be him sending Diablo away in other words; Jev reads each one to tell "I said go
# away" from "how would I make someone go away" before anything is done.
MAYBE_AWAY = re.compile(
    r"\b(?:dismiss(?:ed)?|go away|be ?gone|begone|disappear|vanish|get lost|leave me|shut up|stop talking|"
    r"be quiet|piss off|fuck off|bugger off|buzz off|scram|go to sleep|stand down|remove your|leave now|"
    r"kill yourself|never ?mind|forget it|drop dead|die|silence|"
    r"you can go|that'?s all|that is all|that'?s enough|that'?s it|i'?m done|we'?re done|thanks?|thank you)\b",
    re.I,
)
AWAY_QUESTION = {"away": {"type": "choice", "instructions": f"Is {owner.called()} telling Diablo, his voice assistant, to go away and leave him alone",
                          "criteria": {
                              "away": ("he tells Diablo to leave him alone now, however rude or angry: go away, be gone, "
                                       "dismiss, shut up, that's all, disappear, die, kill yourself said to Diablo"),
                              "other": "anything else, including a question about how to make someone or something go away"}}}
AWAY_SURE = 0.8
# "I didn't say it", "the video did", "false alarm": the wake was not him. Straight after the name
# it sends him back to sleep without touching anything he works on, and the wake is kept as a
# misfire to learn from. "Never mind" is different: he did call, he just changed his mind.
MISFIRE_SOURCE = (r"(?:the |that |a |my |some )?(?:video|tv|telly|youtube|stream|streamer|game|show|movie|film|podcast|"
                  r"speakers?|computer|song|music|clip|phone|guy|someone else|somebody else)")
MISFIRE_FILLER = r"(?:no|nah|nope|oh|sorry|um|uh|ah|hey|" + NAME_WORDS + r"|ok(?:ay)?)"
MISFIRE_CLAUSE = (
    r"(?:(?:i|we) (?:didn'?t|did not|never) (?:say|said|call|called|mean|meant) "
    r"(?:it|that|anything|your name|you|" + NAME_WORDS + r"|him|her|nothing|a word)"
    r"|(?:i|we) (?:wasn'?t|was not|weren'?t|were not) (?:talking|speaking|calling) (?:to )?you"
    r"|(?:that|it|this)(?: was ?n'?t| was not| is ?n'?t| is not|'s not) (?:me|for you)"
    r"|(?:that|it|this)(?: was| is|'s) " + MISFIRE_SOURCE +
    r"|" + MISFIRE_SOURCE + r" (?:said|says|did|called|woke)(?: it| that| you| your name| " + NAME_WORDS + r"| so)?"
    r"|(?:was ?n'?t|was not|not) (?:me|you|talking to you|for you)"
    r"|false (?:alarm|wake|start|positive|trigger)"
    r"|(?:nobody|no one|no-one) (?:called|said|asked)(?: you| for you| your name| anything| " + NAME_WORDS + r")?"
    r"|misfire|wrong (?:wake|call)|you misheard|you heard wrong)"
)
# The whole line is made of these and nothing else: "false alarm, turn on the lights" is a request.
MISFIRE = re.compile(
    r"^\W*(?:" + MISFIRE_FILLER + r"\W+)*" + MISFIRE_CLAUSE
    + r"(?:\W+(?:" + MISFIRE_FILLER + r"\W+)*" + MISFIRE_CLAUSE + r")*"
    + r"(?:\W+(?:sir|sorry|mate|then|there|again))*\W*$",
    re.I,
)
MISFIRE_MAX_WORDS = 10
# ears.follow_s is the off switch for the follow-up window (0 turns it off). Any answer that asks
# Marcus nothing ends the talk, so nothing said in the room afterwards reaches him without the name.
FOLLOW_UP_S = 8.0
# After an answer that asks him something, anywhere in it ("Shall I remind you? That way you
# aren't relying on your appetite."), or a question he asked with ask_user, the mic reopens this
# long for an answer without the name (setting ears.question_follow_s). A rhetorical question
# costs a window that times out; a missed one makes him say the name to answer (2026-12-09).
QUESTION_FOLLOW_S = 12.0
REPLIED = threading.Event()
# The voice setup was asked for during a turn: he finishes what he is saying, but no follow-up
# window or speech control keeps the mic after it, so the loop can hand it over. Cleared there.
SETUP_ASKED = threading.Event()
# A first line that arrives while the answer is still awaited is said once the answer has not
# followed within this long, instead of after the whole INLINE_WAIT_S.
STIR_GRACE_S = 0.15
# The same for a line whose first sentence was made in the pause: long enough for a whole answer that is in.
HEAD_GRACE_S = 0.03
# Jev ends the turn: after EARLY_S of quiet on a short line, the words so far go to Jev on a
# thread while the ears keep listening. A plain command Jev is EARLY_SURE of ends the turn
# there and then, instead of after the full quiet; talk that resumes throws the read away.
EARLY_S = 0.35
# How far past the longest turn the wall clock may run when the mic stops sending audio.
STALL_GRACE_S = 5.0
EARLY_TALK_S = 3.0
EARLY_SURE = 0.9
# A longer line is read in the pause as well. For the head start alone right away, or after long talk, whose pauses
# are many and whose end is 4.5 s off, once the pause is no breath. The words that decide are read READ_AHEAD_S before
# they are asked for, and only count when nothing was heard since: no piece the detector is ONSET_PROB of, and none
# LOUDER times the quietest tenth of the pause, so a word too soft to break the quiet is still in them. Past
# AHEAD_MOST_S of talk they are read when they are asked for.
AHEAD_LONG_S = 1.2
READ_AHEAD_S = 1.0
AHEAD_MOST_S = 60.0
LOUDER, FAINTEST = 2.0, 0.0006
# A mode word ("dictate", "stop") ends the line once this much quiet follows it, not at EARLY_S:
# "dictate [a breath] a mail to Alex" is still one request.
EARLY_LOCAL_S = 0.8
# Dictation: each pause of ears.dictation_pause_s closes a piece, a piece is cut at 60 s, and
# dictation gives up after DICTATION_IDLE_S with nothing said.
DICTATION_PAUSE_S = 1.2
DICTATION_PIECE_MAX_S = 60
DICTATION_IDLE_S = 60.0
# Audio this recent from before dictation began is still read, so the words straight after
# "dictate" count.
DICTATION_CATCH_S = 5.0
SPEECH_PROB = 0.5
# A reply longer than SPOKEN_CHARS plus SPOKEN_MARGIN_CHARS is not read aloud whole: he stops at
# SPOKEN_CHARS, the hub sums up the rest (POST /v1/voice/sum-up) and he offers to read all of it or open
# the chat. The margin keeps that offer from standing for a line or two. The written reply is never cut.
SPOKEN_CHARS = 1200
SPOKEN_MARGIN_CHARS = 500


def say_room():
    """(where a reply that is summed up stops being read, the longest reply read to its end). While practice
    is on he has no chat in front of him and the next question waits behind the reply, so both are the longer
    allowance there."""
    if practice.WAITING.on():
        return kept.READ_CHARS, kept.READ_CHARS
    return SPOKEN_CHARS, SPOKEN_CHARS + SPOKEN_MARGIN_CHARS


SUM_UP_TIMEOUT_S = 25.0
# "Read it out" and "open the chat" answer a sum-up this long after it was said.
LONG_KEEP_S = 180.0


LIVE = None
REPORT = None
_last_state = None


def screen_lock():
    """locked or unlocked, as the hub's lock guard counts it (hub/lockguard.py); empty when nothing here can say."""
    try:
        return {True: "locked", False: "unlocked"}.get(standing().lock.secured(), "")
    except Exception as error:
        log.debug("the screen lock could not be read: %s", error)
        return ""


def still_locked():
    """Whether a locked screen is locked yet. The compositor alone can say so, which costs one short call."""
    try:
        if standing().lock.locked():
            return True
    except Exception as error:
        log.debug("the compositor could not be asked about the lock: %s", error)
    return screen_lock() == "locked"


def desk_can():
    """What this desk can do and what it cannot, by capability; empty when nobody can say (hub/deskcan.py)."""
    try:
        return standing().report()
    except Exception as error:
        log.debug("the platform could not be asked what it can do: %s", error)
        return {}


def within(seconds, look, late):
    """What a look says, or `late` when it takes longer. It ends by itself then, and what waited goes on."""
    said = []
    worker = threading.Thread(target=lambda: said.append(look()), name="hub-report-look", daemon=True)
    worker.start()
    worker.join(seconds)
    return said[0] if said else late


class HubReport:
    """Tells the hub the ears' state on every change and every few seconds, so the hub can tell when it is safe to restart.
    A state the hub has not heard of lately counts as unknown there, which blocks a restart.

    The screen lock goes along. The hub trusts "locked" until the next report is due, so while it is locked the
    screen is looked at every LOOK_S and an unlock is told at once. It trusts "unlocked" for seconds only, counted
    from the stamp of its last answer, so while he talks it gets a second report with the stamp of the first.
    So does what the desk can do, which the hub turns its desk tools on and off by.
    A look that hangs never holds the state back: after LATE_S the report goes without the lock."""

    EVERY_S = 15.0
    AGAIN_S = 2.0
    AGAIN_FOR_S = 90.0
    LOOK_S = 2.0
    LATE_S = 1.0
    TURN = ("waking", "listening", "thinking")
    GUESTS_FRESH_S = 60.0

    def __init__(self, cfg):
        self.cfg = cfg
        self.guests, self.told_at = None, 0.0
        self.lock, self.stamp, self.lost_at = "", "", None
        self.changed = threading.Event()
        self.stopped = False
        self.thread = threading.Thread(target=self._run, name="hub-report", daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stopped:
            self._wait()
            self.changed.clear()
            if self._tell() and self.lock == "unlocked" and _last_state in self.TURN:
                self._tell()

    def _wait(self):
        """Until the state changes, a report is due, or a locked screen opens. A hub that just went
        away is told again soon for AGAIN_FOR_S, long enough for a restart."""
        lost = self.lost_at is not None and time.monotonic() - self.lost_at < self.AGAIN_FOR_S
        due = time.monotonic() + (self.AGAIN_S if lost else self.EVERY_S)
        while self.lock == "locked" and time.monotonic() + self.LOOK_S < due:
            if self.changed.wait(self.LOOK_S) or not within(self.LATE_S, still_locked, True):
                return
        self.changed.wait(max(0.0, due - time.monotonic()))

    def _tell(self):
        """One report. Whether the hub took it and gave a stamp, so a look from now on can be told as fresh."""
        self.lock = within(self.LATE_S, screen_lock, "")
        if self.stopped:
            return False
        more = {"lock": self.lock, "stamp": self.stamp} if self.lock else {}
        if can := desk_can():
            more["can"] = can
        found = hubclient.report_ears(self.cfg, _last_state or "asleep", **more)
        self.stamp = str((found or {}).get("stamp") or "")
        if found is None:
            self.lost_at = time.monotonic() if self.lost_at is None else self.lost_at
        else:
            self.lost_at = None
            self.guests, self.told_at = found.get("guests"), time.monotonic()
        return bool(self.stamp)

    def alone(self):
        """Whether the hub said lately that no guests are over. Not knowing counts as guests."""
        return self.guests is False and time.monotonic() - self.told_at < self.GUESTS_FRESH_S

    def poke(self):
        self.changed.set()

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        self.changed.set()
        self.thread.join(timeout=6)
        hubclient.report_ears(self.cfg, "off")


# Modes that outlast one state: speech control, dictation, answers thinking in the background,
# and who is on (the persona addressed or speaking). Every write carries them, so the on-screen
# orb (presence/) never loses the ring mid-reply and always shows whose horns are up.
STICKY = {"loop": False, "dictation": False, "thinking": 0, "moment": None, "persona": "diablo", "feeling": None}


_state_lock = threading.Lock()


def set_state(state, **extra):
    """Writes the state file when it changes and tells the control panel. Background answers
    and the early read call this from their own threads, so one writer at a time."""
    with _state_lock:
        _set_state(state, **extra)


TALKING = ("listening", "thinking", "speaking")


def _set_state(state, **extra):
    global _last_state
    if LIVE is not None:
        LIVE.set_state(state)
    changed = False
    for key in STICKY:
        if key in extra:
            value = extra.pop(key)
            changed = changed or STICKY[key] != value
            STICKY[key] = value
    duck.DUCK.update(state in TALKING or bool(STICKY["loop"]) or bool(STICKY["dictation"]))
    if state == _last_state and not extra and not changed:
        return
    _last_state = state
    if REPORT is not None:
        REPORT.poke()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"state": state, "at": time.time(), "pending": PENDING.size(), **STICKY, **extra}))
    tmp.replace(STATE_FILE)


def thinking_changed():
    set_state(_last_state or "asleep", thinking=PENDING.thinking())


def show_moment(mood):
    """A short feeling on the on-screen face: delighted, sorry, relieved."""
    set_state(_last_state or "asleep", moment={"mood": mood, "at": time.time()})


feedback.on_moment = show_moment


def show_feeling(feeling, persona, why="reply"):
    """What persona feels, for its drawn face: about the line it "heard", or the "reply" it is about to say.
    The other head never wears it."""
    with _state_lock:
        if why != "heard" or _last_state in ("listening", "thinking"):
            _set_state(_last_state or "asleep", feeling={"feeling": feeling, "persona": persona, "at": time.time(), "why": why})


def hears(tl):
    """The face of whoever his line is for answers it before the reply does: what it stirs, read beside the turn."""
    text, persona = tl.info.get("text"), personas.valid(tl.info.get("persona"))
    if text and persona:
        since = time.time()

        def work():
            feeling = feelings.react(text, jevfast.ask, persona=persona)
            last = STICKY["feeling"] or {}
            replied = last.get("why") == "reply" and last["at"] > since
            # The hub may have given the line to the other one meanwhile, who reads it for itself.
            if feeling and not replied and personas.valid(tl.info.get("persona")) == persona:
                show_feeling(feeling, persona, "heard")
        feelings.soon(work)


def set_holding(on):
    """The quiet cue: the ears heard him pause and are still holding the turn open."""
    if LIVE is not None:
        LIVE.set_holding(on)
    set_state("listening", holding=bool(on))


def listening():
    return not OFF_FILE.exists()


def set_listening(on):
    if on:
        OFF_FILE.unlink(missing_ok=True)
    else:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        OFF_FILE.touch()


def pick_device(wanted):
    import sounddevice as sd

    if wanted:
        for index, dev in enumerate(sd.query_devices()):
            if dev["max_input_channels"] > 0 and wanted.lower() in dev["name"].lower():
                return index
    return None


def echo_on(cfg):
    """Whether the mic takes the speakers out while the ears play (config ears_echo)."""
    return str((cfg or {}).get("ears_echo", "1")).strip().lower() not in ("0", "false", "no", "off")


class Mic:
    """80 ms blocks of 16 kHz mono into a queue, each stamped with when it arrived.

    The sound card hands over pieces of 20 ms, two at a time, so the meter's level is about
    40 ms old at most; four of those make one 80 ms block for the wake word model.
    """

    STEP = wake.CHUNK // 4
    # How much sound the card keeps while the callback is late. The least it offers is 20 ms, and it drops what does
    # not fit without a word.
    BUFFER_S = 0.1
    # The callback only puts the sound away. Cleaning a piece takes up to 40 ms on a busy box, and done in the callback
    # that lost bits of the mic all day (2026-12-22). This many pieces may wait, 4 s, before one is thrown away.
    WAITING = 200
    CATCH_UP_S = 0.3
    echo = None
    _since = float("-inf")

    def __init__(self, cfg):
        import sounddevice as sd

        self.queue = queue.Queue(maxsize=400)
        self._came = queue.SimpleQueue()
        self._gap = False
        self._hearing = threading.Lock()
        self.level = 0.0
        self.overflows = 0
        self._parts = []
        # While the ears play, his own voice is taken out of the mic before anything listens
        # (voice/echo.py), so the name can cut him off. Which blocks were cleaned is kept by stamp.
        self.echo = echo.Echo() if echo_on(cfg) and echo.available() else None
        # One piece more than a block holds: the noise filter delays the samples a little.
        self._pieces = collections.deque(maxlen=5)
        self._cleaned = collections.OrderedDict()
        # Noise removal before anything listens; off only when the config says so.
        self.denoiser = None
        if str(cfg.get("ears_denoise", "1")).lower() not in ("0", "false", "no", "off"):
            try:
                from .denoise import Denoiser

                self.denoiser = Denoiser(wake.RATE)
                from .denoise import mark_start

                mark_start()
            except Exception as error:
                log.warning("noise filter unavailable, hearing the raw mic: %s", error)
        self.stream = sd.InputStream(
            samplerate=wake.RATE, channels=1, dtype="float32", blocksize=self.STEP,
            latency=self.BUFFER_S, device=pick_device(cfg.get("mic_device", "")), callback=self._callback,
        )

    def _callback(self, data, frames, when, status):
        now = time.monotonic()
        if status and status.input_overflow:
            self.overflows += 1
            self._gap = True
        if self._came.qsize() >= self.WAITING:
            self.overflows += 1
            self._gap = True
            return
        try:
            lag = when.currentTime - when.inputBufferAdcTime
        except AttributeError:
            lag = 0.0
        gap, self._gap = self._gap, False
        self._came.put((data[:, 0].copy(), now, lag if 0.0 <= lag < 1.0 else 0.0, gap))

    def _clean(self):
        """Cleans what the callback put away, in order, until it finds None."""
        while (put := self._came.get()) is not None:
            piece, now, lag, gap = put
            done = [(piece, False, now)]
            if self.echo is not None:
                try:
                    if gap:
                        self.echo.lost()
                    done = self.echo.feed(piece, now - lag, active=ownsound.GATE.busy(now), came=now)
                except Exception:
                    log.exception("echo cancelling failed, hearing the raw mic")
                    self.echo = None
            for piece, cleaned, came in done:
                with self._hearing:
                    if came <= self._since:
                        continue
                    try:
                        self._hear(piece, cleaned, came)
                    except Exception:
                        log.exception("a piece of the mic was lost")
                        self._parts = []

    def _hear(self, piece, cleaned, stamp):
        """One piece of the mic, in order, into the block it belongs to. stamp is when it arrived."""
        if hasattr(self, "_pieces"):
            self._pieces.append(cleaned)
        if self.denoiser is not None:
            try:
                piece = self.denoiser.feed(piece)
            except Exception:
                log.exception("the noise filter failed, hearing the raw mic")
                self.denoiser = None
            if len(piece) == 0:
                return
        # Loudest 20 ms since the meter last read it, so no syllable slips between polls.
        self.level = max(self.level, float(np.sqrt(np.mean(piece ** 2))))
        self._parts.append(piece)
        if sum(len(p) for p in self._parts) < wake.CHUNK:
            return
        block = np.concatenate(self._parts)
        self._parts = [block[wake.CHUNK:]] if len(block) > wake.CHUNK else []
        if hasattr(self, "_cleaned"):
            self._cleaned[stamp] = len(self._pieces) == self._pieces.maxlen and all(self._pieces)
            while len(self._cleaned) > 600:
                self._cleaned.popitem(last=False)
        try:
            self.queue.put_nowait((stamp, block[: wake.CHUNK]))
        except queue.Full:
            pass

    def cleaned(self, stamp):
        """Whether the block with this stamp had the speakers taken out of all of it."""
        return bool(getattr(self, "_cleaned", {}).get(stamp))

    def __enter__(self):
        self._cleaner = threading.Thread(target=self._clean, name="mic", daemon=True)
        self._cleaner.start()
        self.stream.start()
        return self

    def __exit__(self, *exc):
        self.stream.stop()
        self.stream.close()
        self._came.put(None)
        self._cleaner.join(timeout=2.0)

    def read(self, timeout=1.0):
        return self.queue.get(timeout=timeout)

    def take_level(self):
        """The loudest 20 ms since the last call, then start over."""
        level, self.level = self.level, 0.0
        return level

    def backlog(self):
        return self.queue.qsize() + self._came.qsize() * self.STEP // wake.CHUNK

    def waiting(self):
        """The (stamp, block) pairs not read yet, left where they are, once what came so far is cleaned."""
        until = time.monotonic() + self.CATCH_UP_S
        while not self._came.empty() and time.monotonic() < until:
            time.sleep(0.005)
        with self.queue.mutex:
            return list(self.queue.queue)

    def drain(self):
        # The part block goes too, and what waits to be cleaned, so nothing from before the drain leaks in. That is still
        # counted by the canceller, or it would lose its place.
        with self._hearing:
            self._since = time.monotonic()
            self._parts = []
            if self.echo is not None:
                self.echo.drop()
            while True:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    return


class Ambient:
    """Keeps short clips of everyday sound from this mic, as things that are not his name.

    A model trained on takes of the name from this mic and negatives from everywhere else
    learns "this mic" instead of "Diablo": rubbing the mic or a near word woke it. So while
    he is asleep, about every EVERY_S a 2 s window is kept when something happened in it
    (speech, typing, a chair, the mic being touched) and nothing in it scored like the name.
    They stay in samples/ambient on this machine, the newest KEEP of them.
    """

    EVERY_S = 20.0
    KEEP = 4000
    # Only clips the model was sure about, and never one that looks like him saying a
    # single name-length word: a far "Diablo" it missed must not become a negative.
    QUIET_SCORE = 0.05

    def __init__(self):
        self.next_at = time.monotonic() + self.EVERY_S
        self.scores = []

    def feed(self, history, score):
        self.scores = (self.scores + [score])[-25:]
        if time.monotonic() < self.next_at or len(history) < 25:
            return None
        if max(self.scores) >= self.QUIET_SCORE:
            return None
        clip = np.concatenate(history[-25:])
        db = wake.envelope_db(clip)
        if not wake.segments(db, float(np.percentile(db, 20))):
            return None
        if self.maybe_his_call(clip):
            self.next_at = time.monotonic() + self.EVERY_S
            return None
        self.next_at = time.monotonic() + self.EVERY_S
        folder = wake.SAMPLES / "ambient"
        path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}.wav"
        try:
            wake.write_wav(path, clip)
            old = sorted(folder.glob("*.wav"))
            for stale in old[: max(len(old) - self.KEEP, 0)]:
                stale.unlink(missing_ok=True)
        except OSError as error:
            log.warning("ambient clip not kept: %s", error)
            return None
        return path


def _ambient_maybe_his_call(clip):
    verdict = wake.judge(clip)
    if not verdict["ok"] or not 0.3 <= verdict["seconds"] <= 1.3:
        return False
    minimum = wake.meta().get("speaker_min")
    score = wake.speaker_score(verdict["word"]) if minimum is not None else None
    return score is None or score >= minimum - 0.1


Ambient.maybe_his_call = staticmethod(_ambient_maybe_his_call)


class _Quiet:
    """What tts.Speaker expects of a capture: here the turn already ignores the mic."""

    def __init__(self):
        import threading

        self.interrupted = threading.Event()

    def begin_playback(self):
        pass

    def end_playback(self):
        pass


class Heard(tuple):
    """(audio, spoke), plus the words when the end-of-turn check already transcribed them,
    .early, Jev's answer when Jev ended the turn on a plain command, .local, the mode word
    ("dictate", "start", "stop") when one of those ended it, and .until, the monotonic time
    the last audio read reaches, where a mode that follows should start listening. With his
    own voice judged (voice/ownvoice.py) audio has other people's talk cut out; .full is all
    of it and .cut_s how much was cut. .voice is what the voice check said of it in the pause, or None."""

    def __new__(cls, audio, spoke, text=None, early=None, local=None, until=None, full=None, cut_s=0.0, voice=None):
        heard = super().__new__(cls, (audio, spoke))
        heard.text = text
        heard.early = early
        heard.local = local
        heard.until = until
        heard.full = audio if full is None else full
        heard.cut_s = cut_s
        heard.voice = voice
        return heard


def early_sure(found):
    """A Jev answer good enough to end the turn on: an act, Jev sure of the command, and not
    one that sends or closes something: "close Firefox... once the download is done" must not
    close it at the first pause. A line the ears handle themselves (early_local) always is."""
    if (found or {}).get("local") or (found or {}).get("settled"):
        return True
    act = (found or {}).get("act")
    return bool(isinstance(act, dict) and act.get("action") not in commands.SURE_ONLY
                and float(found.get("confidence") or 0) >= EARLY_SURE)


def record(mic, cfg, after, vad, start_audio=None, probe=None, hold=None, no_speech_s=NO_SPEECH_S, tl=None,
           early=None, interrupt=None, interrupt_quiet_s=INTERRUPT_QUIET_S, judge=None, ends=None,
           early_talk_s=None, noise=stt.is_noise, live=None, line=None, quiet_from=None, on_block=None,
           check=None, ahead=False, tries=None):
    """Audio from `after` (a monotonic time) until he has finished.

    A quiet of ears.silence_s ends the turn when the words so far read as finished, and
    ears.silence_open_s when they trail off (voice/endturn.py); after long talk they are read once
    ears.silence_long_s has passed. probe(audio) returns the
    words so far; without it, or with ears.adaptive off, the plain base quiet ends the
    turn. hold(True) says the turn is being held open, hold(False) that it no longer is.
    start_audio, when given, goes in front, as if it had been read from the mic.
    Returns Heard: (audio, spoke), where spoke is False when nothing was said within
    no_speech_s, and .text is the words when the check already has them. tl, a Timeline,
    gets speech_start, speech_end, turn_end and the time spent in end-of-turn checks.
    early(text), when given with probe, is Jev on the words so far: it runs on a thread at
    EARLY_S of quiet on a short line, and an answer early_sure() of ends the turn at once.
    interrupt(), when given, ends the wait with nothing heard while he is quiet: speech control
    passes "an answer is ready", so a finished answer is said now, not after his next line.
    judge, an ownvoice.Judge, decides whose the speech is: only his breaks the quiet, and
    other people's talk is cut from the audio the probe and the caller get.
    ends(quiet, text), when given, decides the end in place of endturn.decide, early_talk_s is how much
    talk early still reads, and noise(text) names words early never gets. quiet_from is the first quiet ends is
    asked at, in place of the policy's.
    live, a livewords.LiveWords, is handed every block as well, for the words on the screens, and keeps the line
    through a crash; line, a caught.Line, does only that, for a recording with no live words.
    ahead reads the words of a longer line a little before they are asked for, so they are there by then; any
    sound since and they are read anew. check(audio), the voice check, runs beside it. tries, a headstart.Tries, is
    given words that leave nothing open, and told at once when he goes on talking.
    """
    policy = endturn.Policy.from_cfg(cfg)
    early_talk_s = EARLY_TALK_S if early_talk_s is None else early_talk_s
    vad.reset()
    pieces, pending = [], np.zeros(0, dtype=np.float32)
    if start_audio is not None and len(start_audio):
        # Already heard before `after`: it counts like any other audio of the turn.
        pieces.append(np.asarray(start_audio, dtype=np.float32))
        pending = pieces[0].copy()
        if live is not None:
            live.feed(pieces[0], speech=False, spoke=False)
        if line is not None:
            line.feed(pieces[0], spoke=False)
    spoke, quiet_s, heard_s, began = False, 0.0, 0.0, time.monotonic()
    # The cap on a turn counts from his first word: in speech control the ears may wait long
    # before he talks, and a cap from the start cut "Create a thread in T3 Code that makes it
    # fa-" 2.8 s into the sentence (2026-11-11).
    talk_began, talk_began_at = None, None
    text, checked, held, samples = None, False, False, len(pending)
    backlog = getattr(mic, "backlog", lambda: 0)
    last_speech = None
    sound_at = began
    job, found = None, None
    guess = near = None
    room = []
    until = after
    frames, seen, his_end = 0, 0, 0
    trim = judge.trim if judge is not None else (lambda clip: clip)

    def forget():
        # What was read is of other audio than the line has now.
        nonlocal text, checked, job, guess, near
        text, checked = None, False
        for each in (job, guess, near):
            if each is not None:
                each["stale"] = True
        job = guess = near = None

    def read(early=None, check=None):
        found = _start_early(trim(np.concatenate(pieces)), probe, early, noise, check)
        found["loud"] = max(LOUDER * float(np.percentile(room, 10)) if room else 0.0, FAINTEST)
        return found

    def went_on():
        # He went on talking: the words checked so far are stale, and so is the hold.
        nonlocal held
        forget()
        if tries is not None:
            tries.off()
        if held:
            held = False
            if hold is not None:
                hold(False)

    while True:
        elapsed = time.monotonic() - began
        if (interrupt is not None and not spoke and time.monotonic() - sound_at >= interrupt_quiet_s
                and interrupt()):
            break
        # Audio time, not the wall clock, so a replay in tests caps the same way.
        talked = (samples - talk_began) / wake.RATE if talk_began is not None else 0.0
        # A stalled mic sends no blocks, so audio time stops; the wall clock still ends it.
        stalled = talk_began_at is not None and time.monotonic() - talk_began_at >= policy.max_s + STALL_GRACE_S
        if talked >= policy.max_s or stalled or (not spoke and elapsed >= no_speech_s):
            break
        try:
            stamp, block = mic.read(timeout=1.0)
        except queue.Empty:
            continue
        if stamp < after:
            continue
        if on_block is not None:
            on_block(block, stamp)
        until = stamp + len(block) / wake.RATE
        pieces.append(block)
        samples += len(block)
        pending = np.concatenate([pending, block])
        talk = mine = False
        while len(pending) >= 512:
            chunk = pending[:512]
            prob = vad.prob(chunk)
            pending = pending[512:]
            step = 512 / wake.RATE
            if prob >= ONSET_PROB:
                sound_at = time.monotonic()
            speech = prob >= SPEECH_PROB
            his = judge.feed(frames, chunk, speech, until) if judge is not None else speech
            frames += 1
            level = float(np.sqrt(np.mean(np.square(chunk))))
            for each in (job, near):
                if each is not None and (prob >= ONSET_PROB or level > each["loud"]):
                    each["sounded"] = True
            if speech:
                room.clear()
            else:
                room.append(level)
            talk, mine = talk or speech, mine or his
            if speech:
                heard_s += step
                quiet_s = 0.0
                if his:
                    last_speech = until
                    went_on()
                if heard_s >= 0.2:
                    if not spoke:
                        talk_began = max(samples - int(heard_s * wake.RATE), 0)
                        talk_began_at = time.monotonic()
                        if tl is not None:
                            tl.mark("speech_start", at=max(stamp - heard_s, after))
                    spoke = True
            else:
                quiet_s += step
        if live is not None or line is not None:
            his_block = block if mine or not talk else np.zeros_like(block)
            his_talk = spoke and (judge is None or judge.his_seconds() >= 0.2)
            if live is not None:
                live.feed(his_block, speech=mine, spoke=his_talk)
            if line is not None:
                line.feed(his_block, spoke=his_talk)
        quiet, talk_s = quiet_s, heard_s
        if judge is not None:
            if judge.version != seen:
                # The cuts changed: the words read so far are of other audio.
                seen = judge.version
                forget()
            if judge.his_end() > his_end:
                # A window gave him back talk that had counted as someone else's.
                went_on()
            his_end = judge.his_end()
            quiet, talk_s = judge.quiet(frames, quiet_s), judge.his_seconds()
        if probe is not None and spoke and job is None and not checked:
            if early is not None and quiet >= EARLY_S and talk_s <= early_talk_s:
                job = read(early, check)
            elif ahead and policy.adaptive and near is None and talk_s <= AHEAD_MOST_S:
                long_talk = endturn.long_talk(policy, talk_s)
                asked_at = policy.long_s if long_talk else endturn.first_check_s(policy, talk_s)
                soon = max(asked_at - READ_AHEAD_S, EARLY_S)
                if soon <= quiet < asked_at:
                    near = read(check=check)
                elif tries is not None and guess is None and (AHEAD_LONG_S if long_talk else EARLY_S) <= quiet < soon - EARLY_S:
                    guess = read()
        words = job or near or guess
        if (tries is not None and words is not None and words["text"] and not words["tried"] and not backlog() > 2):
            words["tried"] = bool(noise(words["text"]) or endturn.mid_thought(words["text"]) or tries.begin(words["text"]))
        if job is not None and job["done"].is_set() and not job["stale"]:
            if job["text"] is not None and not checked:
                # The read doubles as the end-of-turn check: no second speech to text.
                text, checked = job["text"], True
                if tl is not None:
                    tl.add_ms("probe_ms", job["ms"])
            if early_sure(job["found"]) and (quiet >= EARLY_LOCAL_S if job["found"].get("local") else not endturn.mid_thought(job["text"])):
                found = job["found"]
                if tl is not None:
                    tl.mark("early_end")
                    tl.note(early_ms=job["ms"])
                break
        if not spoke or quiet < (quiet_from or endturn.first_check_s(policy, talk_s)) or backlog() > 2:
            continue
        if job is not None and not job["done"].is_set():
            # Its words are on the way; a second speech to text would only race it.
            continue
        if (policy.adaptive and probe is not None and not checked
                and (quiet >= policy.long_s or not endturn.long_talk(policy, talk_s))):
            if near is not None and not near["sounded"]:
                if not near["done"].is_set():
                    continue
                if near["text"] is not None:
                    text, checked = near["text"], True
                    if tl is not None:
                        tl.add_ms("probe_ms", near["ms"])
                    continue
            checked = True
            probed = time.monotonic()
            try:
                text = probe(trim(np.concatenate(pieces)))
            except Exception as error:
                log.warning("end of turn check failed, the base quiet decides: %s", error)
                text = None
            if tl is not None:
                tl.add_ms("probe_ms", (time.monotonic() - probed) * 1000)
            continue
        if (ends(quiet, text) if ends is not None else endturn.decide(quiet, text, policy, talk_s) == "end"):
            break
        if not held and (text is not None or endturn.long_talk(policy, talk_s)) and hold is not None:
            held = True
            hold(True)
    if held and hold is not None:
        hold(False)
    full = np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
    audio, cut_s = full, 0.0
    if judge is not None:
        judge.close()
        cut_s = judge.cut_seconds()
        if judge.version != seen:
            text = None
        if cut_s:
            audio = judge.trim(full)
            if spoke and judge.his_seconds() < 0.2:
                log.info("only other voices in the turn, %.1f s of it cut", cut_s)
                spoke = False
        last_speech = judge.his_last_at()
        if tl is not None:
            tl.note(own_windows=judge.windows, own_others=judge.other_windows, own_unsure=judge.unsure_windows,
                    own_cut_s=round(cut_s, 2), own_low=getattr(judge.verdict, "low", None))
    if tl is not None:
        if spoke and last_speech is not None:
            tl.mark("speech_end", at=last_speech)
        tl.mark("turn_end")
    local = (found or {}).get("local")
    judged = next((each["voice"] for each in (job, near) if each is not None and not each["sounded"]), None)
    return Heard(audio, spoke, text if spoke else None, None if local else found, local=local, until=until,
                 full=full, cut_s=cut_s, voice=judged)


def _start_early(clip, probe, early, noise=stt.is_noise, check=None):
    """The words so far and Jev's read of them, on a thread, and beside it the voice check."""
    job = {"done": threading.Event(), "stale": False, "text": None, "found": None, "ms": 0, "voice": None,
           "tried": False, "sounded": False, "loud": 0.0}

    def judge():
        try:
            job["voice"] = check(clip)
        except Exception as error:
            log.debug("the voice check in the pause failed: %s", error)

    if check is not None:
        threading.Thread(target=judge, daemon=True, name="early-voice").start()

    def run():
        started = time.monotonic()
        try:
            job["text"] = probe(clip)
            if early is not None and job["text"] and not noise(job["text"]) and not job["stale"]:
                job["found"] = early(job["text"])
        except Exception as error:
            log.debug("early read failed: %s", error)
        finally:
            job["ms"] = round((time.monotonic() - started) * 1000)
            job["done"].set()

    threading.Thread(target=run, daemon=True, name="early").start()
    return job


def transcribe(audio, cfg, tl=None, fallback=False, japanese=False, expect=(), meaning="", readings=None, said=None, english=False):
    """The words in audio. fallback lets a failed gvoice hand the clip to Groq through the hub;
    only a request's final words ask for it, so checks, dictation and training never pay for a
    cloud call. japanese says a Japanese answer was asked for, expect which, meaning its English, and
    readings a list that gets every way it was heard, and said what he heard last in a talk about Japanese.
    english says he was asked for the English of something.
    tl gets stt_via."""
    TMP.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".wav", dir=TMP, delete=False) as handle:
        path = handle.name
    try:
        stt.write_wav(audio, wake.RATE, path)
        heard_as = {"japanese": True, "expect": expect, "meaning": meaning, "readings": readings} if japanese else {}
        if said is not None:
            heard_as.update(said=said, readings=readings, english=english)
        text, via = stt.transcribe(path, cfg, fallback, **heard_as)
        if tl is not None:
            tl.note(stt_via=via)
        return text
    finally:
        Path(path).unlink(missing_ok=True)


UNCHECKED = "unchecked"


def chat_body(text, context=None, shot=None, desktop=None, client_id=None, answering=None, practised="", heard=(), continues=None,
              caught_line="", voice=""):
    """What the hub is sent of a line, whether he is done with it or not (voice/headstart.py)."""
    import base64

    named = personas.named(text)
    body = {"text": text, "section": "", "source": "voice", "client_id": client_id or f"ears-{uuid.uuid4()}",
            "host": socket.gethostname()}
    called = named or CALLED["persona"]
    if called:
        body["persona"] = called
    if answering:
        body["answering"] = answering_body(answering)
    if voice:
        body["voice"] = voice
    if continues:
        body["continues"] = continues
    if caught_line:
        body["caught"] = caught_line
    if practised:
        body["practice"] = practised
        if heard:
            body["heard"] = list(heard)
    recent = commands.recent_lines()
    if recent:
        # What he just had Diablo do by voice: "down to 40" after three quieters is the volume.
        context = list(context or []) + ["Just done by voice, oldest first: " + "; ".join(recent)]
    if context:
        body["context"] = list(context)
    if shot and surroundings.points_at_screen(text):
        body["images"] = [{"data": base64.b64encode(shot).decode(), "media_type": "image/jpeg"}]
    if desktop:
        body["desktop"] = with_recent(desktop)
    return body


def ask(cfg, text, context=None, shot=None, desktop=None, on_say=None, on_brain=None, on_work=None, on_persona=None,
        on_expect=None, on_intro=None, client_id=None, answering=None, practised="", heard=(), on_cover=None, continues=None, caught_line="", head=None,
        ended_ms_ago=None, voice=""):
    """The hub's answer to the words, as it sent it: reply, say, backend and maybe act.

    With on_say the answer streams: his first line comes to on_say the moment the hub has it,
    before the work it announces is done. A hub that does not stream answers in one piece.
    What was on screen at the wake goes along. A picture goes only when the words point
    at the screen, so a plain question stays fast. desktop (the open windows and media
    players) lets Jev pick a plain desktop command, which comes back as "act". on_brain runs
    the moment the hub says the full brain has the turn, on_work each time a tool starts, on_persona
    with the persona the hub gave the turn, before its first line, and on_expect with the seconds
    the hub gives the intro line it is writing to arrive. on_cover gets the client ids of the answers not
    said yet that this one takes the place of. practised is the id of the practice question
    the line answers (voice/practice.py), and heard every way that line was written down. continues is the
    client id of the line this one goes straight on from (voice/goeson.py), and caught_line what was caught of a line a crash
    cut off, never answered, which the hub hands the brain beside this one. head is the head start the line has
    (voice/headstart.py), whose answer is the one when the hub keeps it, and ended_ms_ago how long he has been quiet. voice is
    UNCHECKED for a line too short to tell his voice by that no wake word opened.
    With one, a connection lost on the way costs no answer: send_again() gets the one the hub is making."""
    named = personas.named(text)
    if SPEAKER["speaker"] is not None:
        SPEAKER["speaker"].settle(named or CALLED["persona"] or (answering or {}).get("persona") or ADDRESSED["persona"])
    said = []

    def listen(lines):
        # What an answer that broke off has said is not said again when it comes another way.
        gone = {sentences.key(each) for each in said}

        def told(say, intro=False):
            def tell(line):
                if gone and (intro or sentences.key(line) in gone):
                    return
                said.append(line)
                say(line)

            return tell if say is not None else None

        return read_lines(lines, told(on_say), on_brain, on_work, on_persona, on_expect, told(on_intro, intro=True), on_cover)

    def send():
        body = chat_body(text, context, shot, desktop, client_id=client_id, answering=answering, practised=practised, heard=heard,
                         continues=continues, caught_line=caught_line, voice=voice)
        if on_say is not None:
            body["stream"] = True
        if on_cover is not None:
            body["unsaid"] = [each for each in PENDING.unsaid() if each != body["client_id"]]
        with httpx.stream(
            "POST",
            f"{cfg['hub_url'].rstrip('/')}/v1/chat",
            headers={"X-Diablo-Token": cfg.get("hub_token", "")},
            json=body,
            timeout=httpx.Timeout(600, read=TURN_READ_S),
            verify=tls.context(),
        ) as response:
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as error:
                if error.response.status_code == 409:
                    raise StillAnswering("the hub is still answering this line") from error
                raise
            caught.handled(body["client_id"])
            if "ndjson" not in response.headers.get("content-type", ""):
                response.read()
                found = response.json()
                if isinstance(found, dict):
                    hear_voice(found.get("voice"))
                return found if isinstance(found, dict) else {}
            return listen(response.iter_lines())

    if head is None:
        return send()
    client_id = head.client_id
    kept = head.keep(text, ended_ms_ago, voice)
    if kept:
        caught.handled(client_id)
        try:
            return listen(head.lines())
        except (httpx.HTTPError, EndedEarly) as error:
            log.warning("the answer to a head start broke off (%s), the hub is asked for it again", type(error).__name__)
    return send_again(send, listen, head if kept is None else None, 0 if kept is False else AGAIN_MOST)


def send_again(send, listen, head, lost_most):
    """The answer to a line the hub may be working on already, sent the ordinary way under the same client id, which it
    never runs twice: still working on it (409) is no failure. The answer is then the one that comes down the head
    start (head, None when that is over), or it is asked for until the hub has it. lost_most: how many lost
    connections are tried again."""
    until, lost = time.monotonic() + TURN_READ_S, 0
    try:
        while True:
            try:
                return send()
            except StillAnswering:
                if time.monotonic() > until:
                    raise
                if head is not None and head.alive and not lost:
                    log.info("the hub kept the head start after all, its answer is the one")
                    coming, head = head, None
                    try:
                        return listen(coming.lines())
                    except (httpx.HTTPError, EndedEarly) as error:
                        log.warning("that answer broke off (%s), the hub is asked for it again", type(error).__name__)
            except (httpx.TransportError, EndedEarly):
                lost += 1
                if lost > lost_most or time.monotonic() > until:
                    raise
            time.sleep(AGAIN_S)
    finally:
        if head is not None:
            head.leave()


class StillAnswering(ValueError):
    """The hub runs this line already (409)."""


class EndedEarly(ValueError):
    """The hub's answer stopped before its end."""


def read_lines(lines, on_say, on_brain=None, on_work=None, on_persona=None, on_expect=None, on_intro=None, on_cover=None):
    """The streamed answer: each {"say"} line goes to on_say, {"brain"} to on_brain (only when it
    asks for the beat), its intro_s to on_expect, {"step"} to on_work, {"persona"} to on_persona, {"covers"}
    to on_cover, and {"done"} is the answer. The intro line goes to on_intro when given, else to on_say."""
    for line in lines:
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            continue
        if "say" in item:
            if on_say is not None and str(item["say"] or "").strip():
                said = cues.Line(item["say"], item.get("expressive"))
                if item.get("intro") and on_intro is not None:
                    on_intro(said)
                else:
                    on_say(said)
        elif "brain" in item:
            if on_expect is not None and item.get("intro_s") is not None:
                on_expect(item["intro_s"])
            if on_brain is not None and item.get("beat", True):
                on_brain()
        elif "covers" in item:
            if on_cover is not None:
                on_cover(item["covers"])
        elif "step" in item:
            if on_work is not None:
                on_work()
        elif "persona" in item:
            if on_persona is not None:
                on_persona(item["persona"])
            hear_voice(item.get("voice"))
        elif "voice" in item:
            hear_voice(item["voice"])
        elif "done" in item:
            found = item["done"]
            if isinstance(found, dict):
                hear_voice(found.get("voice"))
            return found if isinstance(found, dict) else {}
        elif "error" in item:
            if isinstance(item["error"], dict) and item["error"].get("status") == 409:
                raise StillAnswering("the hub is still answering this line")
            raise ValueError(f"hub chat failed: {item['error']}")
    raise EndedEarly("the hub's answer ended early")


PENDING = burst.Burst()
GOING = goeson.Watch()

# Who he is talking to: the name that woke the ears, kept for the follow-ups that need no name.
# SPEAKER is the service's one Speaker, so its voice follows.
ADDRESSED = {"persona": personas.DIABLO}
SPEAKER = {"speaker": None}
CALLED = {"persona": None}
_voice_lock = threading.Lock()


def hear_voice(spec):
    """The hub names the Fish voice a reply goes out in (hub/parts/voices/voicebook.py): the speaker says that
    persona's lines in it from now on, without waiting for the settings copy to refresh."""
    speaker = SPEAKER["speaker"]
    if speaker is not None and isinstance(spec, dict):
        speaker.use_voice(spec)


def address(persona):
    """He called this persona: her or his voice speaks from here on. Returns the persona."""
    persona = personas.valid(persona) or personas.DIABLO
    ADDRESSED["persona"] = persona
    speaker = SPEAKER["speaker"]
    if speaker is not None:
        speaker.persona = persona
    show_persona(persona)
    return persona


def show_persona(persona):
    """Tells the on-screen orb who is on, so his horns take that persona's colour."""
    with _state_lock:
        if STICKY["persona"] != persona:
            _set_state(_last_state or "asleep", persona=persona)


def speaking_as(tl):
    """Who says the turn's answer: the persona the turn went to, else the voice speaking now."""
    persona = personas.valid((getattr(tl, "info", None) or {}).get("persona"))
    return persona or personas.valid(getattr(SPEAKER["speaker"], "persona", None)) or personas.DIABLO


def voice_of(tl):
    """Speaks a turn's answer in the voice of the persona the turn went to, even when a newer turn
    went to the other one while it was thinking."""
    persona = personas.valid((getattr(tl, "info", None) or {}).get("persona"))
    speaker = SPEAKER["speaker"]
    if persona and speaker is not None:
        speaker.persona = persona
    if persona:
        show_persona(persona)


def goes_to(tl, persona):
    """The turn is persona's to answer, as its name or the hub says. Runs on the answer's own thread, so it
    only binds the turn: who he is talking to follows when this is still his newest line, and the voice
    and the orb only while nobody speaks."""
    before = personas.valid(tl.info.get("persona"))
    tl.note(persona=persona)
    if persona == before or not PENDING.floor.newest(tl):
        return
    PENDING.floor.moved(tl, persona)
    hears(tl)
    with _voice_lock:
        if PENDING.floor.speaking:
            ADDRESSED["persona"] = persona
        else:
            address(persona)


def took_line(tl, named=None):
    """A line he said: the floor goes to whoever it was for, the one it names first. What he cut off of that
    one's last answer is not picked up any more, since this line goes on from it."""
    who = named or personas.valid(tl.info.get("persona")) or ADDRESSED["persona"]
    tl.note(persona=address(who))
    hears(tl)
    PENDING.floor.called(who, tl)
    for job in PENDING.let_go(who):
        close(job["tl"])


def close(tl):
    """The end of a turn that was still waiting to be said."""
    if tl is not None:
        tl.mark("end")
        tl.save()


# "Never mind", "cancel that", "stop thinking": drops what Diablo is still thinking on.
CANCEL = re.compile(r"^\W*(?:" + NAME_WORDS + r"\W+)?(?:never\s*mind|cancel(?:\s+(?:that|it|this))?|forget\s+(?:it|that)|stop\s+thinking)\W*$", re.I)


def until_handled(work, line_id):
    """work, after which the line with this id is not kept any more, whether or not the hub ever got it."""
    @functools.wraps(work)
    def run(*args, **kwargs):
        try:
            return work(*args, **kwargs)
        finally:
            caught.handled(line_id)
    return run


def answer_or_background(work, tl, said, until=None, until_s=0.0, fill=None, fill_s=0.0, talking=lambda: False, silent=False,
                         grace_s=STIR_GRACE_S):
    """Runs work(say) (the hub call and any act) and returns its words when it is quick and alone.
    Otherwise returns None and leaves it thinking: a lone turn says its first line as soon as it
    comes and its answer once it lands; a turn that starts while an earlier one is still thinking
    or unsaid joins that one's burst, whose answers are said one after the other (voice/burst.py).
    until, an Event, says the full brain has the turn: before that, up to until_s, the wait goes on, and
    fill() runs once when it has lasted fill_s. talking() says he goes on with the line already: its answer
    then waits like a late one, for what he says now to join it."""
    job = PENDING.start(work if tl.live is None else until_handled(work, tl.live.hand_over()), tl, said)
    alone = PENDING.alone(job)
    if until is not None:
        give_up, filled = time.monotonic() + until_s, time.monotonic() + fill_s
        while alone and time.monotonic() < give_up and not (until.is_set() or job["early"] or job["done"].wait(0.02)):
            if fill is not None and time.monotonic() >= filled:
                fill()
                fill = None
    settled = alone and PENDING.settle(job, INLINE_WAIT_S, grace_s)
    goes_on = talking()
    if settled and not (goes_on and burst.answer_of(job)):
        PENDING.forget(job)
        return burst.answer_of(job)
    tl.note(background=True)
    tl.mark("backgrounded")
    if not silent and not goes_on and not (alone and job["early"]):
        # A first line about to be said tells him enough; the thinking chime would only cover it.
        feedback.thinking()
    thinking_changed()
    if alone:
        log.info("still thinking on %r, listening again", said[:80])
    else:
        log.info("%r joins a burst of %d, its answer waits for the rest", said[:80], PENDING.size(burst.whose(job)))
    return None


def busy():
    """Why a restart now would lose something of the loop's: an answer still on its way, speech
    control or dictation going on. "" when there is none; the panel adds the state and the setup."""
    if PENDING.size():
        return "an answer on its way"
    if GOING.talking:
        return "he is still talking"
    if READING["job"] is not None:
        return "reading a message aloud"
    if STICKY.get("loop"):
        return "speech control"
    if STICKY.get("dictation"):
        return "dictation"
    if practice.WAITING.running or practice.waiting():
        return "Japanese practice"
    return ""


INTERVIEW = {"until": 0.0, "persona": None}
INTERVIEW_S = 10 * 60


def interviewing(who=None):
    """Whether a question another agent asked through the hub (hub/parts/desktop/interview.py) waits on his answer,
    so "next", "skip", "later" or "stop" go to the hub as answers, never to Jev as desktop commands
    and never as a dismissal. With who, whether it is that persona's question. INTERVIEW_S matches the hub's
    interview.answer_s."""
    return time.monotonic() < INTERVIEW["until"] and (who is None or INTERVIEW["persona"] in (None, who))


def interview_from(found):
    """Opens or closes the interview window from a hub reply."""
    if not isinstance(found, dict):
        return
    who = personas.valid(found.get("persona"))
    if found.get("backend") != "interview" and who and INTERVIEW["persona"] not in (None, who):
        return
    open_ = found.get("backend") == "interview" and bool(found.get("say"))
    INTERVIEW.update(until=time.monotonic() + INTERVIEW_S if open_ else 0.0, persona=who)


OFFERED = []
OFFERED_KEPT = 100


def offer(text, ask=True, interview=False, persona=None, key=None):
    """A line the hub says on its own (hub/parts/desktop/proactive.py, hub/parts/mail/mailnews.py, hub/parts/desktop/checkins.py,
    hub/parts/desktop/interview.py): queued like a finished answer, so the main loop says it at once and, when ask,
    the question window opens after it, in persona's voice when one is named. (ok, why): only while he
    is not talking to Diablo, nothing waits to be said and the ears listen for the name. A key already
    taken is ok and says nothing, so the hub may ask again after an answer it never got."""
    text = " ".join(str(text or "").split())[:800]
    if not text:
        return False, "nothing to say"
    if key and key in OFFERED:
        return True, ""
    if not listening():
        return False, "not listening"
    if READING["job"] is not None:
        return False, "busy (reading a message aloud)"
    if _last_state != "asleep" or PENDING.size() or STICKY.get("loop") or STICKY.get("dictation"):
        return False, f"busy ({_last_state or 'starting'})"
    tl = timeline.Timeline("offer")
    voice = personas.valid(persona)
    if ask:
        asking(text)
        tl.asks = text
    if interview:
        INTERVIEW.update(until=time.monotonic() + INTERVIEW_S, persona=voice)
    if SPEAKER["speaker"] is not None:
        SPEAKER["speaker"].settle(voice or ADDRESSED["persona"])
    if voice:
        tl.note(persona=voice)
        if ask:
            address(voice)
    if not ask:
        # A line he only tells (quiet tell, /say with ask off) never opens the window.
        tl.note(tell=True)
    if key:
        OFFERED[:] = (OFFERED + [key])[-OFFERED_KEPT:]
    PENDING.start(lambda say: text, tl, "")
    log.info("offer: %s", text[:120])
    return True, ""


OPENING = {"until": 0.0}
OPENING_S = 3.0
NOT_NOW = {"guests": "guests are over", "dictation": "busy (dictation)", "locked": "the screen is locked",
           "call": "he is in a call or a recording"}


def open_up(cfg, key=None):
    """Has the main loop listen for his next words without the name, with the window after a question: the hub is back
    after a restart (hub/parts/desktop/back.py). (ok, why). A key already taken is ok and opens nothing."""
    if key and key in OFFERED:
        return True, ""
    if not listening():
        return False, "not listening"
    if not open_window_s(cfg):
        return False, "listening without the name is switched off"
    if practice.WAITING.running or practice.waiting():
        return False, "practice is running"
    if LIVE_STATE.get("active") or LIVE_STATE.get("want") is True:
        return False, "busy (a live session)"
    if _last_state != "asleep" or busy():
        return False, f"busy ({busy() or _last_state or 'starting'})"
    held = open_mic_guarded(OVER["dictation"], fresh=True)
    if held:
        return False, NOT_NOW.get(held, held)
    if key:
        OFFERED[:] = (OFFERED + [key])[-OFFERED_KEPT:]
    OPENING["until"] = time.monotonic() + OPENING_S
    return True, ""


def opening():
    """Whether the mic opens now, once per open_up(). One the loop could not get to in time is let go."""
    until, OPENING["until"] = OPENING["until"], 0.0
    return time.monotonic() < until


READING = {"job": None}
_reading_lock = threading.RLock()


def read_aloud(text, persona=None, message=None):
    """A chat message Marcus asked to hear (POST /v1/ears/read), said by the main loop in persona's
    voice, from what he said before where that was kept (voice/spoken.py). (ok, why). A message asked
    for while another is read takes its place."""
    if not listening():
        return False, "he is not listening"
    if vstate.is_deaf() or vstate.is_muted():
        return False, "he is muted"
    voice = personas.valid(persona) or personas.DIABLO
    lines = kept.lines(text, voice)
    if not lines:
        return False, "nothing in it to say"
    tl = timeline.Timeline("read")
    tl.note(persona=voice, tell=True, message=str(message or "")[:80] or None,
            unread=len(kept.bare(text)) > kept.READ_CHARS or None)
    tl.cancel = threading.Event()
    with _reading_lock:
        if READING["job"] is None and (_last_state != "asleep" or PENDING.size() or STICKY.get("loop")
                                       or STICKY.get("dictation")):
            return False, f"he is busy ({_last_state or 'starting'})"
        stop_reading()
        READING["job"] = {"lines": lines, "tl": tl, "taken": False}
    log.info("reading a message aloud, %d lines, %d of them kept", len(lines),
             sum(1 for line in lines if kept.has(line, voice)))
    return True, ""


def stop_reading():
    """Ends the message being read aloud, mid word. True when there was one."""
    with _reading_lock:
        job = READING["job"]
        if job is None:
            return False
        job["tl"].cancel.set()
        speaker = SPEAKER["speaker"]
        if job["taken"] and speaker is not None:
            speaker.stop_now()
        return True


def say_read(mic, speaker, cfg, detector, tap):
    """Says the message waiting to be read. True when he cut it off with the name."""
    with _reading_lock:
        job = READING["job"]
        tl = job["tl"]
        if tl.cancel.is_set():
            READING["job"] = None
            return False
        job["taken"] = True
    try:
        mouth.warm()
        voice_of(tl)
        speaker.reading = "whole" if all(kept.has(line, speaker.persona) for line in job["lines"]) else "part"
        return say_answer(mic, speaker, iter(job["lines"]), cfg, detector, tap, tl)
    finally:
        speaker.reading = False
        with _reading_lock:
            if READING["job"] is job:
                READING["job"] = None
        address(ADDRESSED["persona"])
        tl.mark("end")
        tl.save()


def play_clips(paths):
    """Clips handed to the ears (POST /v1/ears/clip): loaded now, then played on a thread through the
    Speaker ahead of any reply asked for meanwhile, until his name cuts them. (ok, why, seconds)."""
    speaker = SPEAKER["speaker"]
    if speaker is None:
        return False, "the ears are still starting", 0.0
    if vstate.is_deaf():
        return False, "he is muted", 0.0
    wavs = []
    try:
        for path in paths:
            wavs.append(clips.load(path))
    except (OSError, ValueError) as error:
        return False, str(error), 0.0
    from .tts import CLIP_PAUSE_S

    seconds = sum(mouth.seconds(wav) for wav in wavs) + CLIP_PAUSE_S * (len(wavs) - 1)
    log.info("playing %d clips, %.1f s, in line with his replies", len(wavs), seconds)
    threading.Thread(target=speaker.play_clips, args=(wavs,), daemon=True, name="clips").start()
    return True, "", seconds


def tell_covered(cfg):
    """Tells the hub which answers were never said, because a newer one took their place, and closes those he
    cut off too long ago to pick up."""
    for job in PENDING.take_covered():
        if job.get("covered"):
            job["tl"].note(outcome="covered by the next answer")
            place_heard(cfg, job["tl"], False, False, handed=True, heard=[])
        close(job["tl"])


def say_ready(mic, speaker, cfg, detector, tap):
    """_say_ready, with the voice given back afterwards to whoever he is talking to now."""
    mouth.warm()
    try:
        return _say_ready(mic, speaker, cfg, detector, tap)
    finally:
        address(ADDRESSED["persona"])


def _say_ready(mic, speaker, cfg, detector, tap):
    """Speaks what is ready, for whoever has the floor (voice/floor.py): a lone job's sentences while it
    works, as one reply for as long as they keep coming, a lone job's answer once it is in, or the answers
    of a burst. True when he cut it off with a name, so a turn follows. A reply cut off by the name of the
    one speaking is never said again, the lines queued behind it included; what a job still thinking writes
    after the cut is kept, for the reply after his next turn. One he cut off by calling the other one is kept
    (keep_rest)."""
    tell_covered(cfg)
    PENDING.quiet_s = burst.quiet_s(cfg)
    PENDING.floor.hold_s = floor.wait_s(cfg)
    for job, early in PENDING.take_early():
        voice_of(job["tl"])
        job["tl"].lead = ""
        handed = len(job["tl"].info.get("spoken") or [])
        if say_answer(mic, speaker, following(job, early), cfg, detector, tap, job["tl"], first=True):
            if not keep_rest(job["tl"], (job["tl"].info.get("spoken") or [])[handed:], job):
                PENDING.drop(job)
            return True
    jobs, parts = PENDING.take(whole=practice.WAITING.on())
    if not jobs:
        return False
    thinking_changed()
    try:
        if parts is not None:
            return say_burst(mic, speaker, jobs, parts, cfg, detector, tap)
        last = jobs[-1]
        tl = last["tl"] or timeline.Timeline()
        voice_of(tl)
        begun = tl.info.get("intro") if PENDING.late(last) else None
        lines = [w for w in list(last["early"]) + [last["words"]] if w and w.strip() and w != begun]
        last["early"], last["words"] = [], ""
        lines, more = opened(last, tl, lines)
        lines = with_rest(lines) if more else lines
        cut = say_answer(mic, speaker, lines if len(lines) > 1 else (lines or [""])[0], cfg, detector, tap, tl)
        if cut:
            keep_rest(tl, lines, last)
        return cut
    finally:
        for job in jobs:
            if job not in PENDING.jobs:
                close(job["tl"])


def opened(job, tl, lines, led=False):
    """(lines, whether the chat holds more) of an answer as it is said now: as it is, unless he has turned to
    the other one since he gave the order. Then it says what it is about first, or that it goes on, and is cut
    to its opening and the question it ends on. led: such a line was said just before already."""
    tl.lead = ""
    if not lines or PENDING.late(job) is not True:
        return lines, False
    short, every = shortened(tl, lines)
    if not every:
        tl.note(unread=True)
    if (job["said"] or job["cut"] is not None) and (tl.topic or not led):
        tl.lead = floor.lead(speaking_as(tl), "late" if job["cut"] is None else "resume", tl.topic)
    return [line for line in (tl.lead, *short) if line], not every


def shortened(tl, lines):
    """(lines, whether that is all): a late answer in floor.LATE_CHARS of its own words. The question it asks
    him is always whole."""
    asked = tl.asks_end or tl.asks or ""
    whole = cues.join(lines)
    if len(whole) <= floor.LATE_CHARS or tl.info.get("summed"):
        return lines, True
    tail = [asked] if asked and whole.endswith(asked) else []
    body = str(whole)[:-len(asked)].rstrip() if tail else whole
    if not body.strip():
        return tail, True
    short, every = burst.opening(body, floor.LATE_CHARS)
    return (lines, True) if every else ([*short, *tail], False)


def with_rest(lines):
    """Lines that leave some of the answer to the chat, saying so, ahead of the question they end on."""
    if any(REST_IN_CHAT in line for line in lines):
        return lines
    return [*lines[:-1], REST_IN_CHAT, lines[-1]] if len(lines) > 1 and asks(lines[-1]) else [*lines, REST_IN_CHAT]


def keep_rest(tl, lines, job=None, said=""):
    """He cut this answer off by calling the other one, so the words he did not hear wait to be said later.
    False when he called the one speaking: then he wants something else of them, and nothing is kept."""
    if tl is None or not tl.info.get("cut_by"):
        return False
    skip = {sentences.key(line) for line in (tl.info.get("intro"), REST_IN_CHAT) if line}
    heard = captions.words_heard()
    if tl.lead in lines:
        lines, heard = [line for line in lines if line != tl.lead], past_lead(tl, heard)
    rest = [line for line in floor.rest_of([part for line in lines for part in burst.lines_of(line)], heard)
            if sentences.key(line) not in skip]
    fresh = not tl.info.get("played")
    if not rest and (job is None or job["done"].is_set() and not burst.answer_of(job)):
        return False
    if job is None:
        job = PENDING.start(lambda say: "", tl, said, run=False)
        PENDING.finish(job)
        tl.info["background"] = True
    left = cues.join([*rest, burst.answer_of(job)]).strip()
    if tl.asks and rest and job["done"].is_set() and not left.endswith(tl.asks):
        tl.asks_end = str(left)
    log.info("%s's answer was cut off by the other name, %d lines of it wait", speaking_as(tl), len(rest))
    tl.info.pop("missed", None)
    PENDING.put_back(job, rest)
    if fresh:
        job["cut"] = None
    return True


def past_lead(tl, heard):
    """What was heard of an answer without the line that led up to it, however far that one got."""
    if tl.lead and heard and sentences.key(tl.lead).startswith(sentences.key(heard[0])):
        return heard[1:]
    return heard


MORE = {"on": False}


def say_burst(mic, speaker, jobs, parts, cfg, detector, tap):
    """Says the answers of a burst one after the other, each as its own reply: its own voice, card and
    reports, so the chat shows what was said of every one. The state stays on speaking between them. True
    when he cut one off with a name: the ones behind it are dropped, and told as never heard, or they wait
    when it was the other one he called."""
    log.info("a burst of %d, said newest first", len(jobs))
    for job in jobs:
        if job["tl"] is not None:
            job["tl"].note(burst=[each["said"][:120] for each in jobs])
    voiced = [part for part in parts if part["lines"]]
    closing = bool(voiced) and not all(part["all"] for part in parts)
    for at, part in enumerate(voiced):
        if part["job"]["tl"] is not None:
            part["lines"], more = opened(part["job"], part["job"]["tl"], part["lines"], led=at > 0)
            closing = closing or more
    for job in jobs:
        if any(job is part["job"] or job in part["same"] for part in voiced):
            continue
        left = any(job is part["job"] or job in part["same"] for part in parts)
        if left and job["tl"] is not None:
            job["tl"].note(unread=True)
        place_heard(cfg, job["tl"], False, False, handed=left, heard=[])
    cut = kept_back = False
    try:
        for at, part in enumerate(voiced):
            tl = part["job"]["tl"] or timeline.Timeline()
            if cut:
                for job in [part["job"], *part["same"]]:
                    if kept_back:
                        place_heard(cfg, job["tl"], False, False, handed=True, heard=[])
                        PENDING.put_back(job)
                    else:
                        unsaid(cfg, job)
                continue
            if not part["all"]:
                tl.note(unread=True)
            voice_of(tl)
            MORE["on"] = closing or at + 1 < len(voiced)
            lines = part["lines"]
            part["job"]["early"], part["job"]["words"] = [], ""
            cut = bool(say_answer(mic, speaker, lines if len(lines) > 1 else lines[0], cfg, detector, tap, tl))
            if cut and tl.info.get("cut_by"):
                kept_back = True
                keep_rest(tl, lines, part["job"])
            for job in part["same"]:
                same_heard(cfg, job["tl"], tl)
        if closing and not cut:
            # A reply of its own, so a cut in it is never taken for a cut in an answer.
            MORE["on"] = False
            last = timeline.Timeline()
            last.note(persona=speaking_as(tl))
            cut = bool(say_answer(mic, speaker, REST_IN_CHAT, cfg, detector, tap, last))
    finally:
        MORE["on"] = False
        with _state_lock:
            if _last_state == "speaking":
                _set_state("listening" if STICKY.get("loop") else "asleep")
    return cut


def unsaid(cfg, job):
    """Tells the hub an answer that was in was dropped before any of it was said, or before the rest of it."""
    tl = job["tl"]
    if tl is None or not burst.answer_of(job):
        return
    hubclient.report_cut(cfg, tl.info.get("client_id"), list(tl.info.get("heard_lines") or []), "")
    place_heard(cfg, tl, True, False, handed=True, heard=[])


def following(job, early):
    """The lines of a lone job still thinking: those in hand, then each next one as it is written,
    for as long as the next keeps coming within FOLLOW_S and no tool has started, and once the job
    is done the rest of its answer, so the whole answer is one reply. A line is taken off the job only
    when it is its turn, so a cut leaves the others there."""
    saying = PENDING.say_from(job, early)
    while True:
        line = PENDING.pull_early(job, FOLLOW_S, saying)
        if line is not None:
            yield line
        elif not PENDING.rest_in_hand(job, saying):
            return


def cancel_thinking(cfg, who=None):
    """Stops the hub's running turns of who, or of whoever he called, for the main conversation, and drops
    their answers. The other one's go on, and are said once they are in."""
    who = who or CALLED["persona"]
    dropped = PENDING.drop_all(who)
    for job in dropped:
        if job["done"].is_set():
            unsaid(cfg, job)
    try:
        httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/turns/stop", headers={"X-Diablo-Token": cfg.get("hub_token", "")},
                   json={"section": "", "persona": who or ""}, timeout=5, verify=tls.context())
    except httpx.HTTPError as error:
        log.warning("could not stop the hub's turn: %s", error)
    return len(dropped)


def control(cfg, text, desktop):
    """Speech control: Jev alone reads the line. {"act", "jev_ms", ...}; act None means it is
    no plain command. Straight from the desktop box when it can (voice/jevfast.py), through the hub
    for a thread line, which needs the hub's thread list. Nothing goes into the Diablo chat."""
    try:
        direct = jevfast.control(text, desktop)
    except Exception as error:
        log.warning("direct Jev failed, asking the hub: %s", error)
        direct = None
    if direct is not None:
        return direct
    response = httpx.post(
        f"{cfg['hub_url'].rstrip('/')}/v1/voice/control",
        headers={"X-Diablo-Token": cfg.get("hub_token", "")},
        json={"text": text, "desktop": desktop, "host": socket.gethostname()},
        timeout=10,
        verify=tls.context(),
    )
    response.raise_for_status()
    found = response.json()
    return found if isinstance(found, dict) else {}


def with_recent(desktop):
    """The desktop plus what Diablo just did by voice, which is what "it", "more" and
    "down to 40" are about."""
    return {**(desktop or {}), "recent": commands.recent_lines()}


def early_local(words, loop=False, named=True):
    """The ears' own mode words, read on the words so far: "dictate" (also with its text),
    "speech control" from a turn, a bare "stop" inside speech control. They end the turn at the
    first pause, so the chime answers at once instead of after the full quiet: on a box whose
    speech to text runs through the hub, "Diablo, dictate" sat waiting until he said it four
    times (2026-11-16). Inside speech control the name alone is one too: the request follows it."""
    if loop and bare_name(words):
        return {"local": "name"}
    if commands.wants_dictation(words):
        return {"local": "dictate"}
    if not loop and modules.on("live") and livedesk.wanted(words, named=named):
        return {"local": "live"}
    intent = commands.loop_intent(words, active=loop)
    if intent == ("stop" if loop else "start"):
        return {"local": intent}
    return None


def early_read(cfg, words, desktop, loop=False, named=True):
    """Jev on the words so far, for record()'s early end. None on any failure. desktop may be a
    callable, so a mode word never pays for reading the windows."""
    local = early_local(words, loop, named=named)
    if local is not None or interviewing():
        return local
    if callable(desktop):
        desktop = desktop()
    try:
        return control(cfg, words, with_recent(desktop))
    except Exception as error:
        log.debug("early Jev read failed: %s", error)
        return None


def note_control(tl, found):
    tl.note(hub={"jev_ms": found.get("jev_ms"), "brain_ms": found.get("hub_ms"),
                 "backend": f"control {found.get('path') or 'hub'}",
                 "model": f"jev {found.get('choice')} {found.get('confidence')}"})


def locked():
    """Whether this box's screen is locked, by the hub's own probe run here, locally.
    A voice in the room must not drive a locked desktop; unknown counts as locked, as the hub does."""
    try:
        from hub import lockguard

        return lockguard.enabled() and lockguard.decide("voice", lockguard.screen(target=socket.gethostname()))
    except Exception:
        return False


_SCREEN_LOCK = {"at": float("-inf"), "locked": False}


def live_locked():
    """Whether a live session may not start: the check a session ends on, so a start is never followed by a lock end."""
    now = time.monotonic()
    if now - _SCREEN_LOCK["at"] >= 1.0:
        from . import hands

        _SCREEN_LOCK.update(at=now, locked=hands.locked() is not False)
    return _SCREEN_LOCK["locked"] or locked()


def worked(tl):
    """Something was done on the desktop for a line: the desk shows the input field (voice/deskmode.py), and the
    line is kept in History, since nothing else will say it."""
    deskmode.touch(personas.named(tl.info.get("text")) or tl.info.get("persona") or ADDRESSED["persona"])
    if tl.live is not None:
        tl.live.keep = True


def quiet_error(why):
    """Shows a computer-control failure quietly on screen without speaking."""
    if not LIVE_STATE.get("active"):
        feedback.failed(why)
    path = deskmode.STATE_DIR / "live.json"
    try:
        cur = json.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError):
        cur = {}
    if not isinstance(cur, dict):
        cur = {}
    cur["ring"] = {"box": None, "name": str(why or "Couldn't finish that")[:60], "state": "failed"}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur))
        tmp.replace(path)
    except OSError:
        pass


def run_act(act, tl, cfg):
    """Runs a desktop act from the hub silently. Failures are shown quietly on screen, never spoken."""
    if locked():
        tl.note(outcome="refused, the screen is locked")
        quiet_error("Screen is locked")
        return ""
    started = time.monotonic()
    ok, why = commands.run(act)
    worked(tl)
    tl.mark("act_done")
    tl.note(act=act.get("action"), act_ms=round((time.monotonic() - started) * 1000),
            outcome=f"did: {act.get('did', act.get('action'))}" if ok else f"act failed: {why}")
    log.info("act %s %s in %.0f ms%s", act.get("action"), "done" if ok else "failed",
             (time.monotonic() - started) * 1000, "" if ok else f": {why}")
    if ok:
        if not LIVE_STATE.get("active"):
            if act.get("action") in ("undo", "go_back", "reopen_window"):
                feedback.back()
            else:
                feedback.done()
        return ""
    quiet_error(why)
    return ""


UNPASTED = vstate.STATE_DIR / "unpasted.jsonl"


def keep_unpasted(cfg, text, what):
    """Words he dictated or asked to have typed that could not be pasted are kept here at once,
    then go to the Diablo chat, so a broken clipboard or a hub that is down never loses them
    (2026-11-16: a whole dictation survived only in the log). In the chat they are a push of
    their own, never paired as the answer to whatever he asked last."""
    try:
        UNPASTED.parent.mkdir(parents=True, exist_ok=True)
        with UNPASTED.open("a") as out:
            out.write(json.dumps({"at": time.time(), "what": what, "text": text}) + "\n")
    except OSError:
        log.exception("could not keep the unpasted words: %s", text)

    def send():
        if not hubclient.post_message(cfg, "voice", "assistant", f"{what}, not pasted:\n\n{text}",
                                      meta={"kind": "unpasted", "section": "diablo", "pushed": True}):
            log.warning("the unpasted words did not reach the chat; they are in %s", UNPASTED)

    threading.Thread(target=send, name="unpasted", daemon=True).start()


def card_line(text, tl):
    """A command for the workout card on screen ("start the timer", "snooze this"): carried out at
    once, with the words to say, or None when no card is up or the line is not one."""
    card = modules.line(text)
    if card is None:
        return None
    words, answer = card
    tl.mark("act_done")
    tl.note(act=f"workout {answer.get('cmd')}", outcome=str(answer.get("said") or "")[:80])
    (feedback.failed if answer.get("said") in ("no_card", "unreachable") else feedback.done)()
    return words


BOTH = re.compile(r"\b(?:both of you|you two|the two of you|you both|you guys)\b", re.I)


def speaking_to(tl, text=""):
    """Who a line is for: whoever a plain "never mind" or goodbye names, both of them when he says so, else the
    one whose name opens it or the one the turn went to."""
    text = str(text or "")
    if BOTH.search(text):
        return list(personas.PERSONAS)
    said = personas.said(text) if DISMISS.match(text) or CANCEL.match(text) else []
    return said or [personas.named(text) or personas.valid(tl.info.get("persona")) or ADDRESSED["persona"]]


def local_line(mic, settings, vad, text, tl, speaker=None, since=None, tap=None, answer=False,
               went=False):
    """Lines the ears handle on their own: "never mind" while he thinks, "type ...", and
    "dictate". The words to say, or None when the line is not one of them. answer: the line answers
    a question he was just asked, so only an answer to the offer to read a long reply counts. went: he went on with the line before,
    so besides that he can only cancel it."""
    choice = long_choice(text)
    if choice:
        whole = LONG["text"]
        LONG.update(text="", at=0.0)
        tl.mark("act_done")
        if choice == "read":
            tl.note(act="read it all", outcome=f"read {len(whole)} characters", reads=LONG.get("client_id") or None)
            return spoken(whole, None)
        opened = open_chat(settings.get())
        tl.note(act="open the chat", outcome="opened History" if opened else "opening History failed")
        (feedback.done if opened else feedback.failed)()
        return ""
    if answer and not (went and CANCEL.match(text)):
        return None
    waits = [who for who in speaking_to(tl, text) if PENDING.size(who)]
    if waits and CANCEL.match(text):
        dropped = sum(cancel_thinking(settings.get(), who) for who in waits)
        thinking_changed()
        tl.note(outcome=f"cancelled {dropped} still thinking")
        feedback.back()
        return ""
    typed = commands.typed_words(text)
    if typed is not None:
        started = time.monotonic()
        ok, why = commands.type_text(typed)
        worked(tl)
        tl.mark("act_done")
        tl.note(act="type", act_ms=round((time.monotonic() - started) * 1000),
                outcome=f"typed {len(typed)} characters" if ok else f"typing failed: {why}")
        if ok:
            commands.remember("type", f"typed {typed[:40]}")
            feedback.done(f"Typed: {typed[:60]}")
            return ""
        keep_unpasted(settings.get(), typed, "Typed")
        quiet_error(why)
        return ""
    if duck.wants_sound_up(text):
        duck.DUCK.suspend(True)
        if duck.only_sound_up(text):
            tl.mark("act_done")
            tl.note(act="sound up", outcome="other sound left up for this conversation")
            feedback.done()
            return "I'll leave the sound up."
    start = commands.dictation_start(text)
    if start is not None:
        return dictate(mic, settings, vad, tl, speaker, first=start[0], ended=start[1], since=since, tap=tap)
    if commands.wants_animation(text):
        return animate(mic, settings, vad, tl, speaker, tap=tap)
    panel_kind = panel.intent(text)
    if panel_kind:
        words = panel.apply(panel_kind)
        tl.mark("act_done")
        tl.note(act=f"panel {panel_kind}", outcome=words[:80])
        feedback.done()
        return words
    wanted = textonly.intent(text)
    if wanted:
        return speak_or_show(settings, wanted, tl)
    quick_answer = quick.answer(text, settings.get())
    if quick_answer is not None:
        words, card = quick_answer
        tl.mark("act_done")
        tl.note(act=f"quick {card.get('kind') if card else 'none'}", outcome=words[:80])
        if card:
            presence.show(card.get("title"), card.get("big"), card.get("lines") or [], kind=card.get("kind", "quick"))
        return words
    level = commands.volume_target(text)
    if level is not None:
        ok, why = commands.set_volume(level)
        tl.mark("act_done")
        tl.note(act="volume_set", outcome=why)
        if ok:
            feedback.done()
            return ""
        quiet_error(why)
        return ""
    combo = commands.pressed_combo(text)
    if combo is not None:
        ok, why = commands.press(combo)
        tl.mark("act_done")
        tl.note(act="press", outcome=f"pressed {combo}" if ok else f"press failed: {why}")
        if ok:
            commands.remember("press", f"pressed {combo}")
            feedback.done(f"Pressed {combo}")
            return ""
        quiet_error(why)
        return ""
    tab = commands.tab_name(text)
    if tab is not None:
        ok, why = commands.browser_tab(tab)
        tl.mark("act_done")
        tl.note(act="browser_tab", outcome=why)
        if ok:
            feedback.done(why)
            return ""
        quiet_error(why)
        return ""
    return None


ANIMATE_MAX_S = 300.0


def _cut_before(audio, text, keep_words):
    """The piece's audio up to where word number `keep_words` of `text` starts, found by the
    aligner; by the share of the words when the aligner cannot read it."""
    from . import mouth

    with tempfile.TemporaryDirectory(prefix="animate-") as tmp:
        clip = Path(tmp) / "piece.wav"
        stt.write_wav(audio, wake.RATE, clip)
        measured = mouth._aligner.measure(text, clip.read_bytes())
    at = None
    if measured:
        at = next((s for s in measured[1][keep_words:] if s is not None), None)
    if at is None:
        at = len(audio) / wake.RATE * keep_words / max(1, len(text.split()))
    return audio[: max(0, int((at - 0.08) * wake.RATE))]


TAKE_GAP_S = 0.25


def _render_take(pieces):
    """diablo-act on a take, then a card that plays it beside the cursor. Runs on a thread.

    The take goes through the same pipeline as diablo-act: Whisper finds the language of
    each stretch (English, Danish, Spanish or Japanese), each stretch is aligned on its own
    in that language, and the cues are shifted into place."""
    from . import act

    try:
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="animate-") as tmp:
            tmp = Path(tmp)
            gap = np.zeros(int(TAKE_GAP_S * wake.RATE), dtype=np.float32)
            joined = np.concatenate([part for audio, _ in pieces for part in (audio, gap)][:-1])
            stt.write_wav(joined, wake.RATE, tmp / "take.wav")
            wav = tmp / "take-24k.wav"
            act.to_wav(tmp / "take.wav", wav)
            try:
                segments = act.transcribe(wav, "auto")
            except RuntimeError as error:
                # no Whisper: the words the ears heard, as English
                log.warning("animate: %s, using the ears' words", error)
                segments = act.transcribe(wav, "en", " ".join(words for _, words in pieces))
            face, looks, text = act.measure(wav, segments)
            out = act.make(wav, text, act.out_path(), face, looks, size=720)
        log.info("animate: %s in %.1f s", out, time.monotonic() - started)
        presence.show("Your take", "", [text[:160]], kind="video", ttl=180, video=str(out))
        feedback.done()
    except Exception:
        log.exception("animate: rendering the take failed")
        feedback.failed()


def animate(mic, settings, vad, tl, speaker=None, tap=None):
    """"Animate me": a beep, Marcus talks until "I'm done", a beep, he hears the last word,
    and the take comes back as Diablo acting it out, in a card beside the cursor."""
    tl.drop_live()
    cfg = dict(settings.get())
    if speaker is not None:
        speaker.say("Sir, wait for the beep.", cfg, interruptible=False)
    cfg.update({"ears.adaptive": "0", "ears.turn_max_s": DICTATION_PIECE_MAX_S,
                "ears.silence_s": cfg.get("ears.dictation_pause_s") or DICTATION_PAUSE_S})
    log.info("animate: recording")
    set_state("listening", holding=False, dictation=True)
    feedback.dictation(True)
    tl.mark("animate_start")
    pieces, ended = [], False
    began = after = last = time.monotonic()
    while (listening() and time.monotonic() - last < DICTATION_IDLE_S
           and time.monotonic() - began < ANIMATE_MAX_S):
        audio, spoke = record(mic, cfg, after, vad, no_speech_s=10, judge=own_voice(cfg, tap))
        after = time.monotonic()
        if not spoke:
            continue
        last = time.monotonic()
        ok, voice = talk_ok(audio, cfg)
        if not ok:
            log.info("animate: piece refused, not his voice (%.3f)", voice)
            continue
        try:
            text = transcribe(audio, cfg)
        except Exception as error:
            log.warning("animate: speech to text failed: %s", error)
            continue
        if stt.is_noise(text):
            continue
        ended, words = commands.animation_end(text)
        if ended:
            if words:
                pieces.append((_cut_before(audio, text, len(words.split())), words))
            break
        pieces.append((audio, text))
        feedback.piece()
    tl.mark("animate_end")
    feedback.dictation(False)
    set_state("thinking", dictation=False)
    text = " ".join(words for _, words in pieces).strip()
    tl.note(animate_pieces=len(pieces), animate_words=len(text.split()), animate_ended=ended)
    if not text:
        tl.note(outcome="animate: nothing recorded")
        feedback.failed()
        return "I didn't catch anything, sir."
    threading.Thread(target=_render_take, args=(pieces,), daemon=True, name="animate").start()
    tl.mark("act_done")
    tl.note(act="animate", outcome=f"take of {len(text.split())} words, rendering")
    last_word = text.split()[-1].strip(".,!?;:\"'")
    return f"Got it. Your last word was {last_word}."


def dictate(mic, settings, vad, tl, speaker=None, first="", ended=False, since=None, tap=None):
    """Talk until "dictation done", or a bare "stop" or "that's all", then the whole of it is
    typed where the focus was.

    Each pause closes a piece, which is checked against his voice and turned to text at
    once, so the end phrase is seen as soon as it is said. Nothing goes to the hub. first is
    what he said in the same breath as "dictate", and ended that it already closed there:
    "dictate hello there, dictation done" types at once. since is where the line that started
    it stopped reading the mic, so words he goes straight on with are not lost."""
    line = caught.Line(kind="dictation", persona=tl.info.get("persona") or ADDRESSED["persona"])
    line.settle(first)
    tl.drop_live()
    try:
        return _dictate(mic, settings, vad, tl, speaker, first, ended, since, tap, line)
    finally:
        line.done()


def _dictate(mic, settings, vad, tl, speaker, first, ended, since, tap, line):
    cfg = dict(settings.get())
    cfg.update({"ears.adaptive": "0", "ears.turn_max_s": DICTATION_PIECE_MAX_S,
                "ears.silence_s": cfg.get("ears.dictation_pause_s") or DICTATION_PAUSE_S})
    windows = commands.desktop_state()["windows"]
    focused = next((w for w in windows if w["focused"]), None)
    focus = focused["address"] if focused else None
    into = (focused or {}).get("class") or "the window you are in"
    pieces = [first] if first else []
    log.info("dictation on%s", f", first piece: {first}" if first else "")
    set_state("listening", holding=False, dictation=True)
    if not ended:
        feedback.dictation(True)
    tl.mark("dictation_start")
    after = last = time.monotonic()
    if since is not None and 0 <= after - since < DICTATION_CATCH_S:
        after = since
    while not ended and listening() and time.monotonic() - last < DICTATION_IDLE_S:
        line.settle(" ".join(pieces))
        heard = record(mic, cfg, after, vad, no_speech_s=10, judge=own_voice(cfg, tap), line=line)
        after = time.monotonic()
        audio, spoke = heard
        if not spoke:
            continue
        last = time.monotonic()
        ok, voice = talk_ok(audio, cfg)
        if not ok:
            log.info("dictation: piece refused, voice %.3f", voice)
            continue
        try:
            text = transcribe(audio, cfg)
        except Exception as error:
            log.warning("dictation: speech to text failed: %s", error)
            continue
        if stt.is_noise(text):
            continue
        if commands.leaves_mode(text):
            log.info("dictation: %r ends it", text)
            ended = True
            break
        ended, words = commands.dictation_end(text)
        if words:
            pieces.append(words)
            log.info("dictation piece: %s", words)
            if not ended:
                feedback.piece()
        if ended:
            break
    tl.mark("dictation_end")
    set_state("thinking", dictation=False)
    text = " ".join(pieces).strip()
    tl.note(dictation_pieces=len(pieces), dictation_chars=len(text), dictation_ended=ended)
    if not text:
        tl.note(outcome="dictation: nothing to type")
        feedback.failed()
        return ""
    now = next((w["address"] for w in commands.desktop_state()["windows"] if w["focused"]), None)
    if focus and now != focus:
        commands._focus(focus)
    started = time.monotonic()
    ok, why = commands.type_text(text)
    tl.mark("act_done")
    tl.note(act="dictation", act_ms=round((time.monotonic() - started) * 1000),
            outcome=f"dictated {len(text)} characters" if ok else f"typing failed: {why}")
    if ok:
        commands.remember("dictation", f"dictated {len(text.split())} words")
        feedback.dictation(False)
        return ""
    keep_unpasted(cfg, text, "Dictated")
    feedback.failed()
    return f"That didn't work: {why}. The words are in the chat."


def beat_on(cfg):
    return str(cfg.get("ears.beat", "1") if hasattr(cfg, "get") else "1").strip().lower() not in ("0", "off", "false", "no")


def beat_for(speaker, cfg, tl):
    """on_brain for answer_words: the moment Claude has the turn, a short cached line from the
    phrase bank plays at once, on a thread of its own so the answer keeps streaming in. Nothing
    plays when another turn is in flight, he is already speaking, or ears.beat is 0."""

    def beat():
        who = speaking_as(tl)
        if speaker is None or not beat_on(cfg) or not textonly.speaks(cfg) or PENDING.size(who) > 1 or speaker.speaking or PENDING.floor.speaking \
                or vstate.is_muted():
            return ""
        cached = phrases.pick(personas.voiced(cfg, who), "beat")
        if not cached:
            return ""
        said, wav = cached

        def play():
            try:
                speaker.play_wav(wav, on_heard=lambda: tl.mark("beat_audio"))
            except Exception:
                log.exception("the beat failed")

        threading.Thread(target=play, daemon=True, name="beat").start()
        return said

    return beat


def speaks_direct(cfg):
    """A direct change (a light, a window) is silent unless ears.speak_direct is on."""
    return str(cfg.get("ears.speak_direct") or "0").strip().lower() in ("1", "on", "true", "yes")


def headed(head, tl):
    """What ask() is told of a head start, with how far ahead it was kept on the turn's timeline."""
    now = time.monotonic()
    tl.note(head_start={"ahead_ms": round((now - head.began) * 1000),
                        "said_ms": round((now - head.said_at) * 1000) if head.said_at is not None else None})
    ended = tl.points.get("speech_end")
    return {"head": head, "ended_ms_ago": max(0, round((tl.clock() - tl.t0) * 1000) - ended) if ended is not None else None}


def answer_words(cfg, text, context, shot, desktop, tl=None, on_say=None, on_brain=None, on_work=None, on_expect=None,
                 answering=None, practised="", readings=(), on_cover=None, on_fold=None, continues=None, silent=None, beside="", head=None):
    """The words to say for one heard line, after running any desktop act. Empty: say nothing. beside: what was caught of a
    line a crash cut off, which goes to the hub with this one. head: the head start it has."""
    tl = tl or timeline.Timeline()
    if silent is None:
        silent = deskmode.is_action_order(text) and answering is None
    if silent:
        on_say = None
        on_brain = None
        on_expect = None
    named = personas.named(text)
    if named and (answering is None or opens_request(text)):
        # "Milim, ..." after a Diablo turn: her turn, so an answer spoken later is in her voice.
        goes_to(tl, named)
    tl.mark("hub_sent")
    room, most = say_room()
    LONG.update(text="", at=0.0)
    first, heard = [], []
    held, beat, led = [], [], []

    def fits(rest=""):
        said = [words for words in first + held if words not in led]
        return len(" ".join(part for part in [*said, rest] if part)) <= most

    def say_held():
        for words in held:
            first.append(words)
            on_say(words)

    def heard_brain():
        tl.mark("brain_back")
        if on_brain is None or first or beat:
            return
        said = on_brain()
        if said:
            beat.append(said)
            tl.note(beat=said)

    def heard_first(line, intro=False):
        if intro:
            # The intro line is timed on its own, so first_sentence still times the answer.
            tl.mark("intro_back")
        else:
            tl.mark("ack_back")
            tl.mark("first_sentence")
        heard.append(line)
        words = spoken(line.strip(), None)
        if words and beat and len(heard) == 1:
            # The beat said "very well" already; "On it, checking now" goes on with "Checking now".
            words = cues.after(words, phrases.after_beat(words))
            if not words:
                tl.note(ack_skipped=line[:120])
        if not words:
            return
        if intro:
            tl.note(intro=words)
            led.append(words)
        if held or sum(len(w) + 1 for w in first) + len(words) > room:
            held.append(words)
            return
        first.append(words)
        on_say(words)

    def heard_persona(persona):
        persona = personas.valid(persona)
        if persona:
            goes_to(tl, persona)

    client_id = tl.live.hand_over() if tl.live is not None else f"ears-{uuid.uuid4()}"
    tl.note(client_id=client_id)
    try:
        found = ask(cfg, text, context, shot, desktop, client_id=client_id,
                    **({"answering": answering} if answering else {}),
                    **({"continues": continues} if continues else {}),
                    **({"caught_line": beside} if beside else {}),
                    **({"voice": UNCHECKED} if tl.info.get("unchecked") else {}),
                    **(headed(head, tl) if head is not None else {}),
                    **({"practised": practised, "heard": readings} if practised else {}),
                    on_say=heard_first if on_say is not None else None,
                    **({"on_brain": heard_brain} if on_say is not None and on_brain is not None else {}),
                    **({"on_work": on_work} if on_say is not None and on_work is not None else {}),
                    **({"on_expect": on_expect} if on_say is not None and on_expect is not None else {}),
                    **({"on_intro": lambda line: heard_first(line, intro=True)} if on_say is not None else {}),
                    **({"on_persona": heard_persona} if on_say is not None else {}),
                    **({"on_cover": on_cover} if on_say is not None and on_cover is not None else {}))
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hub chat failed: %s", error)
        caught.handled(client_id)
        if beside:
            hold_cut_again(beside)
        if on_cover is not None:
            on_cover([])
        if fits():
            say_held()
        else:
            tl.note(unread=True)
        tl.mark("hub_back")
        tl.note(outcome="hub unreachable")
        if silent:
            quiet_error("Could not reach hub")
            return ""
        return hubaway.line() if isinstance(error, httpx.TransportError) else "I can't reach my hub right now."
    tl.mark("hub_back")
    heard_persona(found.get("persona"))
    show_visuals(cfg, tl, found)
    interview_from(found)
    tl.topic = next((floor.topic(each.get("title")) for each in found.get("threads") or [] if isinstance(each, dict)), "")
    tl.note(hub=found.get("timing"), backend=found.get("backend"))
    if found.get("reply"):
        tl.note(written=str(found["reply"])[:4000])
    if practice.keep(found) and found.get("backend") == practice.KIND:
        # Practice answers itself: its words are said by voice/practice.py, not as a reply.
        tl.note(outcome=f"practice: {found.get('verdict') or ''}")
        return ""
    if "answered_by" in found:
        log.info("%r is answered with the line before it", text[:80])
        tl.note(outcome="answered with the line before")
        tl.mark("end")
        tl.save()
        if on_fold is not None:
            on_fold()
        return ""
    act = found.get("act")
    if isinstance(act, dict):
        run_act(act, tl, cfg)
        return ""
    if silent:
        if found.get("failed"):
            quiet_error(str(found.get("reply") or "Couldn't finish that"))
        tl.note(outcome="computer order done silently")
        return ""
    if found.get("backend") == "direct" and not speaks_direct(cfg):
        log.info("direct: %s", str(found.get("reply") or "")[:200])
        feedback.done(str(found.get("reply") or "Done").replace(", sir.", "").rstrip("."))
        tl.note(outcome=f"direct: {str(found.get('reply') or '')[:80]}")
        return ""
    reply = cues.Line(found.get("reply") or "", found.get("expressive"))
    if on_cover is not None and (found.get("failed") or not reply.strip()):
        on_cover([])
    if first and found.get("spoken_first"):
        # The first line is said already; only the rest is left, never the first line again.
        reply = cues.Line(found.get("rest") or "", found.get("rest_expressive"))
        tl.note(ack=first[0][:200])
    if reply.startswith("That failed: stopped"):
        # Cancelled on purpose ("never mind", a new request): nothing to say about it.
        tl.note(outcome="stopped")
        return ""
    if heard:
        reply = sentences.unsaid(reply, heard + first)
    tl.note(outcome=f"answered by {found.get('backend') or 'the hub'}")
    reply, say = question_said(found, reply)
    tl.asks = str(say or "")
    long = textonly.speaks(cfg) and not fits(spoken(reply, None))
    if long:
        tl.note(unread=True)
    if long and not say:
        whole = cues.Line(found.get("reply") or "", found.get("expressive"))
        line = sum_up(cfg, whole, " ".join(first), found.get("persona") or tl.info.get("persona"), tl)
        if line:
            tl.long = {"text": whole, "client_id": client_id}
            # The window opens after the offer however it ends, and however the line is split to say.
            tl.asks = sentences_of(line)[-1]
            return line
    if not long:
        say_held()
        return said_aloud(reply, say, None)
    left = room - sum(len(w) + 1 for w in first)
    begun = any(words not in led for words in first)
    if held and not begun:
        # Its one long line was held back for the sum-up that failed, so its opening is said instead.
        reply, left = cues.Line(found.get("reply") or "", found.get("expressive")), room
    return said_aloud(REST_IN_CHAT if held and begun else reply, say, left)


def show_visuals(cfg, tl, found):
    """The pictures and objects of the answer (hub/visuals.py) onto its reply card, fetched and written out
    beside the answer so its first line is never held for them. An answer with nothing to say, only a picture,
    gets a card for them alone."""
    shown, turn = found.get("visuals"), tl.info.get("client_id")
    if not shown or not turn:
        return

    def run():
        try:
            ready = visuals.ready(cfg, shown)
            if ready and not presence.attach(turn, ready) and not spoken(found.get("reply") or "", None):
                persona = personas.valid(found.get("persona")) or personas.DIABLO
                presence.show(personas.name(persona), kind="reply", ttl=presence.VISUAL_TTL_S, persona=persona, turn=turn)
        except Exception:
            log.exception("the answer's visuals could not be shown")
    threading.Thread(target=run, name="visuals", daemon=True).start()


LONG = {"text": "", "at": 0.0, "client_id": ""}
REST_IN_CHAT = "The rest is in the chat."


def sentences_of(line):
    return [part for part in re.split(r"(?<=[.!?])\s+", str(line or "").strip()) if part] or [""]


def sum_up(cfg, text, said="", persona="", tl=None):
    """What to say for a reply too long to read aloud, from the hub: that it ran long, the gist, and
    the offer to read it all or open the chat. Empty when the hub could not, so the reply is cut."""
    try:
        response = httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/voice/sum-up",
                              headers={"X-Diablo-Token": cfg.get("hub_token", "")},
                              json={"text": text, "said": said, "persona": persona or ""}, timeout=SUM_UP_TIMEOUT_S, verify=tls.context())
        response.raise_for_status()
        found = response.json() or {}
    except (httpx.HTTPError, ValueError) as error:
        log.warning("sum-up failed: %s", error)
        found = {}
    line = " ".join(str(found.get("say") or "").split())
    if tl is not None:
        tl.note(sum_up=found.get("ms"), sum_up_chars=len(text), summed=bool(line))
    return line


# Answers to "shall I read it all, or open the chat?": whole short lines only, so a request that only
# shares a word ("read my mail", "open the browser history") still goes to the hub.
_POLITE = r"(?:(?:yes|yeah|yep|sure|ok(?:ay)?|please|just|go ahead and|you can|can you|could you)\W+)*"
_END = r"(?:\W+(?:please|then|thanks?|thank you|sir|" + NAME_WORDS + r"))*\W*$"
READ_ALL = re.compile(r"^\W*" + _POLITE + r"(?:(?:read|say)(?:\W+(?:me|it|that|the|whole|entire|thing|all|of|everything|out|in|full|loud|aloud)){1,5}"
                      r"|read|go on|continue|the whole thing|all of it|read it)" + _END, re.I)
OPEN_CHAT = re.compile(r"^\W*" + _POLITE + r"(?:open|show|pull up|bring up)(?:\W+(?:me|it|up|the|chat|history|for)){1,5}" + _END, re.I)
LONG_MAX_WORDS = 10


def long_choice(text):
    """"read" or "open" when the line answers the offer after a sum-up still fresh, else ""."""
    if not LONG["text"] or time.monotonic() - LONG["at"] > LONG_KEEP_S:
        return ""
    words = " ".join(str(text or "").split())
    if not words or len(words.split()) > LONG_MAX_WORDS:
        return ""
    if OPEN_CHAT.match(words):
        return "open"
    if READ_ALL.match(words):
        return "read"
    return ""


def heard_line(text):
    """Any line that does not answer the offer after a sum-up ends the offer."""
    if not long_choice(text):
        LONG.update(text="", at=0.0)


def open_chat(cfg):
    """Opens the central card on History, where the whole reply is. True when the hub took it."""
    try:
        httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/screen/open", headers={"X-Diablo-Token": cfg.get("hub_token", "")},
                   json={"page": "history"}, timeout=10, verify=tls.context()).raise_for_status()
        return True
    except httpx.HTTPError as error:
        log.warning("opening the chat failed: %s", error)
        return False


def said_aloud(reply, say=None, limit=SPOKEN_CHARS):
    """The words to speak: the reply cut to a few sentences, then a question Diablo asked with its
    numbered options in full, so the options are never cut off. limit is what is left of
    SPOKEN_CHARS after the lines already streamed."""
    words = spoken((reply or "").strip(), limit)
    if say and str(say).strip():
        return cues.join([words, spoken(say, None) if isinstance(say, cues.Line) else " ".join(say.split())])
    return words


def spoken(reply, limit=SPOKEN_CHARS):
    """The part of a reply worth saying aloud: no code, no links, a few sentences at most, or all of
    it with limit None. Its expression cues (hub/cues.py) stay beside it, but a reply that is cut, or
    that shows a cue in backticks, goes without. Under a limit lowered by lines already said, only whole sentences go before
    "the rest is in the chat", the cut used when the hub could not sum it up."""
    text = unmarked(str(reply))
    if not re.search(r"\w", text):
        return ""
    if isinstance(reply, cues.Line) and (limit is None or len(text) <= limit):
        acted = cues.Line(text, " ".join(cues.between(reply.expressive, unmarked).split()))
        return acted if cues.used(acted) == cues.used(reply) else text
    if limit is None or len(text) <= limit:
        return text
    cut = text[:max(limit, 0)]
    end = burst.stop_in(cut + " ", len(cut))
    if end > min(100, limit // 2):
        cut = cut[:end]
    elif limit < SPOKEN_CHARS:
        cut = ""
    return f"{cut} The rest is in the chat.".strip()


def unmarked(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = hubvisuals.unspoken(text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_#>|]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


class Settings:
    """Config plus the hub's live settings (the voice, the TTS key), refreshed each minute."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.live = dict(cfg)
        self.at = None
        self._fetching = threading.Lock()

    def _refresh(self):
        try:
            fetched = hubclient.get_settings(self.cfg)
            if fetched:
                self.live = {**self.cfg, **fetched}
        except Exception:
            log.exception("hub settings refresh failed")
        finally:
            self.at = time.monotonic()
            self._fetching.release()

    def put(self, key, value):
        """A setting the hub has just taken, known here before the next refresh."""
        self.live = {**self.live, key: value}

    def get(self):
        """The first call waits for the hub; later ones never do, a stale copy refreshes
        in the background, since a wake check reads these and the hub can take seconds."""
        stale = self.at is None or time.monotonic() - self.at > 60
        if stale and self._fetching.acquire(blocking=False):
            if self.at is None:
                self._refresh()
            else:
                threading.Thread(target=self._refresh, name="settings", daemon=True).start()
        return self.live


def speaker_ok(audio, cfg, slack=0.0, word=None):
    """(passed, score) against the print of how he says the name that woke the ears. Passes when
    the check is off or cannot run."""
    if str(cfg.get("ears_speaker_check", "1")).lower() in ("0", "false", "no", "off"):
        return True, None
    minimum = wake.meta(word).get("speaker_min")
    if minimum is None:
        return True, None
    score = wake.speaker_score(audio, word)
    if score is None:
        return True, None
    return score >= minimum - slack, score


def name_ok(audio, cfg, word=None):
    """(passed, score) for the name that woke the ears: the bare bar, whatever the speakers play."""
    return speaker_ok(audio, cfg, word=word)


def untold(cfg, voice):
    """Whether his voice is checked here and this line was too short for it, or the check was held up."""
    return voice is None and str(cfg.get("ears_speaker_check", "1")).lower() not in ("0", "false", "no", "off") and wake.meta().get("talk_min") is not None


def talk_ok(audio, cfg, slack=0.0):
    """(passed, score) for the request, against the print from his dictations."""
    if str(cfg.get("ears_speaker_check", "1")).lower() in ("0", "false", "no", "off"):
        return True, None
    minimum = wake.meta().get("talk_min")
    if minimum is None:
        return True, None
    score = wake.talk_score(audio)
    if score is None:
        return True, None
    return score >= minimum - slack, score


# Music in the mic drags his voiceprint down: wakes with Spotify on scored 0.753 and 0.738
# against a 0.754 minimum (2026-11-11). When the speakers carried sound in the 2 s before the
# name, that turn's request check gets the barge-in slack, since the clip is him mixed with that
# sound (a gvoice rule may only dim it, and a pause lands after his first words). The window
# ends at the name, so Diablo's own chimes never count. MUSIC_RMS is well under music at any
# listening level (0.16 with Spotify on) and over a silent sink.
#
# The name that wakes the ears gets no slack (name_ok); the name over his reply keeps
# BARGE_SLACK, since there the mic holds Diablo's own voice too. On 2026-12-10 a YouTube video woke Milim at 0.997
# with a voice of 0.760 against her 0.815, let in by the slack, and "I think." was too short for
# the request check. Every wake in the journal that needed the slack (6 of 234, 2026-12-02 to
# 12-10) was the video or the music, and every real call made with sound playing cleared the
# bare bar, the lowest by 0.034. Rescored with the current prints, none of his 296 kept calls
# sits under the bar except the two that were the video. The Spotify calls of 2026-11-11 were
# scored against older prints; a call refused under loud music logs "wake ... refused, voice".
MUSIC_RMS = 0.01


def sound_slack(tap, since=None, until=None, seconds=2.0):
    """BARGE_SLACK when the speakers played sound in the window, else 0."""
    try:
        loud = tap is not None and tap.level(seconds=seconds, since=since, until=until) >= MUSIC_RMS
    except Exception:
        loud = False
    return BARGE_SLACK if loud else 0.0


def own_voice(cfg, tap=None, slack=0.0, mine=None):
    """Whose talk a recording holds (voice/ownvoice.py), or None when that is off: only his
    keeps the turn open, with the slack sound_slack gives while the speakers play. mine is the print of
    his voice in the line this one goes on from."""
    return ownvoice.for_turn(cfg, slack=slack, sound=lambda since, until: sound_slack(tap, since=since, until=until),
                             **({"mine": mine} if mine is not None else {}))


def listen_on(cfg, vad, heard, judge, tl):
    """Listens on after a line that was just sent, for him going on without the name (voice/goeson.py). Only
    with a print of his voice to hold it against, and not in an interview, where each line is an answer."""
    mine = getattr(getattr(judge, "verdict", None), "mine", None)
    if mine is None or heard.until is None or interviewing():
        return
    GOING.open(vad, heard.until, endturn.Policy.from_cfg(cfg).go_on_s, tl, mine)


def talking_on(mic, cfg):
    """Whether the blocks the mic holds already have him going on."""
    waiting = getattr(mic, "waiting", None)
    if not GOING.active or waiting is None:
        return False
    return GOING.glance([(stamp, block, ownsound.gated(cfg, stamp)) for stamp, block in waiting()])


def went_on(cfg, dictation=None):
    """What he went on to say once it is surely his, for turn(went=...), else None. Talk on a call or to guests
    is to the people there, and a dictation is for the window he dictates into."""
    clip = GOING.clip()
    if clip is None:
        return None
    if among_people(dictation):
        GOING.close()
        return None
    his = ownvoice.surely_his(clip, GOING.mine)
    if not GOING.settle(his):
        if not GOING.active:
            log.info("talk after his line let go, %s", "too short to know the voice" if his is None else "not surely his")
        return None
    return GOING.take()


def live_words(cfg, tl, slack=0.0, **more):
    """His words on the screens while he says them (voice/livewords.py), kept on the turn's Timeline so
    they end with it: answer_words hands them to the chat request, and after anything else the hub keeps them unless they
    were noise or somebody else's."""
    coached = more.get("section") == "practice" or practice.coached(cfg.get)
    persona = tl.info.get("persona") or ADDRESSED["persona"]
    tl.live = livewords.LiveWords(cfg, persona=persona, coach=coached, **more)
    tl.live.caught = caught.Line(tl.live.id, kind=str(tl.info.get("kind") or "wake"), persona=persona, slack=slack)
    return tl.live


def into_field(tl, text):
    """The full transcription of a line, into the input field when it shows there."""
    if tl.live is not None and tl.live.section != "practice":
        deskmode.said(tl.live.id, text, personas.named(text) or tl.info.get("persona") or ADDRESSED["persona"])


def on_card(tl, reply):
    """Whether a reply is shown as a card: not while he works the computer by voice and it only says that what he
    ordered was done."""
    return not (deskmode.plain_done((tl.info if tl is not None else {}).get("text"), reply) and deskmode.on())


def notify_untrained():
    """One quiet pointer per boot that he can learn the name, never a nag."""
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    try:
        if NOTIFIED.read_text().strip() == boot:
            return
    except OSError:
        pass
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    NOTIFIED.write_text(boot)
    ok, why = platform.act("notify", "send", "Diablo can learn his name",
                           "Open Diablo, then Settings, then Voice. About three minutes, and he answers when you say Diablo.",
                           app="Diablo", icon="diablo")
    if not ok:
        log.info("no note that he can learn the name: %s", why)


def dismissed(text, early=None):
    """He sent Diablo away: a plain goodbye matched here at once, or a line that may be one, which
    Jev reads first ("I said go away" is, "how would I make someone go away" is not)."""
    words = " ".join(str(text or "").split())
    if DISMISS.match(words):
        return True
    if not MAYBE_AWAY.search(words):
        return False
    try:
        found = jevfast.ask(f"{owner.called()} said this line out loud to Diablo, his voice assistant: " + words[:600],
                            AWAY_QUESTION, origin="jev away")
    except Exception as error:
        log.debug("Jev's away read failed: %s", error)
        return False
    return bool(found) and found.get("away") == "away" and found.get("away_confidence", 0) >= AWAY_SURE


def misfired(text):
    """He says the wake was not him: a short line like "I didn't say it" or "the video did"."""
    words = " ".join(str(text or "").split())
    return 0 < len(words.split()) <= MISFIRE_MAX_WORDS and bool(MISFIRE.match(words))


# What a turn's timeline says about the wake that started it: a misfire, his real call, or unsure.
MISFIRE_OUTCOMES = ("heard nothing", "noise", "misfire")
UNSURE_OUTCOMES = ("speech to text failed", "failed")


def wake_label(info):
    """"neg" when nothing came after the name or he said it was not him, "pos" when he spoke to
    Diablo (a request, "never mind" and "dismiss" included), None when the turn cannot tell."""
    outcome = str(info.get("outcome") or "")
    if outcome in MISFIRE_OUTCOMES:
        return "neg"
    if outcome in UNSURE_OUTCOMES or outcome.startswith("refused"):
        return None
    return "pos" if info.get("text") else None


HUSH = re.compile(r"\b(?:shut up|quiet|hush|silence|stop talking)\b", re.I)


def dismiss(cfg, speaker, tl):
    """Sent away, whoever of the two he said it to: what that one was still working on or about to say is
    dropped, their practice ends, then a cached goodbye in their voice, their reply cards off the screen, and
    back to sleep. What the other one has to say is kept."""
    away = speaking_to(tl, tl.info.get("text"))
    if personas.valid((practice.WAITING.item or {}).get("persona")) in (None, *away) and practice.WAITING.drop():
        hubclient.practice_stop(cfg)
    REPLIED.clear()
    new_reply()
    for who in away:
        if PENDING.size(who):
            try:
                cancel_thinking(cfg, who)
            except Exception:
                log.exception("could not stop what he was working on")
    if HUSH.search(str(tl.info.get("text") or "")):
        for job in PENDING.drop_all(cut=True):
            close(job["tl"])
    thinking_changed()
    tl.note(outcome="dismissed")
    if not STICKY.get("loop"):
        deskmode.end()
    log.info("dismissed %s", " and ".join(away))
    try:
        for who in away:
            presence.clear("reply", who)
    except Exception:
        log.exception("could not clear the reply cards")
    try:
        tour.Screen(cfg).clear_marks()
    except Exception:
        log.exception("could not clear the marks")
    cached = phrases.pick(personas.voiced(cfg, away[0]), "bye") if speaker is not None and textonly.speaks(cfg) else None
    if cached:
        said, wav = cached
        spoke(tl, said)
        PENDING.floor.begin(away[0])
        try:
            speaker.play_wav(wav)
        except Exception:
            log.exception("the goodbye failed")
        finally:
            PENDING.floor.over(away[0])
    else:
        chime.play("done")
    set_state("asleep")
    return False


def tour_line(mic, speaker, cfg, detector, tap, tl, text):
    """The tour, run here from its script: the cut flag when the line was about it, else None."""
    reply = tour.answer(text)
    if tour.wanted(text) or reply == "yes":
        return run_tour(mic, speaker, cfg, detector, tap, tl)
    if reply == "no":
        tl.note(outcome="tour declined")
        return say_answer(mic, speaker, tour.DECLINED, cfg, detector, tap, tl)
    if tour.asked(text):
        tl.note(outcome="tour offered")
        tour.offer()
        return say_answer(mic, speaker, tour.OFFER, cfg, detector, tap, tl)
    return None


def run_tour(mic, speaker, cfg, detector, tap, tl):
    tl.drop_live()
    tl.note(outcome="tour")
    log.info("tour")
    controls = {}
    reading = threading.Thread(target=lambda: controls.update(found=tour.find_target()), daemon=True)
    reading.start()

    def target():
        reading.join(timeout=8.0)
        return controls.get("found")

    script = tour.lines(cfg, target, spoken=lambda line: spoke(tl, line))
    if detector is None:
        speaker.say_stream(script, cfg)
        cut = False
    else:
        cut = speak_until_named(mic, speaker, script, cfg, detector, tap, tl)
    if cut:
        tour.Screen(cfg).clear_marks()
        from . import panel

        panel.apply("close")
        return True
    REPLIED.set()
    return False


def follow_up_s(cfg):
    try:
        return max(float(cfg.get("ears.follow_s", FOLLOW_UP_S)), 0.0)
    except (TypeError, ValueError):
        return FOLLOW_UP_S


def question_follow_s(cfg):
    try:
        return max(float(cfg.get("ears.question_follow_s", QUESTION_FOLLOW_S)), 0.0)
    except (TypeError, ValueError):
        return QUESTION_FOLLOW_S


def open_window_s(cfg):
    """Seconds the mic stays open for him without the name, 0 while that is off."""
    return question_follow_s(cfg) if follow_up_s(cfg) else 0.0


ASKED = {"text": "", "raw": ""}
# The question the open window was reopened for: what he was asked, the reply it was said in, who
# asked it and when the window opened. The line heard in that window is his answer to it, and only
# that line: a quick path never fires on it unless a name opens it (hub/answerwindow.py).
OPEN_QUESTION = {"question": "", "said": "", "persona": None, "at": 0.0}


def _plain(text):
    return " ".join(re.findall(r"[a-z0-9']+", str(text or "").lower()))


def asking(say):
    """Keeps the ask_user question the hub sent to be read aloud, so the window opens after it."""
    ASKED["text"] = _plain(say)
    ASKED["raw"] = " ".join(str(say or "").split())


def bring(tl):
    """What an answer asks him, and the offer to read the rest of it, count from the moment it is said."""
    if tl is None or tl.asks is None:
        return
    asking(tl.asks)
    if tl.asks_end:
        ASKED["text"] = _plain(burst.lines_of(tl.asks_end)[-1])
    if tl.long:
        LONG.update(tl.long, at=time.monotonic())


def asker(asked):
    """Who asked the question the window opens for, so his answer goes to them, whoever he called last."""
    if asked:
        return LAST_LINE.get("who")
    return next((getattr(line, "who", None) for _, line in reversed(REPLY_LINES) if asks(line)), None)


def hold_question(asked="", who=None):
    """Keeps the question the window opens for: the ask_user question when there was one, else every
    sentence of the reply that asked him something, and the reply itself for the names in it."""
    now = time.monotonic()
    said = " ".join(line for at, line in REPLY_LINES
                    if now - at <= QUESTION_KEEP_S and getattr(line, "who", None) in (None, who))
    if asked and asked not in said:
        said = f"{said} {asked}".strip()
    question = asked or " ".join(part for part in sentences_of(said) if asks(part))
    OPEN_QUESTION.update(question=question, said=said, persona=who or ADDRESSED["persona"], at=now)


def answer_window(window):
    """The question a follow-up turn answers, or None when the turn was not a window opened after a
    question. Taken once: the next turn, whatever it is, starts with none."""
    found = dict(OPEN_QUESTION)
    OPEN_QUESTION.update(question="", said="", persona=None, at=0.0)
    if not window or not found["question"]:
        return None
    return found


def opens_request(text):
    """Whether a name opens the line and words follow it ("Diablo, next song"): a request, even in
    the window after a question. The hub reads it the same way (hub/answerwindow.py)."""
    return bool(personas.named(text)) and bool(personas.strip_name(text).strip(" \t,.!?;:"))


def names_an_answer(text, found):
    """Whether a name said alone answers the question: it asked who, or named that persona."""
    asked = f"{found['question']} {found['said']}"
    return bool(set(personas.said(text)) & set(personas.said(asked))) or \
        bool(re.search(r"\b(?:of us|who|whom)\b", found["question"], re.I))


def answering_body(found):
    """The question as the hub's /v1/chat takes it in `answering`."""
    return {"question": found["question"][:400], "said": found["said"][-1500:], "persona": found["persona"],
            "age_s": round(max(0.0, time.monotonic() - found["at"]), 1)}


def asked_question():
    """Whether his last spoken line ended with an ask_user question and its options."""
    asked = ASKED["text"]
    return bool(asked) and _plain(LAST_LINE["text"]).endswith(asked)


def carries_question(found):
    """Whether the hub's answer holds a question card for him to answer."""
    objects = found.get("objects") if isinstance(found, dict) else None
    return any(isinstance(o, dict) and o.get("kind") == "question" for o in objects or [])


def question_said(found, reply):
    """(reply, say): a reply that is itself the read-out of a question card, with no say of its own
    (a T3 request read out at the desk, and each next pick), is said as the question, in full and
    with the window after it."""
    say = found.get("say")
    if not say and reply.strip() and carries_question(found):
        return "", reply
    return reply, say


# A sentence that ends in a question mark, wherever it sits in the line.
QUESTION_MARK = re.compile(r"\?[!.…\"'”’)\]]*(?:\s|$)")
# A question waits this long at most for the rest of an answer still on its way; older than
# that, it was about something else and opens nothing. The clock starts when his voice has said
# it to the end, not when it was handed over: a T3 read-out takes longer than this to say
# (2026-12-09, "Which shall it be?" after 30 s of options, and the mic stayed shut).
QUESTION_KEEP_S = 30.0


def asks(text):
    """Whether any sentence of text is a question."""
    return bool(QUESTION_MARK.search(str(text or "")))


def asked_back():
    """Whether anything he said since the last window asked Marcus something, so an answer is due:
    an ask_user question, or any sentence of the reply that ends in a question mark."""
    now = time.monotonic()
    return asked_question() or any(asks(line) for at, line in REPLY_LINES if now - at <= QUESTION_KEEP_S)


def new_reply():
    """Marcus spoke, or the window was decided: what was said before asks him nothing any more.
    A line still being fetched for a reply from before is not kept either (spoke's gen)."""
    REPLY_LINES.clear()
    REPLY_GEN["n"] += 1


def follow_up(cfg):
    """Seconds to listen for a follow-up without the name, once an answer has been said to the end
    and whoever said it has nothing else on its way; 0 for none. After an ask_user question it is always
    open. The other one waits until the window closes, and the window is the asker's."""
    if not REPLIED.is_set():
        return 0.0
    REPLIED.clear()
    question = asked_question()
    raw = ASKED["raw"]
    ASKED.update(text="", raw="")
    if SETUP_ASKED.is_set() or not (question or asked_back()):
        new_reply()
        return 0.0
    if STICKY.get("loop") or STICKY.get("dictation"):
        new_reply()
        return 0.0
    who = asker(question) or ADDRESSED["persona"]
    if not question and (PENDING.thinking(who) or PENDING.has_speech(who)):
        # More is on its way: the question is kept, so the window opens after that is said.
        return 0.0
    window = open_window_s(cfg)
    if window and not textonly.speaks(cfg):
        window += textonly.read_s(" ".join(line for _, line in REPLY_LINES))
    if window:
        address(who)
        hold_question(raw if question else "", who)
    new_reply()
    return window


def again(result, cfg):
    """(go on, window) after a turn: another turn follows without the name when he cut the reply
    off with it (no window), or when the answer asked him something (the follow-up window)."""
    if result:
        return True, None
    if result is False:
        window = follow_up(cfg)
        return bool(window), window
    return False, None


def turn(mic, settings, speaker, vad, detector=None, tap=None, woke_at=None, lead=None, tl=None, window=None,
         in_loop=False, went=None, said=None):
    """One turn. True when Marcus cut the reply off with the name, so another turn follows,
    LOOP when he asked for the voice loop, LIVE_SESSION for a live session. in_loop: the turn is a break inside speech control,
    so it takes speech control's caps and mode words, ending it or sending him away returns
    STOP, and the name alone again returns True, for another break.

    The request is recorded from woke_at, the moment the name was heard, with lead, the
    talk between the end of the name and the fire, in front: "Diablo, turn the lights off"
    in one breath is kept whole. The chime only says he is listening; nobody has to wait
    for it. tl, a Timeline, collects where the time went. went, from went_on(), is what he said straight on
    after the line before: it is for the same persona, plays no chime to open, runs no quick path unless a name
    opens it, and anything doubtful in it is dropped without a sound. said, from take_over(), is what he said over
    the reply before: it opens the line, with no chime, and a bare "stop" only stops."""
    tl = tl or timeline.Timeline("follow-up")
    GOING.close()
    OVER["after"] = None
    tl.mark("name")
    continues = None
    if went is not None:
        continues = went["tl"].info.get("client_id")
        address(speaking_as(went["tl"]))
        tl.note(went_on=True)
    if said is not None:
        if said["tl"] is not None:
            address(speaking_as(said["tl"]))
        tl.note(over_reply=said["why"])
    # A background answer spoken since may have left the speaker in the other voice.
    tl.note(persona=address(ADDRESSED["persona"]))
    PENDING.floor.turn(tl)
    CALLED["persona"] = None if window else ADDRESSED["persona"]
    answer_to = answer_window(window or said is not None and heard_asking(ADDRESSED["persona"]))
    if answer_to is not None:
        tl.note(answering=answer_to["question"][:200])
    set_state("listening", holding=False)
    if window:
        tl.note(follow_up=True)
    cfg = settings.get()
    already, reached, talking = TAIL.lead(barge_floor(cfg), echo.level_db) if window else (None, None, False)
    if went is not None:
        lead, talking = went["audio"], True
    elif said is not None:
        lead, talking = said["audio"], True
    elif talking and duck.DUCK.calls():
        # On a call, talk that began over the end of a reply is to the people on it.
        log.info("talking on a call, no follow-up")
        tl.note(outcome="talking on a call")
        new_reply()
        set_state("asleep")
        return False
    if not talking:
        # The chime first, before anything slow, so he hears at once that the name landed. He needs none
        # when his answer began over the end of the question.
        chime.play("listen")
    new_reply()
    tl.mark("chime")
    if "fired" in tl.points:
        log.info("chime %d ms after the name, %d ms after the fire",
                 tl.points["chime"], tl.points["chime"] - tl.points["fired"])
    if in_loop:
        cfg = dict(cfg)
        cfg["ears.turn_max_s"] = cfg.get("ears.loop_turn_max_s") or cfg.get("ears.turn_max_s") or LOOP_TURN_MAX_S
    # The screen as it was when he said the name, before anything here changes it.
    seen = surroundings.Snapshot()
    # Measured before the name, so the listen chime never counts as music; a follow-up turn
    # has no name to measure at and gets none.
    slack = sound_slack(tap, since=woke_at - 2.0, until=woke_at) if woke_at is not None else BARGE_SLACK if said is not None else 0.0
    # Sound is held only while he listens, from just after the chime to the done chime, by
    # his gvoice rules (pause, dim, mute), and given back at once: a request like "pause
    # the music" runs after this, so a late give back can never undo it. The reply takes
    # a hold of its own, and the gap only bridges replies.
    with speakers.Hold(gap=0):
        if woke_at is not None:
            # Just after the block the name fired on; lead carries what came before it.
            after = woke_at + 0.001
        elif went is not None:
            after = went["until"] + 0.001
        elif said is not None:
            after = said["until"] + 0.001
        elif talking:
            lead, after = already, reached + 0.001
        else:
            # A follow-up turn: he waits for the chime here, so skip most of it.
            after = time.monotonic() + chime.seconds("listen") * 0.6
        own = own_voice(cfg, tap, slack, **({"mine": went["mine"]} if went is not None else {}))
        live = live_words(cfg, tl, slack=slack)
        bridge = None
        if not window and went is None and said is None and not in_loop and modules.on("live") and not locked():
            bridge = livedesk.LazyDesk(lambda: livedesk.Desk(lambda clip: talk_ok(clip, settings.get(), sound_slack(tap))))
            live.desk = bridge
        tl.tries = head_starts(cfg, tl, seen, answer_to, speaker, bridge) if went is None and said is None and not in_loop else None
        heard = record(mic, cfg, after, vad, start_audio=lead, ahead=True, tries=tl.tries,
                       check=lambda clip: talk_ok(clip, cfg, slack=slack),
                       probe=lambda clip: transcribe(clip, cfg), hold=set_holding, tl=tl,
                       early=lambda words: None if (answer_to is not None or went is not None) and not opens_request(words) or goes_on(words) else
                       early_read(cfg, words, lambda: seen.desktop or commands.desktop_state(), loop=in_loop, named=not window and went is None and said is None),
                       judge=own, live=live,
                       **({"no_speech_s": window} if window else {"no_speech_s": WAIT_S} if said is not None else {}))
        audio, spoke = heard
    if not spoke:
        if bridge is not None and tl.live is not None:
            bridge.drop(tl.live.id)
        if window:
            log.info("no follow-up")
            tl.note(outcome="no follow-up")
            set_state("asleep")
            return False
        log.info("woke, heard nothing")
        tl.note(outcome="heard nothing")
        if went is None and said is None:
            chime.play("never")
        return False
    checked = time.monotonic()
    known = getattr(heard, "voice", None)
    ok, voice = known if known is not None and known[0] else talk_ok(audio, cfg, slack=slack)
    tl.mark("voice_ok")
    tl.note(voice_check_ms=round((time.monotonic() - checked) * 1000), unchecked=woke_at is None and untold(cfg, voice) or None)
    if not ok or went is not None and voice is None:
        if bridge is not None and tl.live is not None:
            bridge.drop(tl.live.id)
        # Seconds of talk is where his voice is clear: a video or someone else that got
        # past the wake check is caught here, before anything reaches the hub.
        log.info("request refused, voice %.3f against his talk", voice or 0.0)
        tl.note(outcome=f"refused, voice {voice or 0.0:.2f}")
        tl.drop_live(noise=True)
        if not window and went is None and said is None:
            chime.play("never")
        return False
    if said is not None and heard.text is not None and talkover.only_stop(heard.text):
        return only_stopped(tl, heard.text, heard.until)
    if heard.early is None:
        # An early act gets only its own ok sound, not the heard chime as well.
        chime.play("done")
    elif tl.tries is not None:
        tl.tries.off()
    set_state("thinking", **({} if heard.text is not None else {"step": "transcribing"}))
    try:
        # The end-of-turn check already has the words when nothing was said after it.
        started = time.monotonic()
        text = heard.text if heard.text is not None else transcribe(audio, cfg, tl, fallback=True)
        tl.note(stt_ms=round((time.monotonic() - started) * 1000), stt_reused=heard.text is not None)
    except Exception as error:
        log.warning("speech to text failed: %s", error)
        tl.note(outcome="speech to text failed")
        chime.play("never")
        return False
    tl.mark("text")
    set_state("thinking", step="")
    tl.note(text=text, recording=recordings.keep(audio, text, tl.info.get("kind", "wake"), heard.early is not None))
    if stt.is_noise(text):
        log.info("woke, transcript empty or noise: %r", text)
        tl.note(outcome="noise")
        tl.drop_live(noise=True)
        if not window and went is None and said is None:
            chime.play("never")
        return False
    if said is not None and talkover.only_stop(text):
        return only_stopped(tl, text, heard.until)
    log.info("heard: %s", text)
    heard_line(text)
    into_field(tl, text)
    answering = interviewing(speaking_to(tl, text)[0])
    # A line in the window after a question is his answer to it: no card, goodbye, mode word or quick
    # path fires on it. Only a name that opens it makes it a request like any other.
    quiet = (answer_to is not None or went is not None) and not opens_request(text)
    cut_off = None if answering or went is not None else cut_line(text, answer_to)
    beside = ""
    if cut_off is not None:
        # He answered about the line a crash cut off: let go, typed, said as the request it was, or a line of its own
        # with the cut off one beside it.
        text, kind, beside = cut_off
        if not text:
            waiting = bool(CUT["text"])
            tl.note(outcome="cut off line still waiting" if waiting else "cut off line let go")
            if tl.live is not None:
                tl.live.outcome = CUT_DID["waiting" if waiting else "let_go"]
            chime.play("never" if waiting else "done")
            set_state("asleep")
            return False
        if beside:
            # Taken now: a quick path that handles his line lets the cut off one go, as any other request does, and on
            # the way to the hub it goes along with his line.
            tl.note(cut_off_beside=beside)
            tl.live.caught.also.extend(take_cut(card=False))
        else:
            tl.note(cut_off=True)
            if kind == "dictation":
                return say_answer(mic, speaker, type_cut(cfg, text, tl), cfg, detector, tap, tl)
            tl.live.caught.also.extend(take_cut())
            tl.note(text=text)
        answer_to, quiet, heard.early = None, False, None
    if not answering and not window and not in_loop and "fired" in tl.points and misfired(text):
        # Only a turn the name started can be a misfire; nothing he works on is touched.
        log.info("misfire, he says: %s", text)
        tl.note(outcome="misfire")
        chime.play("never")
        set_state("asleep")
        return False
    took_line(tl, None if quiet else personas.named(text))
    carded = None if answering or quiet else card_line(text, tl)
    if carded is not None:
        return say_answer(mic, speaker, carded, cfg, detector, tap, tl)
    if not answering and (not quiet or went is not None) and dismissed(text):
        sent = dismiss(cfg, speaker, tl)
        return STOP if in_loop else sent
    toured = tour_line(mic, speaker, cfg, detector, tap, tl, text)
    if toured is not None:
        return toured
    if in_loop and commands.loop_intent(text, active=True) == "stop":
        tl.note(outcome="speech control off")
        return STOP
    if bare_name(text) and not (quiet and answer_to is not None and names_an_answer(text, answer_to)):
        # The name alone only opens the ears: the next line is the request, for whoever was named,
        # and nothing runs now.
        named = personas.said(text)
        if named:
            tl.note(persona=address(named[-1]))
        tl.note(outcome="name again" if in_loop else "name alone, listening")
        tl.drop_live(noise=True)
        return True
    if not quiet and not in_loop and modules.on("live") and livedesk.wanted(text, named=not window and went is None and said is None):
        if bridge is not None and tl.live is not None:
            bridge.drop(tl.live.id)
        OPEN_MIC["paused"] = False
        tl.note(outcome="live session on")
        return LIVE_SESSION
    if bridge is not None and bridge.active and tl.live is not None:
        got = bridge.over(tl.live.id, text)
        if got.get("acted"):
            worked(tl)
            audit = got.get("audit") or {}
            verdict = audit.get("verdict") or "done"
            did = audit.get("did") or audit.get("reason") or "live computer order"
            tl.live.outcome = f"{verdict}: {did}"
            tl.note(outcome="live computer order", verdict=verdict)
            if got.get("asks") and not deskmode.is_action_order(got["asks"]):
                text = got["asks"]
            else:
                return False
    elif bridge is not None and tl.live is not None:
        bridge.drop(tl.live.id)
    if not quiet and commands.loop_intent(text) == "start":
        tl.note(outcome="speech control on")
        return LOOP
    local = local_line(mic, settings, vad, text, tl, speaker, since=heard.until, tap=tap, answer=quiet,
                       **({"went": True} if went is not None else {}))
    if local is not None:
        return say_answer(mic, speaker, local, cfg, detector, tap, tl)
    if heard.early is not None:
        note_control(tl, heard.early)
        return say_answer(mic, speaker, run_act(heard.early["act"], tl, cfg), cfg, detector, tap, tl)
    context, shot = seen.get()
    if not in_loop:
        listen_on(cfg, vad, heard, own, tl)
    silent = deskmode.is_action_order(text) and answer_to is None and not beside
    head = tl.tries.take(text) if tl.tries is not None and not silent and not beside else None
    words = answer_or_background(lambda say: answer_words(cfg, text, context, shot, seen.desktop, tl, say,
                                                          None if silent else beat_for(speaker, cfg, tl), say.working,
                                                          None if silent else getattr(say, "expect", None), answering=answer_to,
                                                          **({"continues": continues} if continues and quiet else {}),
                                                          on_cover=getattr(say, "cover", None),
                                                          on_fold=getattr(say, "fold", None),
                                                          silent=silent, **({"beside": beside} if beside else {}),
                                                          **({"head": head} if head is not None else {})),
                                 tl, text, **({"grace_s": HEAD_GRACE_S} if head is not None and head.said_at is not None else {}), **({"talking": lambda: talking_on(mic, cfg)} if GOING.active else {}),
                                 **({"silent": True} if silent else {}))
    if silent or words is None:
        return False
    if words or not talking_on(mic, cfg):
        GOING.close()
    cut = say_answer(mic, speaker, words, cfg, detector, tap, tl)
    if cut:
        keep_rest(tl, [words], said=text)
    return cut


def head_starts(cfg, tl, seen, answer_to, speaker, bridge=None):
    """The head starts of the line he is about to say (voice/headstart.py), or None when they are off. What the hub can
    is asked now, on a thread, beside opening the voice's connection."""
    may = {"now": None}

    def ask_hub():
        may["now"] = headstart.allowed(cfg)

    def warm():
        if voices.order(cfg.get)[:1] == ["fish"]:
            fishaudio.warm()

    threading.Thread(target=warm, daemon=True, name="voice-warm").start()
    if not headstart.on(cfg) or tl.live is None:
        return None
    threading.Thread(target=ask_hub, daemon=True, name="hub-warm").start()

    def body(text):
        context, shot = seen.get()
        return chat_body(text, context, shot, seen.desktop, client_id=tl.live.id, answering=answer_to)

    def voice(item, persona, spec):
        line = cues.Line(item["say"], item.get("expressive"))
        words = spoken(line.strip(), None)
        if speaker is None or not words or not textonly.speaks(cfg):
            return None
        who = personas.valid(persona) or personas.named(item.get("text") or "") or ADDRESSED["persona"]
        with speaker.speaking_for(who):
            return speaker.make_ahead(words, cfg, spec)

    def start(text):
        if not for_the_hub(text, cfg, answer_to) or bridge is not None and bridge.active:
            return None
        log.info("a head start: the line goes to the hub while the pause is waited out")
        return headstart.Head(cfg, text, tl.live.id, lambda: body(text), voice, speaker.let_go if speaker is not None else None)

    return headstart.Tries(start, lambda: may["now"])


def for_the_hub(text, cfg, answer_to=None):
    """Whether a line that may be over is one the hub answers, as far as the words say: none of the ears' own
    commands, nothing that waits on another line, and no order for the computer. Changes nothing."""
    if PENDING.size() or interviewing() or CUT["text"] or practice.WAITING.running or practice.waiting() or vstate.is_deaf():
        return False
    if stt.is_noise(text) or bare_name(text) or long_choice(text):
        return False
    if answer_to is not None and not opens_request(text):
        return True
    away = " ".join(str(text or "").split())
    return not (misfired(text) or DISMISS.match(away) or MAYBE_AWAY.search(away) or tour.wanted(text) or tour.asked(text)
                or tour.offered() or commands.loop_intent(text) or commands.wants_dictation(text) or CANCEL.match(text)
                or modules.on("live") and livedesk.wanted(text, named=True)
                or commands.typed_words(text) is not None or duck.wants_sound_up(text)
                or commands.wants_animation(text) or panel.intent(text) or textonly.intent(text) or quick.may_answer(text)
                or commands.volume_target(text) is not None or commands.pressed_combo(text) is not None
                or commands.tab_name(text) is not None or deskmode.is_action_order(text))


def voiced(cfg, tl, speaker=None):
    """Whether this reply is made into sound. While ears.speak is off (voice/textonly.py) only what he asked to hear is."""
    return textonly.speaks(cfg) or tl is not None and (tl.info.get("kind") == "practice" or tl.info.get("act") == "read it all") \
        or getattr(speaker, "reading", False) in ("whole", "part")


def only_stopped(tl, text, until):
    """He only stopped him: nothing is answered. After a "wait" or a "no" the ears stay open without a sound for what
    he says next."""
    tl.note(text=text, outcome="stopped")
    tl.drop_live(noise=True)
    set_state("asleep")
    if not talkover.waits(text) or until is None:
        return False
    OVER["said"] = {"audio": None, "until": until, "tl": tl, "why": "wait", "at": time.monotonic()}
    return True


def say_answer(mic, speaker, words, cfg, detector, tap, tl=None, first=False):
    """Speaks the answer, or with first his lines ahead of the work. words is the text, or its
    sentences as a list or as an iterator still being written: each is fetched while the one
    before plays. True when Marcus cut it off with the name. An answer said to the end opens the
    follow-up window (REPLIED)."""
    gen, began = REPLY_GEN["n"], time.monotonic()
    if speaker is not None:
        speaker.sent, speaker.missed = [], []
    if tl is not None:
        tl.info.pop("cut_by", None)
        if tl.info.get("unread"):
            place_report(cfg, tl, over=False)
    with _voice_lock:
        voice_of(tl)
        cut, who = False, speaking_as(tl)
        PENDING.floor.begin(who)
    captions.begin()
    try:
        cut = _say_answer(mic, speaker, words, cfg, detector, tap, tl, first)
    finally:
        PENDING.floor.over(who, bool(_spoke.get("any")))
        bring(tl)
        sent_report(cfg, tl, speaker)
        place_heard(cfg, tl, cut, first, speaker)
    if cut is False and _spoke.get("any"):
        if gen == REPLY_GEN["n"]:
            said_now(began - QUESTION_KEEP_S)
        REPLIED.set()
    return cut


def place_heard(cfg, tl, cut, first, speaker=None, handed=None, heard=None):
    """Adds what was heard of this part of a reply to the turn and tells the hub how far that is, and how
    much of the reply was played (aloud). The first lines of an answer still being written are told with the
    rest of it, unless he cut them off. heard is what was heard of this part, from the captions unless given;
    handed says there was something to say, by default whether any line went to the voice."""
    if tl is None:
        return
    words = captions.words_heard() if heard is None else heard
    words = past_lead(tl, words)
    if any(answers_him(tl, line) for line in words):
        tl.info["played"] = True
    told = len(tl.info.get("spoken") or [])
    if told > tl.info.get("told", 0) and not words or isinstance(getattr(speaker, "missed", None), list) and speaker.missed:
        tl.info["missed"] = True
    tl.info["told"] = told
    # A sum-up said in place of the rest shares words with the reply, so it is never counted.
    if first or not tl.info.get("summed"):
        tl.info.setdefault("heard_words", []).extend(words)
    stopped = bool(cut) or getattr(speaker, "short", False) is True or bool(getattr(tl, "cancel", None) and tl.cancel.is_set())
    if first and not stopped:
        return
    tl.info["aloud"] = aloud(tl, stopped) if handed or tl.info.get("spoken") else ""
    over = tl.info["aloud"] in ("all", "shown") if tl.info["aloud"] else not stopped and not tl.info.get("unread")
    place_report(cfg, tl, over=over, state=tl.info["aloud"])


def answers_him(tl, line):
    """Whether a line heard is part of the reply. The line that only said he was starting is not, unless the
    written reply holds it too."""
    said, intro = sentences.key(line), sentences.key(tl.info.get("intro"))
    return not intro or said not in intro or intro in sentences.key(tl.info.get("written"))


def aloud(tl, stopped):
    """How much of a reply he really heard: none, cut (stopped part way), short (summed up), part (some of it
    was left to the chat, or no voice could say it), all, or shown when it was only to be read."""
    if tl.info.get("text_only"):
        return "shown"
    if not tl.info.get("played"):
        return "none"
    if stopped:
        return "cut"
    if tl.info.get("summed"):
        return "short"
    return "part" if tl.info.get("unread") or tl.info.get("missed") else "all"


def same_heard(cfg, tl, other):
    """A reply word for word the same as one just said: what was heard of that one was heard of this one."""
    if tl is None:
        return
    tl.info.update({key: other.info[key] for key in ("heard_words", "aloud", "unread") if key in other.info})
    place_report(cfg, tl, over=tl.info.get("aloud") in ("all", "shown"), state=tl.info.get("aloud") or "")


def place_report(cfg, tl, over, state=""):
    hubclient.report_place(cfg, tl.info.get("heard_words"), over, message=tl.info.get("message") or "",
                           client_id=tl.info.get("reads") or tl.info.get("client_id") or "", state=state)


def said_now(since):
    """A reply was just said to the end: its lines, and a question still fresh when it began, count
    their age from now, however long the reply took to say."""
    now = time.monotonic()
    REPLY_LINES[:] = [(now if at >= since else at, line) for at, line in REPLY_LINES]


_spoke = {"any": False}


def _say_answer(mic, speaker, words, cfg, detector, tap, tl=None, first=False):
    _spoke["any"] = False
    tl = tl or timeline.Timeline()
    aloud_now = voiced(cfg, tl, speaker)
    if not isinstance(words, str):
        words = list(words) if isinstance(words, (list, tuple)) else words
        if isinstance(words, list):
            words = [w for w in words if w and w.strip()]
            if len(words) <= 1:
                words = words[0] if words else ""
    elif len(words) > SPOKEN_CHARS:
        words = burst.lines_of(words)
    elif aloud_now:
        begun = getattr(speaker, "ready_start", lambda words: None)(words) if words else None
        if isinstance(begun, list) and begun:
            words = begun if len(begun) > 1 else begun[0]
    tl.drop_live()
    marks = ("ack_ready", "ack_spoken") if first else ("tts_ready", "spoken")
    shows = not tl.info.get("act", "").startswith("quick")
    if isinstance(words, str):
        log.info("%s: %s", "first" if first else "reply", words[:200])
        if not words:
            return False
        spoke(tl, words)
        if not first:
            tl.note(reply=words[:300])
        if shows and (not aloud_now or on_card(tl, words)):
            about = {"message": tl.info["message"]} if tl.info.get("message") else {}
            presence.show_reply(words, voiced=aloud_now, persona=speaking_as(tl), turn=tl.info.get("client_id"), **about)
    else:
        words = told(words, tl, first, shows, REPLY_GEN["n"], aloud_now)
    after = "listening" if STICKY.get("loop") else "asleep"

    def heard():
        _spoke["any"] = True
        tl.mark("first_audio")
        set_state("speaking")

    def done():
        with _state_lock:
            if _last_state == "speaking" and not MORE["on"]:
                _set_state(after)

    if not aloud_now:
        return only_show(mic, words, cfg, detector, tap, tl, after)
    if LIVE is not None:
        LIVE.set_state("speaking")
    try:
        if detector is None:
            if isinstance(words, str):
                speaker.say(words, cfg, interruptible=False, on_heard=heard, on_done=done)
            else:
                speaker.say_stream(words, cfg, interruptible=False, on_heard=heard, on_done=done,
                                   on_ready=lambda: tl.mark(marks[0]))
            tl.mark(marks[1])
            return False
        return speak_until_named(mic, speaker, words, cfg, detector, tap, tl, marks, on_heard=heard, on_done=done,
                                 **over_reply(cfg, speaker, mic))
    finally:
        with _state_lock:
            if LIVE is not None and _last_state != "speaking":
                LIVE.set_state(_last_state or "asleep")


def only_show(mic, words, cfg, detector, tap, tl, after):
    """The reply is on its card, or on its way there, and stays silent (voice/textonly.py). True when he said a name
    before the last line was in."""
    page, lines = textonly.Page(), [words] if isinstance(words, str) else words
    tl.note(text_only=True)

    def shown():
        _spoke["any"] = True

    try:
        if detector is None:
            page.say_stream(lines, cfg, on_heard=shown, on_ready=lambda: tl.mark("shown"))
            return False
        return speak_until_named(mic, page, lines, cfg, detector, tap, tl, ("shown", "spoken"), on_heard=shown)
    finally:
        with _state_lock:
            if _last_state in ("thinking", "speaking") and not MORE["on"]:
                _set_state(after)


LAST_LINE = {"text": "", "who": None}


class Said(str):
    """A line handed to the voice, with the persona it was handed for."""

    who = None


# Every line handed to his voice since Marcus last spoke or the last window was decided, so a
# question with a sentence after it still opens the window.
REPLY_LINES = []
REPLY_GEN = {"n": 0}


def spoke(tl, line, gen=None):
    """Keeps every line handed to his voice on the turn, in order, for diablo-ears said, and the
    last one, so the follow-up window opens only after a question."""
    if str(line or "").strip():
        LAST_LINE.update(text=str(line), who=speaking_as(tl) if tl is not None else None)
        told_only = tl is not None and tl.info.get("tell")
        if not told_only and (gen is None or gen == REPLY_GEN["n"]):
            kept_line = Said(line)
            kept_line.who = LAST_LINE["who"]
            REPLY_LINES.append((time.monotonic(), kept_line))
    if tl is not None and str(line or "").strip():
        tl.info.setdefault("spoken", []).append(str(line)[:1000])


def told(lines, tl, first, shows, gen=None, voiced=True):
    """Hands the lines on as they come, logging each and growing the reply card with them. When
    the other persona takes over mid answer, her lines start a card of their own."""
    said, card, who = [], None, None
    about = {"message": tl.info["message"]} if tl is not None and tl.info.get("message") else {}
    for line in lines:
        now = speaking_as(tl)
        if now != who:
            shown, card, who = [], None, now
        said.append(line)
        shown.append(line)
        spoke(tl, line, gen)
        log.info("%s: %s", "first" if first else "reply", line[:200])
        if shows and (card is not None or not voiced or on_card(tl, " ".join(shown))):
            card = presence.show_reply(" ".join(shown), card_id=card, voiced=voiced, persona=who,
                                       turn=tl.info.get("client_id") if tl is not None else None, **about)
        if not first:
            tl.note(reply=" ".join(said)[:300])
        yield line


def speak_or_show(settings, wanted, tl):
    """"Text only" and "speak again": changes ears.speak at the hub, and here at once."""
    value = "1" if wanted == "on" else "0"
    kept_there = hubclient.set_setting(settings.get(), textonly.KEY, value)
    tl.mark("act_done")
    tl.note(act="speak again" if wanted == "on" else "text only", outcome="set" if kept_there else "the hub did not take it")
    if not kept_there:
        quiet_error("The hub did not save the change")
        return ""
    settings.put(textonly.KEY, value)
    feedback.done()
    return ""


def loop_turn(mic, settings, speaker, vad, detector=None, tap=None, dictation=None, said=None):
    """One line inside the voice loop, no name needed. said, from take_over(), opens it. None when nothing was said or the
    line was not for him, STOP when he ended the loop, CUT when he cut its answer off with
    the name, True when a line was handled."""
    OVER["after"] = None
    cfg = dict(settings.get())
    cfg["ears.turn_max_s"] = cfg.get("ears.loop_turn_max_s") or cfg.get("ears.turn_max_s") or LOOP_TURN_MAX_S
    set_state("listening", holding=False, loop=True)
    new_reply()
    tl = timeline.Timeline("loop")
    try:
        heard = record(mic, cfg, time.monotonic() if said is None else said["until"] + 0.001, vad,
                       probe=lambda clip: transcribe(clip, cfg), start_audio=said["audio"] if said is not None else None,
                       no_speech_s=LOOP_LISTEN_S if said is None else WAIT_S, tl=tl,
                       early=lambda words: early_read(cfg, words, commands.desktop_state, loop=True),
                       interrupt=PENDING.has_speech, judge=own_voice(cfg, tap, BARGE_SLACK if said is not None else 0.0),
                       live=live_words(cfg, tl, shows=lambda words: loop_to_claude(cfg, words)
                                       and not (dictation is not None and dictation.busy())))
    except BaseException:
        tl.drop_live()
        raise
    audio, spoke = heard
    if not spoke:
        tl.drop_live()
        return None
    # A loop line has no name: its clock starts when he started talking.
    tl.rebase("speech_start")
    try:
        return _loop_line(mic, settings, speaker, vad, detector, tap, dictation, cfg, heard, tl, over=said is not None)
    finally:
        tl.drop_live()
        if not tl.info.get("background"):
            tl.mark("end")
            tl.save()


def _loop_line(mic, settings, speaker, vad, detector, tap, dictation, cfg, heard, tl, over=False):
    audio = heard[0]
    if dictation is not None and dictation.busy():
        # He was dictating into another app, not talking to Diablo.
        log.info("loop: dictation is on, line ignored")
        tl.note(outcome="ignored, dictating")
        tl.drop_live(noise=True)
        return None
    checked = time.monotonic()
    ok, voice = talk_ok(audio, cfg, BARGE_SLACK if over else 0.0)
    tl.mark("voice_ok")
    tl.note(voice_check_ms=round((time.monotonic() - checked) * 1000), unchecked=untold(cfg, voice) or None)
    if not ok:
        log.info("loop: line refused, voice %.3f against his talk", voice)
        tl.note(outcome=f"refused, voice {voice:.2f}")
        tl.drop_live(noise=True)
        return None
    if heard.local == "name":
        tl.note(text=heard.text)
        return name_break(mic, settings, speaker, vad, detector, tap, heard, tl)
    if heard.early is None:
        chime.play("done")
    set_state("thinking", loop=True, **({} if heard.text is not None else {"step": "transcribing"}))
    try:
        started = time.monotonic()
        text = heard.text if heard.text is not None else transcribe(audio, cfg, tl, fallback=True)
        tl.note(stt_ms=round((time.monotonic() - started) * 1000), stt_reused=heard.text is not None)
    except Exception as error:
        log.warning("loop: speech to text failed: %s", error)
        tl.note(outcome="speech to text failed")
        chime.play("never")
        return True
    tl.mark("text")
    set_state("thinking", step="")
    tl.note(text=text, recording=recordings.keep(audio, text, tl.info.get("kind", "wake"), heard.early is not None))
    if stt.is_noise(text):
        log.info("loop: transcript empty or noise: %r", text)
        tl.note(outcome="noise")
        tl.drop_live(noise=True)
        return None
    log.info("loop heard: %s", text)
    if over and talkover.only_stop(text):
        return CUT if only_stopped(tl, text, heard.until) else True
    into_field(tl, text)
    if bare_name(text):
        return name_break(mic, settings, speaker, vad, detector, tap, heard, tl)
    if commands.loop_intent(text, active=True) == "stop":
        tl.note(outcome="speech control off")
        return STOP
    took_line(tl, personas.named(text))
    carded = card_line(text, tl)
    if carded is not None:
        return CUT if say_answer(mic, speaker, carded, cfg, detector, tap, tl) else True
    local = local_line(mic, settings, vad, text, tl, speaker, since=heard.until, tap=tap)
    if local is not None:
        return CUT if say_answer(mic, speaker, local, cfg, detector, tap, tl) else True
    desktop = commands.desktop_state()
    if heard.early is not None:
        found = heard.early
        note_control(tl, found)
    else:
        tl.mark("hub_sent")
        try:
            found = control(cfg, text, with_recent(desktop))
        except (httpx.HTTPError, ValueError) as error:
            log.warning("control call failed, the line goes to the full turn: %s", error)
            found = {"failed": True}
        tl.mark("hub_back")
        note_control(tl, found)
    if isinstance(found.get("act"), dict):
        cut = say_answer(mic, speaker, run_act(found["act"], tl, cfg), cfg, detector, tap, tl)
        if found["act"].get("action") in REDIM_AFTER:
            redim()
        return CUT if cut else True
    if not found.get("failed") and not loop_to_claude(cfg, text):
        # Speech control takes commands. A stray sentence to someone in the room got Claude's
        # "I can't find anything for me to do" a minute later (2026-11-16); now it gets the low
        # note, and "Diablo, ..." is the way to Claude.
        log.info("loop: not a command, left alone: %r", text[:80])
        tl.note(outcome="not a command")
        if tl.live is not None:
            deskmode.unsay(tl.live.id)
        chime.play("never")
        return None
    # Not a plain command, said to him by name: the whole turn, Claude included.
    return named_request(mic, speaker, detector, tap, cfg, tl, text, desktop)


def named_request(mic, speaker, detector, tap, cfg, tl, text, desktop, pictures=True, silent=None, on_silent_reply=None):
    """The whole turn, Claude included, for a line said to him by name inside speech control or a live session. Without
    pictures his screen stays on this box also when the line points at it."""
    if silent is None:
        silent = deskmode.is_action_order(text)
    tl.points.pop("hub_sent", None)
    tl.points.pop("hub_back", None)
    context = surroundings.lines()
    shot = surroundings.screenshot() if pictures and surroundings.points_at_screen(text) else None
    work = lambda say: answer_words(cfg, text, context, shot, desktop, tl, say,
                                    None if silent else beat_for(speaker, cfg, tl), say.working,
                                    None if silent else getattr(say, "expect", None),
                                    on_cover=getattr(say, "cover", None),
                                    on_fold=getattr(say, "fold", None),
                                    silent=silent)
    if silent:
        try:
            words = answer_or_background(work, tl, text, silent=True)
        except TypeError:
            words = answer_or_background(work, tl, text)
    else:
        words = answer_or_background(work, tl, text)
    if silent:
        if words and on_silent_reply is not None:
            on_silent_reply(words)
        return True
    if not words:
        return True
    if words is not None and say_answer(mic, speaker, words, cfg, detector, tap, tl):
        keep_rest(tl, [words], said=text)
        return CUT
    return True


def bare_name(text):
    """Whether a line is his name and nothing else, as Whisper spells it: "Diablo.", "Hey Diablo?",
    "Diablo, Diablo."."""
    text = str(text or "")
    if not SAID_NAME.search(text):
        return False
    rest = SAID_NAME.sub(" ", text).lower().replace("'", "")
    return all(word in NAME_CALLS for word in re.findall(r"\w+", rest))


NAME_CALLS = ("hey", "hi", "hello", "oi", "ok", "okay", "yo", "um", "uh", "hm", "hmm", "so")


def name_break(mic, settings, speaker, vad, detector, tap, heard, tl):
    """A speech control line that was only the name: its own timeline ends here, so it does not
    take in the request and the answer that follow, then the break."""
    tl.drop_live(noise=True)
    tl.note(outcome="name, listening for the request")
    tl.mark("end")
    tl.save()
    tl.info["background"] = True
    return name_in_loop(mic, settings, speaker, vad, detector, tap, since=heard.until)


def name_in_loop(mic, settings, speaker, vad, detector=None, tap=None, since=None):
    """He said the name inside speech control, alone or over an answer: a break from it, never a
    turn by itself. The listening chime, then the next line is the request, taken the way a woken
    turn takes it, Claude included, and speech control goes on after. since: where the name line
    ended, so words he goes straight on with are kept; None after a cut. STOP when the request
    ended speech control, CUT when he cut its answer off with the name again, True otherwise."""
    log.info("loop: the name, listening for the request")
    result = timed_turn(timeline.Timeline("loop-name"), mic, settings, speaker, vad, detector, tap,
                        woke_at=since, in_loop=True)
    if result == STOP:
        return STOP
    set_state("listening", loop=True)
    return CUT if result is True else True


def loop_to_claude(cfg, text):
    """Whether a line in speech control that is no plain command goes to Claude: only when it
    starts with his name, as Whisper spells it, unless ears.loop_commands_only is 0."""
    if str(cfg.get("ears.loop_commands_only", "1")).strip().lower() in ("0", "false", "off", "no"):
        return True
    found = SAID_NAME.search(text or "")
    return bool(found and not re.search(r"\w", (text or "")[:found.start()]))


# Speech control dims what plays for as long as it is on, so his voice is not lost under the
# music: a line was refused and another misheard with Spotify at full volume (2026-11-11).
LOOP_HOLD = {"hold": None}
LOOP_DIM_TO = 25
# Acts that can start sound playing: the dim is taken again after them.
REDIM_AFTER = ("play", "next", "previous", "unmute", "volume_set", "volume_up", "open_thread", "browser_tab")


def loop_dim_to(cfg):
    try:
        return max(0, min(100, int(float(cfg.get("ears.loop_dim_to") or LOOP_DIM_TO))))
    except (TypeError, ValueError):
        return LOOP_DIM_TO


def redim():
    """Gives the dim back and takes it again, so a song he just started is dimmed too."""
    hold = LOOP_HOLD["hold"]
    if hold is None:
        return
    hold.__exit__(None, None, None)
    hold.__enter__()


def voice_loop(mic, settings, speaker, vad, detector=None, tap=None, dictation=None):
    """"Diablo, start voice loop": every line is a request, no name, until he says stop voice
    loop or nothing is said for ears.loop_idle_s. Sound is not held in the loop, so music
    keeps playing; the voice check on each line keeps a song from counting."""
    cfg = settings.get()
    try:
        idle_s = min(max(float(cfg.get("ears.loop_idle_s") or LOOP_IDLE_S), 10.0), 1800.0)
    except (TypeError, ValueError):
        idle_s = LOOP_IDLE_S
    log.info("speech control on, ends after %.0f s of nothing", idle_s)
    set_state("listening", loop=True)
    deskmode.hold(True, ADDRESSED["persona"])
    feedback.mode(True)
    LOOP_HOLD["hold"] = speakers.Hold(mode="dim", dim_to=loop_dim_to(cfg), gap=0)
    LOOP_HOLD["hold"].__enter__()
    mic.drain()
    last = time.monotonic()
    cut = False
    while listening() and time.monotonic() - last < idle_s and not SETUP_ASKED.is_set():
        if not cut:
            cut = say_ready(mic, speaker, settings.get(), detector, tap)
            if not cut and practice.waiting(busy=bool(PENDING.size())) and not practice.WAITING.after_him():
                cut = practice.run(PracticeDesk(mic, settings, speaker, vad, detector, tap))
                set_state("listening", loop=True)
                last = time.monotonic()
            if cut:
                drained(mic)
        said = take_over() if cut else None
        if cut:
            last = time.monotonic()
        try:
            if said is not None:
                result = loop_turn(mic, settings, speaker, vad, detector, tap, dictation, said=said)
            elif cut:
                result = name_in_loop(mic, settings, speaker, vad, detector, tap)
            else:
                result = loop_turn(mic, settings, speaker, vad, detector, tap, dictation)
        except Exception:
            log.exception("loop turn failed")
            result = None
        if result == STOP:
            break
        cut = result == CUT
        if result:
            last = time.monotonic()
            drained(mic)
            if detector is not None:
                detector.reset()
    log.info("speech control off")
    hold, LOOP_HOLD["hold"] = LOOP_HOLD["hold"], None
    if hold is not None:
        hold.__exit__(None, None, None)
    set_state("asleep", loop=False)
    deskmode.hold(False)
    feedback.mode(False)
    return False


LIVE_QUIET_S = 1.0
OPEN_MIC = {"paused": False, "retry_at": 0.0}
OPEN_MIC_BACKOFF_S = 10.0
_GUARD_CACHE = {"at": 0.0, "locked": False, "call": False}
GUARD_TTL_S = 1.0
USER_ENDED = ("he said so", "he said stop", "escape")
LIVE_STATE = {"active": False, "muted": False, "want": None}
_live_lock = threading.Lock()


def live_mode_snapshot():
    with _live_lock:
        return {"active": LIVE_STATE["active"], "muted": LIVE_STATE["muted"]}


def is_live_muted():
    with _live_lock:
        return bool(LIVE_STATE["muted"])


def set_live_muted(muted=None):
    with _live_lock:
        LIVE_STATE["muted"] = (not LIVE_STATE["muted"]) if muted is None else bool(muted)
        now_muted = LIVE_STATE["muted"]
    deskmode.set_live_muted(now_muted)
    return now_muted


def request_live_mode(on=None):
    if not modules.on("live"):
        return False
    with _live_lock:
        target = (not LIVE_STATE["active"]) if on is None else bool(on)
        LIVE_STATE["want"] = target
        return target


def open_mic_on(cfg):
    return str((cfg or {}).get("ears.open_mic", "off")).strip().lower() not in ("0", "false", "off", "no")


def guests_over():
    return bool(REPORT is not None and getattr(REPORT, "guests", None))


def open_mic_guarded(dictation=None, fresh=False):
    if guests_over():
        return "guests"
    if dictation is not None and dictation.busy():
        return "dictation"
    now = time.monotonic()
    if fresh or now - _GUARD_CACHE["at"] >= GUARD_TTL_S:
        _GUARD_CACHE["locked"] = bool(locked())
        _GUARD_CACHE["call"] = bool(duck.DUCK.calls())
        _GUARD_CACHE["at"] = now
    if _GUARD_CACHE["locked"]:
        return "locked"
    if _GUARD_CACHE["call"]:
        return "call"
    return ""


def live_loop(mic, settings, speaker, vad, detector=None, tap=None, dictation=None, open_mic=False):
    """Live mode: 0% connected to normal mode. Never shows Diablo's face or plays any voice/chime,
    keeps the mic and streaming transcription on continuously with 0 ms gaps unless muted from the pill,
    and runs any background task without ever interrupting listening or speaking aloud."""
    guard = open_mic_guarded(dictation, fresh=True) if open_mic else ("locked" if locked() else "")
    if guard:
        return "guarded" if open_mic else False
    check = lambda audio: talk_ok(audio, settings.get(), sound_slack(tap))
    desk = livedesk.Desk(check, open_mic=True) if open_mic else livedesk.Desk(check)
    if not desk.start():
        return False
    log.info("live mode on%s", " (open mic)" if open_mic else "")
    after = time.monotonic()
    guarded_why = ""
    clapper = clap.ClapDetector()
    with _live_lock:
        LIVE_STATE["active"] = True
        if LIVE_STATE["want"] is True:
            LIVE_STATE["want"] = None
        muted_now = LIVE_STATE["muted"]
    try:
        set_state("asleep", loop=False)
        deskmode.hold(True, ADDRESSED["persona"], live_mode=True, muted=muted_now)
        while listening() and desk.running() and not SETUP_ASKED.is_set():
            with _live_lock:
                want = LIVE_STATE["want"]
            if want is False:
                LIVE_STATE["want"] = None
                break
            if open_mic:
                if not open_mic_on(settings.get()):
                    log.info("open mic switched off in settings")
                    break
                guarded_why = open_mic_guarded(dictation)
                if guarded_why:
                    log.info("open mic paused by guard: %s", guarded_why)
                    break
            try:
                while not desk.todo.empty():
                    item = desk.todo.get_nowait()
                    desk.run(live_request, mic, settings, speaker, detector, tap, *item, open_mic=open_mic)
                if is_live_muted():
                    clapper.reset()
                    deskmode.set_live_hearing(False)
                    try:
                        stamp, block = mic.read(timeout=0.05)
                        after = stamp + len(block) / wake.RATE
                    except (queue.Empty, AttributeError):
                        time.sleep(0.05)
                    continue
                after = live_line(mic, settings, vad, tap, dictation, desk, after, open_mic=open_mic, clapper=clapper) or after
            except Exception:
                log.exception("live line failed")
                after = time.monotonic()
                time.sleep(0.05)
    finally:
        with _live_lock:
            LIVE_STATE["active"] = False
            LIVE_STATE["muted"] = False
        desk.stop(guarded_why or "the ears ended it")
        log.info("live mode off: %s", desk.ended)
        set_state("asleep", loop=False)
        deskmode.hold(False)
    desk.settle()
    while not desk.todo.empty():
        live_request(mic, settings, speaker, detector, tap, *desk.todo.get_nowait(), **({"open_mic": True} if open_mic else {}))
    set_state("asleep", loop=False)
    if open_mic:
        if desk.ended in USER_ENDED:
            return "user_stopped"
        if guarded_why:
            return "guarded"
    return False


def live_line(mic, settings, vad, tap, dictation, desk, after, open_mic=False, clapper=None):
    """Hears one line of live mode continuously without dropping a millisecond between utterances."""
    cfg = dict(settings.get())
    cfg["ears.turn_max_s"] = cfg.get("ears.loop_turn_max_s") or LOOP_TURN_MAX_S
    new_reply()
    tl = timeline.Timeline("live")
    live = live_words(cfg, tl, shows=lambda words: False, send=lambda *a, **k: False)
    if dictation is None or not dictation.busy():
        live.desk = desk

    def on_block(block, stamp):
        if clapper is None or not getattr(desk, "audio_triggers", None):
            return
        suppressed = bool(tap is not None and getattr(tap, "level", lambda *_: 0.0)(0.15) > 0.06)
        for kind in clapper.feed(block, suppressed=suppressed):
            if kind in desk.audio_triggers:
                desk.trigger(kind)

    try:
        heard = record(mic, cfg, after, vad, no_speech_s=LOOP_LISTEN_S, tl=tl, judge=own_voice(cfg, tap), live=live,
                       ends=lambda quiet, _: quiet >= LIVE_QUIET_S, quiet_from=LIVE_QUIET_S,
                       on_block=on_block if clapper is not None else None,
                       interrupt=lambda: not desk.running() or is_live_muted() or LIVE_STATE.get("want") is False or (
                           open_mic and (
                               not open_mic_on(settings.get()) or bool(open_mic_guarded(dictation))
                           )
                       ),
                       interrupt_quiet_s=0.1)
    except BaseException:
        tl.drop_live()
        raise
    if not heard[1]:
        tl.drop_live()
        return heard.until
    tl.rebase("speech_start")
    desk.run(live_heard, cfg, heard, tl, desk, live.desk is not None)
    return heard.until


def live_heard(cfg, heard, tl, desk, ours):
    """A finished line of live mode: whose it was, its words in full, and what became of it."""
    line = tl.live.id
    noise = False
    try:
        ok, voice = talk_ok(heard[0], cfg) if ours else (False, None)
        tl.note(unchecked=ours and untold(cfg, voice) or None)
        text = transcribe(heard[0], cfg, tl) if ok else ""
        noise = not ok or stt.is_noise(text)
        tl.note(text=text, recording=recordings.keep(heard[0], text, "live", False) if text else None)
        if noise:
            tl.note(outcome="noise" if ok else "refused" if ours else "ignored, dictating")
            desk.drop(line)
            return
        if bare_name(text):
            tl.note(outcome="only the name")
            desk.drop(line)
            return
        if loop_to_claude(cfg, text) and not livedesk.wanted(text):
            got = desk.over(line, text)
            if not got.get("acted") and not deskmode.is_action_order(text):
                tl.info["background"] = True
                desk.todo.put((cfg, tl, text))
                return
        else:
            got = desk.over(line, text)
        tl.live.keep = bool(got.get("acted"))
        if got.get("acted"):
            audit = got.get("audit") or {}
            outcome = audit.get("did") or got.get("rule") or "live session"
            tl.note(outcome=outcome, verdict=audit.get("verdict"))
            if audit.get("did"):
                tl.live.outcome = f"{audit.get('verdict') or 'done'}: {audit['did']}"
        elif got.get("asks") and deskmode.is_direct_question(got["asks"]):
            if live_plain(cfg, tl, text) or not desk.running():
                return
        elif got.get("said") != "talk" and desk.running():
            live_plain(cfg, tl, text)
        else:
            tl.note(outcome="talk, left alone")
        if got.get("asks") and deskmode.is_direct_question(got["asks"]) and desk.running():
            tl.info["background"] = True
            desk.todo.put((cfg, tl, got["asks"]))
    except Exception:
        log.exception("live line failed")
        desk.drop(line)
    finally:
        if not tl.info.get("background"):
            tl.drop_live(noise=noise)
            tl.mark("end")
            tl.save()


def live_plain(cfg, tl, text):
    """A line nothing in the window was meant by may still be a plain command: the volume, a workspace, the next song."""
    try:
        found = control(cfg, text, with_recent(commands.desktop_state()))
    except (httpx.HTTPError, ValueError) as error:
        log.warning("live: control call failed: %s", error)
        return False
    note_control(tl, found)
    act = found.get("act")
    if isinstance(act, dict) and act.get("action") in livedesk.PLAIN and early_sure(found):
        run_act(act, tl, cfg)
        if act["action"] in REDIM_AFTER:
            redim()
        return True
    tl.note(outcome="nothing here by that name")
    return False


def live_request(mic, settings, speaker, detector, tap, cfg, tl, text, open_mic=False):
    """A background task or question in live mode: always silent, never spoken aloud, never queued into
    normal-mode speech (PENDING), and never shows Diablo's face."""
    tl.info.pop("background", None)
    try:
        took_line(tl, personas.named(text))
        if LIVE_STATE.get("active"):
            tl.points.pop("hub_sent", None)
            tl.points.pop("hub_back", None)
            context = surroundings.lines()
            words = answer_words(cfg, text, context, None, commands.desktop_state(), tl, lambda *a, **k: None,
                                 None, None, None, silent=True)
            if words:
                deskmode.set_live_message(words)
        else:
            named_request(mic, speaker, detector, tap, cfg, tl, text, commands.desktop_state(), pictures=False,
                          silent=True, on_silent_reply=deskmode.set_live_message)
    finally:
        tl.drop_live()
        if not tl.info.get("background"):
            tl.mark("end")
            tl.save()


# While he talks, his own voice fills the mic. The voice check gets this much slack, since
# the clip it judges is Marcus mixed with him; the speaker tap is what keeps his own
# "Diablo" from counting.
BARGE_SLACK = 0.1
MIN_BARGE_BLOCKS = 12
# A name heard over his own voice, through the echo canceller, must be at least this loud: the
# loudest 80 ms of the last second, in dB of full scale. On the desk box (2026-12-11) his own
# "Diablo" from the speakers fired the detector at -47 to -57 dB after cancelling, while 95% of
# Marcus's 368 kept wakes peak above -42 dB and half above -27 dB. A line that says a name itself
# asks for more, in case the speakers are turned up a lot.
BARGE_FLOOR_DB = -42.0
BARGE_FLOOR_NAMED_DB = -34.0
BARGE_WINDOW = 13


# Mic blocks kept from a reply, about four seconds, for an answer that starts before it is over.
TAIL_BLOCKS = 50
TAIL = practice.Tail()


def barge_on(cfg):
    """Whether the name can cut a clip off while it plays (setting ears.barge)."""
    return str((cfg or {}).get("ears.barge", "1")).strip().lower() not in ("0", "false", "off", "no")


def barge_floor(cfg, line=""):
    """How loud a name over his own voice must be, in dB: stricter while the line playing says a
    name itself (ears.barge_floor_db, ears.barge_floor_named_db)."""
    key, default = (("ears.barge_floor_named_db", BARGE_FLOOR_NAMED_DB) if SAID_NAME.search(line or "")
                    else ("ears.barge_floor_db", BARGE_FLOOR_DB))
    try:
        return max(-90.0, min(0.0, float((cfg or {}).get(key, default))))
    except (TypeError, ValueError):
        return default


def heard_lines(tl, speaker):
    """Keeps on the turn the lines of this part of the reply that were said to the end: an answer
    is spoken in more than one part (its first lines, then the rest)."""
    lines = list(getattr(speaker, "lines", None) or [])
    if tl is not None:
        tl.info.setdefault("heard_lines", []).extend(line for line, state in lines if line and state == "done")
    return lines


def sent_report(cfg, tl, speaker):
    """Hands the hub what the voice was sent for this part of a reply."""
    sent = list(getattr(speaker, "sent", None) or [])
    if sent:
        speaker.sent = []
        if tl is not None:
            hubclient.report_sent(cfg, tl.info.get("client_id"), sent)


def cut_report(cfg, tl, speaker):
    """Hands the hub what Marcus heard of a reply he cut off, and keeps it on the turn."""
    lines = heard_lines(tl, speaker)
    cut_in = next((line for line, state in lines if line and state == "interrupted"), "")
    if not cut_in:
        cut_in = str(getattr(speaker, "line", "") or "")
    if tl is not None:
        tl.note(cut_in=cut_in[:300] or None)
        client_id = tl.info.get("client_id")
        if client_id:
            hubclient.report_cut(cfg, client_id, list(tl.info.get("heard_lines") or []), cut_in)


def among_people(dictation=None):
    """Whether his talk is likely to be for somebody else: a window he dictates into, a call, or guests."""
    return bool((dictation is not None and dictation.busy()) or guests_over() or duck.DUCK.calls())


OVER = {"said": None, "dictation": None, "after": None, "tl": None, "until": 0.0}
OVER_FRESH_S = 6.0
AFTER_REPLY_S = 4.0
WAIT_S = 8.0


def take_over():
    """What he said over the reply that was just stopped, for turn(said=...), once, or None."""
    said, OVER["said"] = OVER["said"], None
    return said if said is not None and time.monotonic() - said["at"] < OVER_FRESH_S else None


def heard_asking(who):
    """Holds the question open that he heard to its end before he talked over the rest, so his words can be the
    answer. One he never heard asks him nothing."""
    heard = sentences.key(" ".join(captions.words_heard()))
    asked = [part for _, line in REPLY_LINES if getattr(line, "who", None) in (None, who)
             for part in sentences_of(str(line)) if asks(part) and sentences.key(part) in heard]
    if asked:
        hold_question(" ".join(asked), who)
    return bool(asked)


def keep_listening(over, tl=None):
    """The reply of tl was said to its end: he can still answer it without the name for AFTER_REPLY_S."""
    if over is None:
        return
    over.after()
    OVER.update(after=over, tl=tl, until=time.monotonic() + AFTER_REPLY_S)


def drained(mic):
    """Lets go of what the mic holds, except while he may be answering the reply that just ended or said something over
    one."""
    if OVER["said"] is None and OVER["after"] is None:
        mic.drain()


def after_reply(mic, stamp, block, cfg):
    """One mic block after a reply. What he said to it once it is surely him, for turn(said=...), else None. The last of
    the reply can still be in the room, so a block the echo canceller cleaned counts there too."""
    over = OVER["after"]
    if over is None:
        return None
    late = stamp - OVER["until"]
    if late > 0 and not over.open(late):
        OVER["after"] = None
        return None
    if not talked_over(over, stamp, block, mic.cleaned(stamp) or not ownsound.gated(cfg, stamp), SPEAKER["speaker"], aloud=False):
        return None
    OVER["after"] = None
    log.info("he answers the reply without the name: %s", over.last.text[:80])
    return {"audio": over.taken(), "until": stamp, "tl": OVER["tl"], "why": over.why, "at": time.monotonic()}


def watch_over(cfg, speaker, mic=None):
    """What listens for him talking over this reply without the name, or None while that is off."""
    if not modules.on("talkover") or not talkover.wanted(cfg) or not barge_on(cfg):
        return None

    def read(clip):
        text = transcribe(clip, cfg)
        return "" if stt.is_noise(text) else text

    def own(clip):
        canceller = getattr(mic, "echo", None)
        return canceller is not None and canceller.own(clip)

    try:
        return talkover.watch(cfg, read, line=lambda: getattr(speaker, "line", ""),
                              away=lambda: among_people(OVER["dictation"]), own=own)
    except Exception:
        log.exception("nothing listens for him talking over this reply")
        return None


def over_reply(cfg, speaker, mic=None):
    over = watch_over(cfg, speaker, mic)
    return {} if over is None else {"over": over}


def talked_over(over, stamp, block, usable, speaker, aloud=True):
    """One mic block for the watch on a reply. True when he has the floor now, and the reply is to stop."""
    if OVER["dictation"] is not None and OVER["dictation"].busy():
        due = over.drop("dictating")
    else:
        due = over.feed(stamp, block) if usable else over.skip(stamp, block)
    if not aloud:
        return due == talkover.CUT
    if due == talkover.HUSH:
        speaker.hush()
        log.info("quiet, somebody talks over the reply")
    elif due == talkover.GO_ON:
        speaker.go_on()
        log.info("going on with the reply, %s", over.why)
    return due == talkover.CUT


def stop_reply(speaker, done, cancel, cfg, tl):
    """Stops the reply for good and tells the hub what he heard of it."""
    cancel.set()
    if isinstance(speaker, textonly.Page):
        return
    speaker.cut_clips()
    # Repeat the stop until playback is gone: one stop can land between the clip
    # starting and the speaker marking itself as speaking.
    until = time.monotonic() + 3.0
    while not done.is_set() and time.monotonic() < until:
        speaker.stop_now()
        done.wait(0.05)
    if not done.is_set():
        log.warning("reply still fetching after the cut; it will not play")
    try:
        cut_report(cfg, tl, speaker)
    except Exception:
        log.exception("could not report the cut")


def speak_until_named(mic, speaker, words, cfg, detector, tap, tl=None, marks=("tts_ready", "spoken"),
                      on_heard=None, on_done=None, over=None):
    """Speaks the reply while still listening for the name. True when Marcus said it, or talked over the reply
    without it when over, from watch_over(), listens for that. What he said then waits in OVER for the next turn."""
    import threading

    done, cancel = threading.Event(), getattr(tl, "cancel", None) or threading.Event()

    def talk():
        try:
            if not isinstance(words, str):
                # One line after another, each fetched while the one before plays; a cut drops
                # the line playing and every one behind it.
                speaker.say_stream(words, cfg, interruptible=False, on_heard=on_heard, on_done=on_done, cancel=cancel,
                                   on_ready=lambda: tl.mark(marks[0]) if tl is not None else None)
                if tl is not None and not cancel.is_set():
                    tl.mark(marks[1])
                return
            if vstate.is_deaf():
                captions.unheard(words)
                return
            # Fetch, then play, so a cut during the fetch means nothing plays at all.
            speaker.prime()
            with getattr(speaker, "may_grow", contextlib.nullcontext)():
                fetched = speaker.fetch_face(words, cfg, eyes_wait=0.0)
            if tl is not None:
                tl.mark(marks[0])
            if fetched and not cancel.is_set():
                speaker._speak([fetched], False, cfg, on_heard=on_heard, on_done=on_done)
                if tl is not None:
                    tl.mark(marks[1])
            else:
                captions.unheard(words)
        except Exception:
            log.exception("turn failed while speaking")
        finally:
            done.set()

    mic.drain()
    detector.reset()
    # Only this part's lines: a cut before its first clip must not count the last reply's.
    speaker.lines, speaker.line = [], ""
    TAIL.drop()
    tail = collections.deque(maxlen=TAIL_BLOCKS)
    threading.Thread(target=talk, daemon=True).start()
    history = []
    mute = ownsound.Mute()
    OVER.update(said=None, after=None)
    barge = barge_on(cfg) and hasattr(mic, "cleaned")
    while not done.is_set():
        try:
            stamp, block = mic.read(timeout=0.5)
        except queue.Empty:
            continue
        cleaned = barge and mic.cleaned(stamp)
        tail.append((stamp, block, cleaned))
        if over is not None and talked_over(over, stamp, block, cleaned or not ownsound.gated(cfg, stamp), speaker):
            log.info("he talks over the reply, %s: %s", over.why, over.last.text[:80])
            if tl is not None:
                tl.mark(marks[1])
                tl.note(cut_off=True, talked_over=over.why)
            OVER["said"] = {"audio": over.taken(), "until": stamp, "tl": tl, "why": over.why, "at": time.monotonic()}
            stop_reply(speaker, done, cancel, cfg, tl)
            return True
        was_over = mute.over
        if mute.skip(cfg, stamp, detector, cleaned=cleaned):
            history = []
            continue
        if mute.over != was_over:
            history = []
        history = (history + [block])[-20:]
        if not detector.feed(wake.to_int16(block)):
            continue
        if tap is not None and tap.said_name(at=stamp):
            log.info("his own name in his reply, not an interruption%s",
                     f" ({echo.level_db(history[-BARGE_WINDOW:]):.1f} dB)" if mute.over else "")
            detector.reset()
            continue
        if mute.over:
            # Heard through the echo canceller while a clip plays: what is left of his own voice
            # is quiet, Marcus calling over it is not.
            loud, floor = echo.level_db(history[-BARGE_WINDOW:]), barge_floor(cfg, getattr(speaker, "line", ""))
            if loud < floor:
                log.info("name over the reply refused, %.1f dB under the %.1f dB floor", loud, floor)
                detector.reset()
                continue
        # Under a second in, the clip is mostly his own voice and a voiceprint of it means
        # little; the speaker tap above is the guard there.
        if len(history) >= MIN_BARGE_BLOCKS:
            ok, voice = speaker_ok(np.concatenate(history), cfg, slack=BARGE_SLACK, word=detector.word)
        else:
            ok, voice = True, None
        if not ok:
            log.info("name over the reply refused, voice %.3f", voice)
            detector.reset()
            continue
        log.info("interrupted at %.3f by %s%s", detector.last, detector.word,
                 f", {echo.level_db(history[-BARGE_WINDOW:]):.1f} dB over the reply" if mute.over else "")
        if tl is not None:
            tl.mark(marks[1])
            called = personas.valid(detector.word)
            tl.note(cut_off=True, cut_over=mute.over or None,
                    cut_by=called if called and called != speaking_as(tl) else None)
        address(detector.word)
        stop_reply(speaker, done, cancel, cfg, tl)
        return True
    heard_lines(tl, speaker)
    TAIL.keep(tail, ownsound.GATE.ended() or time.monotonic())
    keep_listening(over, tl)
    return False


def run():
    from . import ears_api
    from .ears_train import Session
    from .tts import Speaker
    from .vad import SileroVAD

    global LIVE, REPORT
    # Before any thread starts: a service started ahead of the compositor has no WAYLAND_DISPLAY,
    # and every paste, key and hyprctl call would fail until a restart (2026-11-16).
    filled = window.fill_session(os.environ)
    if filled:
        log.info("the session did not hand over %s; found them in the runtime dir", ", ".join(filled))
    missing = [name for name in ("WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE") if not os.environ.get(name)]
    if missing:
        log.warning("no %s found: pasting, keys and windows may fail until the session is up",
                    " or ".join(missing))
    cfg = load_config()
    cut_off, was_listening = caught.left(), listened_lately()
    deskmode.end()
    REPORT = HubReport(cfg)
    atexit.register(REPORT.stop)
    from . import onair

    if onair.installed():
        atexit.register(onair.OnAir(cfg).stop)
    atexit.register(rested)
    timeline.ON_SAVE.append(lambda row: hubclient.report_timing(cfg, timeline.hub_report(row)))
    settings = Settings(cfg)
    # Jev straight from here for speech control and early ends, on the hub's own rules.
    try:
        jevfast.bind(settings)
    except Exception:
        log.exception("direct Jev unavailable, every Jev call goes through the hub")
    vad = SileroVAD(cfg["silero_path"])
    speaker = Speaker(cfg, _Quiet())
    SPEAKER["speaker"] = speaker
    speaker.on_feeling = show_feeling
    # The cached lines for the current voice, the beat among them; missing ones are fetched once.
    phrases.start(settings.get, speaker, log)
    # Only the wake-path voiceprint warms at start; the CUDA mouth aligner and fallback Kokoro
    # stay unloaded while idle and warm asynchronously on wake / fallback so idle VRAM stays at 0.
    warming = time.monotonic()
    voice_s = voiceid.warm()
    log.info("warm in %.1f s (voiceprint %s), listening", time.monotonic() - warming,
             f"{voice_s:.1f} s" if voice_s is not None else "off")
    # No gap before a reply. With one, a cut that lands in the gap is cleared when the
    # gap ends and the old reply plays over the next turn.
    speaker._gap = lambda: 0.0
    LIVE = live = ears_api.Live()
    chime.install(playback.Output(idle_s=chime.IDLE_S))
    speakers.Hold.recover()
    duck.DUCK.start()
    atexit.register(mouth.close)
    atexit.register(duck.DUCK.stop)
    atexit.register(speakers.shutdown)
    signal.signal(signal.SIGTERM, stopped)
    with Mic(cfg) as mic:
        ears = {"detector": None, "tap": speakers.Speakers()}

        def reload():
            if ears["tap"] is not None:
                ears["tap"].close()
            ears["tap"] = speakers.Speakers()
            ears["detector"] = wake.Detector() if wake.trained_words() else None
            if ears["detector"] is not None:
                log.info("wake models loaded: %s", ", ".join(
                    f"{name} at {threshold:.3f}" for name, threshold in ears["detector"].thresholds.items()))

        def start_session(fresh, retrain, quiet=False, word=None):
            if not retrain:
                set_state("training")
            own = Speaker(cfg, _Quiet(), gap=lambda: 0.3, turn=speaker._turn)
            if word == ears_api.STOPS:
                return teach.Teach(cfg, mic, settings, live=live, tap=ears["tap"], speaker=own).start()
            own.persona = wake.word_of(word).name
            return Session(cfg, mic, settings, live=live, tap=ears["tap"], fresh=fresh, retrain=retrain,
                           speaker=own, quiet=quiet, word=word).start()

        def speaker_level():
            tap = ears["tap"]
            return tap.level(0.2) if tap is not None else 0.0

        dictation = modules.start(cfg, settings.get).get("dictation")
        atexit.register(modules.stop)
        controller = ears_api.Controller(live, start_session, listening, set_listening,
                                         mic.take_level, speaker_level,
                                         on_wait=SETUP_ASKED.set, on_offer=offer, busy=busy, on_clip=play_clips,
                                         on_read=read_aloud, on_read_stop=stop_reading,
                                         live_state=live_mode_snapshot, on_live_mute=set_live_muted,
                                         on_live_mode=request_live_mode,
                                         on_open=lambda key: open_up(settings.get(), key))
        try:
            ears_api.serve(controller)
        except OSError as error:
            log.warning("control panel unavailable: %s", error)
        reload()
        if cut_off or was_listening:
            threading.Thread(target=recover, args=(cut_off, settings), name="cut-off", daemon=True).start()
        loop(mic, settings, speaker, vad, controller, ears, reload, live, cfg, dictation)


WARM_WAIT_S = 20


def stopped(*_):
    """The service is being stopped: a line he is in the middle of stays on file for the next run."""
    caught.hold()
    sys.exit(0)


# A line the last run was killed in the middle of (voice/caught.py): what was caught of it waits here for his
# word, and nothing runs on it without that. The question never repeats his words: they are on the card only, since
# others may be in the room.
CUT = {"text": "", "kind": "", "question": "", "lines": [], "n": 0, "told": False}
_cut_lock = threading.Lock()
CUT_SAY = {
    "ask": "I crashed while you were talking. What I caught is on your screen. You can say the rest, or should I go on with it?",
    "ask_type": "I crashed while you were dictating. What I caught is on your screen. Should I type it into the window you are in now?",
    "practice": "I crashed and cut off your answer. Please answer again.",
    "lost": "I crashed and cut you off. What you said is lost, so you have to say it again.",
    "maybe_lost": "I crashed while listening. If you were saying something, it is lost.",
    "title": "What I caught",
}
CUT_CARD = "cut-off"
# What became of a line that only answered about the cut off one: kept with it in the chat, so it never reads as unanswered.
CUT_DID = {"waiting": "the ears kept the line a crash cut off waiting for his word", "let_go": "the ears let go of the line a crash cut off"}
# The voice check of a recovered line hears this much of it, from its start, middle and end: the whole of a long one
# would hold the voiceprint thread while a wake waits for it.
CUT_CHECK_S = 8.0
CUT_TELL_S = 120.0
CUT_POLL_S = 0.5
# Never joined with a line of another sort: one is typed, one is asked for again, and every other one is sent.
CUT_APART = ("dictation", "practice")
CUT_READ_WAITS = (0, 2, 5, 10)
YES = re.compile(r"^\W*(?:(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please|correct|right|exactly|absolutely|definitely|of course|do it|go for it|"
                 r"that'?s (?:it|right)|that was it|type it|do|just)\W*)+$", re.I)
GO_ON = re.compile(r"^\W*(?:(?:yes|yeah|yep|sure|ok(?:ay)?|please|absolutely|of course)\W+)*(?:go on|go ahead|carry on|continue|send it|use (?:it|that)|run (?:it|that))"
                   r"(?:\W+and (?:send|type|use|run|do|finish) (?:it|that))?"
                   r"(?:\W+(?:with (?:it|that)|then|please|" + NAME_WORDS + r"))*\W*$", re.I)
AGREED = re.compile(r"^\W*(?:(?:yes|yeah|yep|sure)\W+(?:that'?s (?:fine|good|great|ok(?:ay)?)|you (?:can|may|should)|i do)|"
                    r"(?:(?:yes|yeah|yep|sure)\W+)?that would be (?:great|good|nice|perfect))(?:\W+please)?\W*$", re.I)
TYPE_IT = re.compile(r"^\W*(?:(?:yes|yeah|yep|sure|ok(?:ay)?|please|go ahead|go on|and)\W+)*(?:type|paste) (?:it|that)(?: (?:in|out|here|there|now|in here|in there))?"
                     r"(?:\W+(?:please|" + NAME_WORDS + r"))*\W*$", re.I)
_IT = r"(?:it|that|this|them|anything|any of (?:it|that)|the (?:line|message|request))"
DROP = re.compile(r"^\W*(?:(?:no|nah|nope|not|oh|please|just|actually|ok(?:ay)?|well|yeah)\W+)*(?:no|nah|nope|stop(?: (?:it|that))?|never ?mind|forget (?:it|that|about (?:it|that))|"
                  r"(?:drop|skip|leave|ignore|delete|remove|discard|scrap|clear) " + _IT + r"|cancel(?: " + _IT + r")?|"
                  r"(?:please )?(?:don'?t|do not)(?: (?:bother|go on|continue|(?:type|send|do|use|run|say|keep|want|need) " + _IT + r"))?(?: with " + _IT + r")?|"
                  r"i (?:don'?t|do not) (?:want|need) " + _IT + r"(?: to)?|not " + _IT + r"|(?:it'?s|that'?s) not (?:it|that|right|needed)|no need)"
                  r"(?:\W+(?:any ?more|thanks?|thank you|please|" + NAME_WORDS + r"))*\W*$", re.I)
WAIT = re.compile(r"^\W*(?:(?:oh|um|uh|no|ok(?:ay)?|just|please)\W+)*(?:wait|hold on|hang on|not (?:now|yet)|later|maybe(?: later)?|"
                  r"(?:just )?(?:one|a) (?:second|sec|moment|minute)|give me (?:one|a) (?:second|sec|moment|minute)|let me (?:think|see|look|read(?: it)?)|"
                  r"i don'?t know|i'?m not sure|not sure|(?:it|that)'?s (?:fine|ok(?:ay)?)|what|huh|h+m+|sorry|pardon)"
                  r"(?:\W+(?:thanks?|thank you|please|" + NAME_WORDS + r"))*\W*$", re.I)
# A word that may be turning the line down, asking for time or asking about it. An answer with one in it, when it is short or
# opens with it, changes nothing and the line goes on waiting.
DOUBT = re.compile(r"\b(?:no|nah|nope|not|never|nothing|none|don'?t|do not|won'?t|can'?t|shouldn'?t|didn'?t|wasn'?t|isn'?t|stop|quit|abort|enough|cancel|forget|"
                   r"drop|skip|leave|delete|remove|scrap|rid|rather|changed|wait|hold|hang|later|mind|unsure|sure|maybe|seconds?|moments?|minutes?|"
                   r"ignore|dismiss|discard|clear|throw|let it go|wouldn'?t|doesn'?t|negative|already|crash(?:ed)?|catch|caught|read it|it say)\b", re.I)
# How the rest of a sentence plainly opens. Only such words are sent along at once; any others he is asked about first.
GOES_ON_WITH = re.compile(r"^\W*(?:and|or|then|with|to|in|on|at|for|from|of|so that|because)\b", re.I)
DOUBT_WORDS, DOUBT_OPENS = 6, 4
SAYS_YES = re.compile(r"^\W*(?:yes|yeah|yep|sure)\b", re.I)
NOT_THAT = re.compile(r"^\W*(?:no|nah|nope)\b", re.I)


def listened_lately():
    """Whether the last run ended, within caught.KEEP_S, while the ears were listening to him."""
    try:
        was = json.loads(STATE_FILE.read_text())
        return was.get("state") == "listening" and 0 <= time.time() - float(was.get("at") or 0) <= caught.KEEP_S
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def _stretches(audio):
    """CUT_CHECK_S of audio from its start, its middle and its end, or all of it when it is not longer."""
    size = int(CUT_CHECK_S * wake.RATE)
    if len(audio) <= 3 * size:
        return audio
    middle = (len(audio) - size) // 2
    return np.concatenate([audio[:size], audio[middle:middle + size], audio[-size:]])


def reread(line, cfg):
    """The words of a cut off line, "" when they are lost, or None when it was no line of his: somebody else's voice,
    or sound with no words in it. Read on this box only, with no cloud behind it."""
    if line.read:
        return line.words
    # The setting that sends every clip to the hub does not count here: from there it may go on to a cloud.
    cfg = {**cfg, "stt_via": "gvoice"}
    audio, so_far = line.audio() if line.again() else np.zeros(0, dtype=np.float32), line.words
    if len(audio) and not talk_ok(_stretches(audio), cfg, slack=line.slack)[0]:
        log.info("the line cut off was not his voice")
        if not line.said:
            return None
        # Somebody else spoke in the open piece of a dictation; the pieces before it are his.
        audio, so_far = audio[:0], ""
    words = so_far if line.kind == "practice" else ""
    silent = False
    if len(audio) and not words:
        for wait in CUT_READ_WAITS:
            time.sleep(wait)
            try:
                words = transcribe(audio, cfg)
                silent = stt.is_noise(words)
                break
            except Exception as error:
                log.warning("the line cut off could not be read yet: %s", error)
    if stt.is_noise(words):
        words = so_far
    words = " ".join(part for part in (line.said, words) if part.strip()).strip()
    if bare_name(words) or line.kind == "loop" and words and not loop_to_claude(cfg, words):
        return ""
    if not words:
        return None if silent else ""
    line.keep(words)
    return words


def recover(lines, settings):
    """Tells him about the lines the last run was cut off in: what was caught of them on a card, and a question
    whether to go on with it, or plainly that it is lost. On a thread, so the ears hear his name meanwhile."""
    found, lost = [], not lines
    for line in lines:
        try:
            words = reread(line, settings.get())
        except Exception:
            log.exception("a line cut off could not be recovered")
            words = ""
        if words:
            found.append((line, words))
        else:
            line.done()
            lost = lost or words == ""
    if not found:
        if lost:
            log.warning("a line was cut off by the end of the last run, and nothing of it could be recovered")
            tell_cut(CUT_SAY["lost" if lines else "maybe_lost"], lines[-1].persona if lines else None)
        return
    for _, some in itertools.groupby(found, key=lambda each: each[0].kind if each[0].kind in CUT_APART else ""):
        while CUT["text"]:
            # One question at a time: the one before is still his to answer.
            time.sleep(CUT_POLL_S)
        ask_about(list(some))


def ask_about(found):
    """Puts recovered lines of one sort on the card, as (line, words), and asks about them, or only says it again
    for a practice answer."""
    line = found[-1][0]
    text = " ".join(words for _, words in found)
    log.info("a line of %d words was cut off by the end of the last run, asking him about it", len(text.split()))
    practised = line.kind == "practice"
    say = CUT_SAY["practice" if practised else "ask_type" if line.kind == "dictation" else "ask"]
    presence.show(CUT_SAY["title"], "", [text], kind=CUT_CARD, ttl=caught.KEEP_S, persona=line.persona)
    n = None
    if practised:
        for each, _ in found:
            each.done()
    else:
        with _cut_lock:
            CUT["n"] += 1
            CUT.update(text=text, kind=line.kind, question=_plain(say), told=False, lines=[each for each, _ in found])
            n = CUT["n"]
        timer = threading.Timer(caught.KEEP_S, let_go_cut, args=(n,))
        timer.daemon = True
        timer.start()
    tell_cut(say, line.persona, n, line.id)


def tell_cut(say, persona, n=None, line_id=""):
    """Says it as soon as the ears are free, unless they stay busy or off for CUT_TELL_S. With n it asks about that
    cut off line, unless he has settled it by then. From then on what he says may be about it."""
    if _tell_cut(say, persona, n, line_id) and n is not None:
        with _cut_lock:
            if CUT["n"] == n:
                CUT["told"] = True


def _tell_cut(say, persona, n, line_id):
    until = time.monotonic() + CUT_TELL_S
    while time.monotonic() < until and (n is None or CUT["n"] == n and CUT["text"]):
        if offer(say, ask=n is not None, persona=persona, key=f"cut-off-{line_id or os.getpid()}")[0]:
            return True
        time.sleep(CUT_POLL_S)
    return False


def take_cut(card=True):
    """The cut off line stops waiting for him, and leaves the screen unless card is False. Gives its files, for
    whoever handles it."""
    with _cut_lock:
        lines = CUT["lines"]
        CUT.update(text="", kind="", question="", lines=[])
    if lines and card:
        presence.clear(CUT_CARD)
    return lines


def let_go_cut(n=None, card=True):
    """Nothing comes of the cut off line: it goes for good. With n, only when it is still that one."""
    if n is None or n == CUT["n"]:
        for line in take_cut(card):
            line.done()


def rested():
    """A run that was stopped with nobody talking leaves no word of listening behind, so the next one does not take it
    for a crash."""
    if _last_state == "listening" and not caught.open_lines():
        set_state("asleep")


def goes_on(text):
    """Whether he says to go on with the line that was cut off."""
    return bool(CUT["text"] and GO_ON.match(personas.strip_name(text)))


def doubtful(words):
    """Whether an answer may be turning the cut off line down, asking for time or asking about it, in words DROP and WAIT
    do not know."""
    said = words.split()
    return bool(DOUBT.search(" ".join(said[:DOUBT_OPENS])) or len(said) <= DOUBT_WORDS and DOUBT.search(words))


def cut_line(text, answer_to):
    """What a line of his does with the one a crash cut off, as (text, kind, beside), or None when it has nothing to do
    with it. (the whole request, kind, "") when he says to go on with it or plainly says the rest of it, and ("", kind, "")
    when that is all the line does for now: a no lets it go, a wait or a doubt keeps it waiting. Anything else he says once
    he was asked is a message of its own, answered on its own: (his line, kind, the caught words), and the brain gets the
    caught words beside it, so a question about them is answered from them and the brain, never a pattern, decides whether
    he went on with it. Only an answer to that very question may be a bare yes, and nothing he says before he was asked is
    about it."""
    with _cut_lock:
        held, kind, question, told = CUT["text"], CUT["kind"], CUT["question"], CUT["told"]
    if not held:
        return None
    asks_now = _plain((answer_to or {}).get("question"))
    asked = told and bool(asks_now) and (asks_now in question or question in asks_now)
    if answer_to is not None and not asked:
        return None
    words = personas.strip_name(text).strip().replace("\u2019", "'")
    typed, agreed = kind == "dictation", bool(YES.match(words) or AGREED.match(words))
    if GO_ON.match(words) or typed and TYPE_IT.match(words) or asked and agreed:
        return held, kind, ""
    if asked and DROP.match(words):
        let_go_cut()
        return "", kind, ""
    if asked and WAIT.match(words):
        return "", kind, ""
    if not told or agreed or bare_name(text) or misfired(text):
        return None
    request = not asked or opens_request(text)
    if not request and NOT_THAT.match(words):
        let_go_cut()
        return None
    if typed:
        if not request and asks_back(words):
            return text, kind, held
        if not request and (doubtful(words) or SAYS_YES.match(words)):
            return "", kind, ""
        # He was asked whether to type it, not for the rest of it.
        let_go_cut(card=False)
        return None
    if not request and not asks_back(words):
        if doubtful(words):
            return "", kind, ""
        if GOES_ON_WITH.match(words) and not DOUBT.search(words):
            return f"{held} {words}", kind, ""
    return text, kind, held


ASKS_BACK = re.compile(r"^\W*(?:(?:so|and|but|ok(?:ay)?|well|i mean|wait|sorry|hey)\W+)*(?:what|why|how|who|whom|whose|where|when|which|did|do|does|"
                  r"is|are|was|were|can|could|would|will|should|have|has|had|am)\b", re.I)


def asks_back(words):
    """Whether a line asks him something back: a question mark anywhere, or a question word to open it."""
    return "?" in words or bool(ASKS_BACK.match(words))


def hold_cut_again(text):
    """The hub never got the line that carried the cut off one: it waits for his word again, as it did before."""
    with _cut_lock:
        if CUT["text"]:
            return
        CUT["n"] += 1
        CUT.update(text=text, kind="wake", question=_plain(CUT_SAY["ask"]), told=True, lines=[])
        n = CUT["n"]
    presence.show(CUT_SAY["title"], "", [text], kind=CUT_CARD, ttl=caught.KEEP_S)
    timer = threading.Timer(caught.KEEP_S, let_go_cut, args=(n,))
    timer.daemon = True
    timer.start()


def type_cut(cfg, text, tl):
    """Types a dictation that was cut off where he is now. The words to say: empty when it worked. On a locked screen it
    goes on waiting."""
    if locked():
        tl.note(outcome="refused, the screen is locked")
        feedback.failed()
        return "The screen is locked, so I left it alone."
    tl.live.caught.also.extend(take_cut())
    ok, why = commands.type_text(text)
    tl.mark("act_done")
    tl.note(act="dictation", outcome=f"typed {len(text)} cut off characters" if ok else f"typing failed: {why}")
    if ok:
        feedback.dictation(False)
        return ""
    keep_unpasted(cfg, text, "Dictated")
    feedback.failed()
    return f"That didn't work: {why}. The words are in the chat."


def timed_turn(tl, *args, **kwargs):
    """turn(), with its timeline saved however it ends."""
    try:
        return turn(*args, tl=tl, **kwargs)
    except Exception:
        tl.note(outcome="failed")
        raise
    finally:
        if tl.tries is not None:
            tl.tries.off()
        tl.drop_live()
        if not tl.info.get("background"):
            tl.mark("end")
            tl.save()


AUTOLEARN_CHECK_S = 60.0


def keep_wake(clip, label, word=None, info=None, heard_at=None):
    """A wake kept to learn from, so every call and every misfire teaches the next learning of
    the name that fired. info is what is known about it (score, voice, outcome), heard_at when the
    name was heard (epoch seconds). The file is stamped when it is saved, so a wake that ends
    after a learning read the folder still counts as new."""
    if label is None or clip is None:
        return None
    path = wake.keep_live(clip, label, word=word, info={**(info or {}), "heard_at": heard_at})
    if path is not None:
        log.info("wake kept as %s", "his call" if label == "pos" else "a misfire")
    return path


def keep_near_miss(audio, about, tap=None):
    """A sound that came near a name, kept for Marcus to judge (voice/modules/nearmiss/nearmiss.py), on a thread of its
    own so the mic loop never waits for the disk. Not while guests are over, or when the speakers
    carried the same sound. True when it is being kept."""
    if REPORT is None or not REPORT.alone():
        log.info("near miss %s %.3f let go, guests may be over", about["word"], about["score"])
        return False
    if tap is not None and tap.said_name(at=about["stamp"], bar=min(speakers.ECHO_FACTOR, about["share"] / 2)):
        log.info("near miss %s %.3f let go, the speakers said it", about["word"], about["score"])
        return False
    threading.Thread(target=nearmiss.save, args=(audio, about), name="near-miss", daemon=True).start()
    return True


class NoMisses:
    """What stands in for the collector while near misses are switched off."""

    def drop(self):
        pass

    feed = refused = flush = lambda self, *_, **__: None


EXPIRE_CHECK_S = 600.0


def other_asks():
    """Whether the answer just said came from the one he is not practising with, and asked him something."""
    who = personas.valid((practice.WAITING.item or {}).get("persona"))
    return bool(who and REPLIED.is_set() and asker(asked_question()) not in (None, who))


def carry_on(result, mic, settings, speaker, vad, detector, tap, dictation=None):
    """What follows a turn without his name: practice when its question waits, speech control when he
    asked for it, and the window after a question, until nothing is left to follow."""
    while True:
        if result or practice.waiting(busy=bool(PENDING.size())):
            GOING.close()
        later = result is False and (practice.WAITING.after_him() or other_asks())
        if not result and practice.waiting(busy=bool(PENDING.size())) and not PENDING.has_speech() and not later:
            REPLIED.clear()
            result = practice.run(PracticeDesk(mic, settings, speaker, vad, detector, tap))
            continue
        go, window = again(result, settings.get())
        said = take_over() if result is True else None
        if not go and later:
            continue
        if not go:
            return
        detector.reset()
        if result == LOOP:
            mic.drain()
            result = voice_loop(mic, settings, speaker, vad, detector, tap, dictation)
            continue
        if result == LIVE_SESSION:
            mic.drain()
            result = live_loop(mic, settings, speaker, vad, detector, tap, dictation)
            continue
        if not window and said is None:
            mic.drain()
        result = timed_turn(timeline.Timeline("talked over" if said is not None else "follow-up"), mic, settings, speaker, vad, detector,
                            tap, window=window, **({"said": said} if said is not None else {}))


class PracticeDesk:
    """The ears as voice/practice.py uses them: one question said, one answer heard, one answer sent."""

    def __init__(self, mic, settings, speaker, vad, detector=None, tap=None):
        self.mic, self.settings, self.speaker, self.vad = mic, settings, speaker, vad
        self.detector, self.tap = detector, tap
        self.tl = None
        self.seen = None
        self.opened = None
        self.readings = {}
        self.said = ""

    def cfg(self):
        """In a practice talk every word he says is his answer, so only the name cuts in."""
        return {**self.settings.get(), "ears.talk_over": "0"}

    def may(self):
        """Whether the ears are still his to use: on, and no voice setup waiting for the mic."""
        return listening() and not SETUP_ASKED.is_set()

    def persona(self, item):
        who = personas.valid((item or {}).get("persona"))
        if who:
            self.speaker.persona = address(who)
        return who

    def other(self, item):
        """Whether the one he is not practising with has an answer to say."""
        who = personas.valid((item or {}).get("persona")) or ADDRESSED["persona"]
        return any(PENDING.has_speech(each) for each in personas.PERSONAS if each != who)

    def show(self, item, was):
        presence.show_practice(item, was)

    def prepare(self, item):
        self.persona(item)
        whole.warm()
        ready = [line for line in (*item.get("ahead", []), item.get("filler")) if line]
        self.speaker.keep_ready([cues.calmly(line) for line in ready], self.cfg())
        self.opened = item.get("id")
        model = str((item.get("tone") or {}).get("model") or "")
        if model and item.get("line"):
            cfg = self.cfg()
            self.speaker.keep_recording(cues.calmly(f"{item['line']}。"), lambda: hubclient.practice_model(cfg, model), cfg)
        if item.get("ahead") and item.get("status") == "asking":
            threading.Thread(target=self.think_ahead, args=(item, ready), name="practice-ahead", daemon=True).start()

    def think_ahead(self, item, ready):
        """Makes the audio of what the tutor wrote to follow a right answer, unless the question is over by then."""
        more = hubclient.practice_ahead(self.cfg(), str(item.get("id") or ""))
        if more and self.opened == item.get("id") and any(line not in ready for line in more):
            self.speaker.keep_ready([cues.calmly(line) for line in dict.fromkeys([*more, *ready])], self.cfg())

    def say(self, lines, item):
        """True when his name cut it off."""
        self.persona(item)
        self.said = " ".join(str(line) for line in lines)
        lines = [cues.calmly(line) for line in lines]
        tl = self.tl or timeline.Timeline("practice")
        self.speaker.follow_on()
        tl.note(reply=" ".join(lines)[:300])

        def heard():
            tl.mark("first_audio")
            set_state("speaking")

        for line in lines:
            tl.info.setdefault("spoken", []).append(line[:1000])
        log.info("practice: %s", " ".join(lines)[:200])
        try:
            if self.detector is None:
                self.speaker.say_stream(lines, self.cfg(), interruptible=False, on_heard=heard)
                return False
            return speak_until_named(self.mic, self.speaker, lines, self.cfg(), self.detector, self.tap, tl, on_heard=heard)
        finally:
            PENDING.floor.over(speaking_as(tl))
            tl.mark("end")
            if tl.info.get("text"):
                tl.save()
            self.tl = None

    def listen(self, item):
        heard = None
        try:
            heard = self._listen(item)
        finally:
            if heard is None or heard.why:
                self.tl.drop_live(noise=heard is not None and heard.why == "not him")
        return heard

    def _listen(self, item):
        cfg = dict(self.cfg())
        cfg["ears.turn_max_s"] = practice.TALK_MAX_S
        tl = self.tl = timeline.Timeline("practice")
        tl.note(persona=item.get("persona"), practice=item.get("kind"))
        lead, reached, _ = TAIL.lead(barge_floor(cfg), echo.level_db)
        if reached is None:
            # Nothing kept from the question: listen from now, past the last of the ears' own sound.
            reached = time.monotonic()
        set_state("listening", holding=False)
        self.seen = surroundings.Snapshot()
        item_who = personas.valid(item.get("persona")) or speaking_as(tl)
        asked = {"japanese": True, "expect": item.get("accept") or (), "meaning": item.get("meaning") or ""} if practice.speaking(item) else {"english": item.get("kind") == practice.answers.MEAN}
        told = self.said or str(item.get("question") or "")
        self.readings = {}

        def words_in(clip, timed=None, **more):
            heard_as = []
            words = transcribe(clip, cfg, timed, said=told, readings=heard_as, **more, **asked)
            self.readings[words] = heard_as
            return words

        def settled(words):
            found = practice.settled(item, words)
            heard_as = practice.verdict(item, words)
            if not found and (heard_as == practice.answers.UNSURE or practice.answers.aside(heard_as, words, item) or practice.answers.slipped(words, item)):
                hubclient.practice_peek(cfg, str(item.get("id") or ""), words, self.readings.get(words) or ())
            return {"settled": found} if found else None

        with speakers.Hold(gap=0):
            heard = record(self.mic, cfg, reached + 0.001, self.vad, start_audio=lead,
                           probe=words_in, tl=tl, early=settled,
                           ends=lambda quiet, words: practice.ends(item, quiet, words), early_talk_s=practice.EARLY_TALK_S,
                           noise=lambda words: False, no_speech_s=practice.LISTEN_S, interrupt=lambda: PENDING.has_speech(item_who) or not self.may(),
                           judge=own_voice(cfg, self.tap, 0.0),
                           live=live_words(cfg, tl, section="practice", japanese=practice.speaking(item), said=told))
        audio, spoke = heard
        if not spoke:
            set_state("thinking", step="")
            return practice.Answer(why="off" if not self.may() else "other" if PENDING.has_speech() else "silence")
        ok, voice = talk_ok(audio, cfg)
        tl.mark("voice_ok")
        tl.note(unchecked=untold(cfg, voice) or None)
        if not ok:
            log.info("practice answer refused, voice %.3f against his talk", voice)
            return practice.Answer(why="not him")
        set_state("thinking", step="")
        try:
            text = heard.text if heard.text is not None else words_in(audio, tl, fallback=True)
        except Exception as error:
            log.warning("speech to text failed: %s", error)
            return practice.Answer(why="failed")
        tl.mark("text")
        tl.note(text=text, heard=self.readings.get(text) or [], stt_reused=heard.text is not None, recording=recordings.keep(audio, text, "practice", False))
        log.info("practice heard: %s", text)
        if text.strip() and str(cfg.get("japanese.accent") or "on").lower() != "off":
            hubclient.practice_voice(cfg, text, wake.wav_bytes(audio))
        return practice.Answer(text, tl=tl, readings=self.readings.get(text) or ())

    def send(self, item, heard):
        """Sends his line to the hub. False when the main brain took it, so practice waits for its reply,
        practice.CUT when he said a name over a reply that came at once."""
        cfg, tl = self.cfg(), heard.tl
        took_line(tl)
        context, shot = self.seen.get()
        brain = threading.Event()

        def on_brain():
            brain.set()
            begun = beat_for(self.speaker, cfg, tl)
            return begun()

        words = answer_or_background(
            lambda say: answer_words(cfg, heard.text, context, shot, self.seen.desktop, tl, say, on_brain, say.working,
                                     getattr(say, "expect", None), practised=str(item.get("id") or ""), readings=heard.readings,
                                     on_cover=getattr(say, "cover", None), on_fold=getattr(say, "fold", None)),
            tl, heard.text, until=brain, until_s=PRACTICE_WAIT_S, fill=lambda: self.fill(item, cfg), fill_s=practice.FILL_S)
        if words is None:
            self.tl = None
            return False
        if words and say_answer(self.mic, self.speaker, words, cfg, self.detector, self.tap, tl):
            self.tl = None
            return practice.CUT
        if words:
            self.tl = None
        return True

    def fill(self, item, cfg):
        """A word while the hub thinks about his line, so he hears at once that it was heard."""
        line = str(item.get("filler") or "")
        if line:
            log.info("practice: %s", line)
            self.speaker.say_stream([cues.calmly(line)], cfg, interruptible=False)

    def silence(self, item, spoke=False):
        """Tells the hub nothing came, or that he spoke and no words came out of it. What it answers waits
        as usual."""
        if self.tl is not None:
            self.tl.drop_live()
        try:
            practice.keep(hubclient.practice_silence(self.cfg(), str(item.get("id") or ""), spoke))
        except (httpx.HTTPError, ValueError) as error:
            log.warning("the hub did not hear that nothing was said: %s", error)


# Practice waits this long for the hub to settle an answer itself before it counts as a turn of the brain.
PRACTICE_WAIT_S = 9.0


def loop(mic, settings, speaker, vad, controller, ears, reload, live, cfg, dictation=None):
    OVER["dictation"] = dictation
    history, highs, training, untrained_at = [], [], False, 0.0
    mute, muted = ownsound.Mute(), False
    autolearn_at = time.monotonic() + AUTOLEARN_CHECK_S
    expire_at = time.monotonic()
    ambient = Ambient()
    misses = modules.on("nearmiss")
    near = nearmiss.Collector(keep=lambda audio, about: keep_near_miss(audio, about, ears["tap"])) if misses else NoMisses()
    while True:
        if misses and time.monotonic() >= expire_at:
            expire_at = time.monotonic() + EXPIRE_CHECK_S
            threading.Thread(target=nearmiss.expire, name="near-miss-expiry", daemon=True).start()
        controller.handover()
        SETUP_ASKED.clear()
        session = controller.session
        if session is not None and session.holds_mic:
            # The session reads the mic now; the loop only waits for it to hand it back.
            training = True
            GOING.close()
            near.drop()
            set_state("training")
            time.sleep(0.1)
            continue
        if training:
            training = False
            mic.drain()
            reload()
            history.clear()
        try:
            stamp, block = mic.read(timeout=2.0)
        except queue.Empty:
            continue
        read_at = time.monotonic()
        if mic.overflows:
            # Lost audio can hide a wake; say so instead of failing quietly.
            log.warning("mic input overflowed %d times", mic.overflows)
            mic.overflows = 0
        if not listening():
            GOING.close()
            near.drop()
            set_state("off")
            live.score(0.0)
            continue
        detector = ears["detector"]
        if detector is None:
            # Untrained: look for a model and point at the setup every 20 s, not every block.
            if time.monotonic() - untrained_at >= 20:
                untrained_at = time.monotonic()
                if wake.trained_words():
                    reload()
                    continue
                notify_untrained()
            set_state("untrained")
            continue
        if detector.stale():
            reload()
            continue
        if vad is not None and not GOING.active and LIVE_STATE.get("want") is True and not live_locked():
            live_loop(mic, settings, speaker, vad, detector, ears["tap"], dictation, open_mic=False)
            mic.drain()
            detector.reset()
            history.clear()
            highs.clear()
            set_state("asleep", loop=False)
            continue
        if (vad is not None and not GOING.active and modules.on("live") and open_mic_on(settings.get())
                and not OPEN_MIC["paused"] and time.monotonic() >= OPEN_MIC["retry_at"]
                and not open_mic_guarded(dictation)):
            outcome = live_loop(mic, settings, speaker, vad, detector, ears["tap"], dictation, open_mic=True)
            if outcome == "user_stopped":
                OPEN_MIC["paused"] = True
            elif outcome != "guarded":
                OPEN_MIC["retry_at"] = time.monotonic() + OPEN_MIC_BACKOFF_S
            mic.drain()
            detector.reset()
            history.clear()
            highs.clear()
            set_state("asleep", loop=False)
            if outcome in ("user_stopped", "guarded"):
                continue
        set_state("asleep")
        if time.monotonic() >= autolearn_at:
            autolearn_at = time.monotonic() + AUTOLEARN_CHECK_S
            try:
                controller.autolearn()
            except Exception:
                log.exception("the check for a learning from everyday wakes failed")
        tap = ears["tap"]
        if GOING.active and not GOING.talking and not PENDING.size() and mic.backlog() <= goeson.BACKLOG:
            GOING.close()
        own = GOING.active and ownsound.gated(settings.get(), stamp)
        GOING.feed(stamp, block, own)
        went = went_on(settings.get(), dictation) if GOING.talking else None
        if went is not None:
            near.drop()
            try:
                set_state("listening", holding=False)
                result = timed_turn(timeline.Timeline("went on"), mic, settings, speaker, vad, detector, tap, went=went)
                carry_on(result, mic, settings, speaker, vad, detector, tap, dictation)
            except Exception:
                log.exception("what he went on to say failed")
            if not GOING.active:
                drained(mic)
            detector.reset()
            history.clear()
            highs.clear()
            continue
        said = after_reply(mic, stamp, block, settings.get())
        if said is not None:
            near.drop()
            try:
                set_state("listening", holding=False)
                result = timed_turn(timeline.Timeline("after a reply"), mic, settings, speaker, vad, detector, tap, said=said)
                carry_on(result, mic, settings, speaker, vad, detector, tap, dictation)
            except Exception:
                log.exception("what he answered a reply failed")
            if not GOING.active:
                drained(mic)
            detector.reset()
            history.clear()
            highs.clear()
            continue
        answering = OVER["after"] is not None and OVER["after"].his()
        if not answering and not GOING.holds(mic.backlog()) and (
                PENDING.has_speech() or READING["job"] is not None or practice.waiting(busy=bool(PENDING.size()))):
            GOING.close()
            near.flush()
            try:
                cut = False
                if PENDING.has_speech():
                    cut = say_ready(mic, speaker, settings.get(), detector, tap)
                elif READING["job"] is not None:
                    cut = say_read(mic, speaker, settings.get(), detector, tap)
                carry_on(cut, mic, settings, speaker, vad, detector, tap, dictation)
            except Exception:
                log.exception("speaking a finished answer failed")
            drained(mic)
            detector.reset()
            history.clear()
            highs.clear()
            continue
        if opening():
            near.flush()
            try:
                log.info("the hub is back, listening without the name")
                address(personas.DIABLO)
                OPEN_QUESTION.update(question="", said="", persona=None, at=0.0)
                TAIL.drop()
                mic.drain()
                result = timed_turn(timeline.Timeline("back"), mic, settings, speaker, vad, detector, tap,
                                    window=open_window_s(settings.get()))
                carry_on(result, mic, settings, speaker, vad, detector, tap, dictation)
            except Exception:
                log.exception("listening after a restart of the hub failed")
            if not GOING.active:
                drained(mic)
            detector.reset()
            history.clear()
            highs.clear()
            continue
        if mute.skip(settings.get(), stamp, detector):
            if not muted:
                muted = True
                near.flush()
                live.score(0.0)
            history.clear()
            highs.clear()
            continue
        muted = False
        history = (history + [block])[-25:]
        woke = detector.feed(wake.to_int16(block))
        highs = (highs + [detector.last >= detector.threshold])[-25:]
        if highs[-1] and not woke:
            chime.ready()
        live.score(detector.last, detector.threshold)
        if controller.playing() or (dictation is not None and dictation.busy()):
            near.drop()
        else:
            near.feed(block, detector.scores, detector.thresholds, stamp)
        if woke and controller.playing():
            # A false wake being played back from the Voice page says the name on purpose.
            log.info("wake %.3f ignored, a wake clip is playing", detector.last)
            detector.reset()
            continue
        if not woke:
            ambient.feed(history, detector.last)
            continue
        score = detector.last
        word = detector.word
        backlog = mic.backlog()
        heard_clip = np.concatenate(history)
        heard_at = time.time() - (time.monotonic() - stamp)
        clip = ears_api.keep_clip(heard_clip)
        checks = {"read": read_at, "clip": time.monotonic()}
        # The fire comes a few blocks after the word ends (the patience). What he said in
        # those blocks is the start of the request: from the first block of the run over
        # the line, which still holds the end of the name, onwards.
        run = 0
        while run < len(highs) and highs[-1 - run]:
            run += 1
        lead = np.concatenate(history[len(history) - run + 1:]) if run > 1 else None
        # Claim the mic before the checks, so a setup cannot start in the gap before the turn.
        set_state("waking")
        if dictation is not None and dictation.busy():
            # First, before anything else: his name in a dictated sentence is not a call.
            log.info("wake %.3f ignored, dictation is on", score)
            live.wake(score, None, "dictation", clip, word)
            detector.reset()
            continue
        checks["dictation"] = time.monotonic()
        if tap.said_name(at=stamp):
            # The name came out of the speakers: a video, a voice note, his own voice.
            log.info("wake %.3f refused, the speakers said it", score)
            live.wake(score, None, "echo", clip, word)
            keep_wake(heard_clip, "neg", word, {"score": round(score, 3), "outcome": "echo"}, heard_at)
            near.drop()
            detector.reset()
            continue
        checks["echo"] = time.monotonic()
        ok, voice = name_ok(np.concatenate(history[-20:]), settings.get(), word=word)
        checks["voiceprint"] = time.monotonic()
        if not ok:
            log.info("wake %.3f refused, voice %.3f", score, voice)
            live.wake(score, voice, "voice", clip, word)
            near.refused(word, score, voice, stamp)
            detector.reset()
            continue
        near.flush(woke=True)
        if controller.session is not None and controller.session.holds_mic:
            detector.reset()
            continue
        log.info("wake %s %.3f, voice %s", word, score, f"{voice:.3f}" if voice is not None else "unchecked")
        mouth.warm()
        livewords.warm()
        speaker.cut_clips()
        # The fire lands `run` blocks after the name ended; the clock starts at the name.
        tl = timeline.Timeline("wake", start=stamp - max(run - 1, 0) * len(block) / wake.RATE)
        tl.mark("name", at=tl.t0)
        tl.mark("fired", at=stamp)
        for point, at in checks.items():
            tl.mark(point, at=at)
        tl.note(wake=round(score, 3), voice=round(voice, 3) if voice is not None else None,
                backlog=backlog or None, persona=address(word))
        live.wake(score, voice, "answered", clip, word)
        try:
            # A reply cut off with the name goes straight into the next turn.
            woke_at = stamp
            try:
                result = timed_turn(tl, mic, settings, speaker, vad, detector, tap, woke_at, lead)
            finally:
                keep_wake(heard_clip, wake_label(tl.info), word,
                          {"score": round(score, 3), "voice": round(voice, 3) if voice is not None else None,
                           "outcome": tl.info.get("outcome") or "answered"}, heard_at)
            carry_on(result, mic, settings, speaker, vad, detector, tap, dictation)
        except Exception:
            log.exception("turn failed")
        if not GOING.active:
            drained(mic)
        detector.reset()
        history.clear()
        highs.clear()
        set_state("asleep")


def _api(path, body=None):
    """The control panel. Raises OSError with the server's own words on an error status."""
    import urllib.error
    import urllib.request

    from .ears_api import PORT

    request = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={"X-Diablo-Ears": "1", "Content-Type": "application/json"},
        method="GET" if body is None else "POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            message = json.loads(error.read()).get("error") or str(error)
        except ValueError:
            message = str(error)
        raise OSError(message) from None


def status():
    try:
        info = _api("/v1/ears")
    except OSError:
        print("the ears service is not running: systemctl --user start diablo-ears")
        return 1
    print("service   running")
    print(f"state     {info['state']}{'' if info['listening'] else ' (listening off)'}")
    model = info.get("model")
    if not model:
        print("model     not trained yet: Diablo desktop, Settings, Voice")
        return 0
    print(f"model     trained {model.get('trained_at')} on {model.get('recordings')} recordings")
    print(f"threshold {model.get('threshold'):.3f}")
    print(f"recall    {model.get('held_out_recall_clean', 0):.0%} clean, "
          f"{model.get('held_out_recall_noisy', 0):.0%} with room noise ({model.get('held_out')} held out)")
    print(f"false     {model.get('validation_fires')} wakes in {model.get('validation_hours')} h of other audio")
    if model.get("speaker_min") is not None:
        print(f"voice     needs {model['speaker_min']:.2f}, his own recordings score {model.get('speaker_self_mean', 0):.2f} on average")
    return 0


def train_cli(fresh=False, retrain=False, word="diablo"):
    """The setup from a terminal: the same session the desktop app shows, printed."""
    try:
        _api("/v1/ears/train", {"fresh": fresh, "retrain": retrain, "word": word})
    except OSError as error:
        print(f"could not start: {error}")
        return 1
    shown = {"said": "", "passage": "", "takes": 0, "stage": ""}
    try:
        while True:
            session = _api("/v1/ears").get("session") or {}
            if session.get("said") and session["said"] != shown["said"]:
                shown["said"] = session["said"]
                print(f"Diablo: {session['said']}", flush=True)
            if session.get("passage") and session["passage"] != shown["passage"]:
                shown["passage"] = session["passage"]
                print(f"\n  {session['passage']}\n", flush=True)
            for take in session.get("takes", [])[shown["takes"]:]:
                print(f"  {'ok' if take['ok'] else 'again'} {take['seconds']:.2f} s {take['why']}", flush=True)
            shown["takes"] = len(session.get("takes", []))
            if not session.get("active"):
                if session.get("error"):
                    print(session["error"])
                    return 1
                return 0
            time.sleep(0.3)
    except KeyboardInterrupt:
        try:
            _api("/v1/ears/train/stop", {})
        except OSError:
            pass
        print("\nstopped. Every take so far is kept.")
        return 130
    except OSError as error:
        print(f"lost the ears: {error}")
        return 1


USAGE = """diablo-ears: say Diablo or Milim, hear a chime, talk, he or she answers.

The setup and the meter live in the desktop app: Settings, then Voice.

  diablo-ears status      model, threshold, measured false wakes, service state
  diablo-ears train       the setup from a terminal (--fresh drops saved takes of the name,
                          --word milim teaches Milim's name instead of Diablo's)
  diablo-ears retrain     learn again from the takes already saved (--word milim for hers)
  diablo-ears share       hand the hub the wake models, so the phone hears the same names
  diablo-ears chimes      play every sound he makes, one after another
  diablo-ears mouth       tune his mouth to his voice by eye (show, set MS)
  diablo-ears timings     where each recent turn's time went (--last N, --html FILE, --medians, --hub)
  diablo-ears said        what he heard, said aloud and wrote in each recent turn (--last N, --json)
  diablo-ears faces       how long and how often each eye look, mouth shape and mood was on
                          screen, for Diablo and for Milim (--json)
  diablo-ears tour        play the "show me what you can do" tour once, here
  diablo-ears recordings  the last turns' recordings and what was heard (a number shows more)
  diablo-ears recheck     run a recording (an id, or the last) through gvoice again
  diablo-ears restart     restart the service into new code, once nobody is talking to him
                          (--now skips the wait: only by hand, for a service that is stuck)
  diablo-ears run         the service itself (diablo-ears.service runs this)
"""

RESTART_QUIET_S = 5.0


def restart_cli(now=False):
    """Restarts diablo-ears only once they have been idle RESTART_QUIET_S in a row: not woken,
    listening, thinking or speaking, no answer on its way, no setup running. The quiet stretch
    makes a wake just after the check rare. When the control panel does not answer, the state
    file the ears write on every change says instead. Every restart of the ears goes through
    here, never a bare systemctl restart, which cut Marcus off mid call. now skips the wait,
    for a person at the desk with a wedged service; agents never pass it."""
    import subprocess

    unit = "diablo-ears.service"

    def read():
        if subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit]).returncode != 0:
            return None
        try:
            live = _api("/v1/ears/live")
            return live if "busy" in live else _api("/v1/ears")
        except (OSError, ValueError) as error:
            try:
                why = ears_api.busy_of_state(json.loads(STATE_FILE.read_text()))
            except (OSError, ValueError, AttributeError, TypeError):
                raise OSError(f"neither the control panel nor {STATE_FILE.name} answers: {error}") from error
            if not why and subprocess.run(["pgrep", "-f", "voice.ears learn"], capture_output=True).returncode == 0:
                why = "learning"
            return {"busy": f"{why} (from {STATE_FILE.name}, the panel: {error})" if why else ""}

    if not now:
        ears_api.wait_idle(read, RESTART_QUIET_S, say=lambda line: print(line, flush=True))
    done = subprocess.run(["systemctl", "--user", "restart", unit])
    if done.returncode == 0:
        print("ears restarted")
    return done.returncode


def recheck_cli(clip):
    """Runs a kept recording through gvoice again and prints what it says beside what the
    turn heard."""
    found = recordings.path(clip)
    if found is None:
        print("no such recording; diablo-ears recordings lists them")
        return 1
    meta = {}
    try:
        meta = json.loads(found.with_suffix(".json").read_text())
    except (OSError, ValueError):
        pass
    print(f"recording  {found}")
    print(f"the turn heard  {meta.get('text', '')!r}" + ("  (Jev ended it early)" if meta.get("early") else ""))
    try:
        print(f"gvoice now      {stt.transcribe_file(str(found), load_config(), fallback=False)!r}")
    except Exception as error:
        print(f"gvoice failed: {error}")
        return 1
    return 0


def timings_cli(args):
    """The last turns as a waterfall: in the terminal, or as a page with --html FILE."""
    last, page, medians, hub = None, None, False, False
    rest = list(args)
    while rest:
        flag = rest.pop(0)
        if flag == "--last" and rest and rest[0].isdigit():
            last = int(rest.pop(0))
        elif flag == "--html" and rest:
            page = rest.pop(0)
        elif flag == "--medians":
            medians = True
        elif flag == "--hub":
            hub = True
        else:
            print("usage: diablo-ears timings [--last N] [--html FILE] [--medians] [--hub]")
            return 1
    if hub:
        return hub_timings(last or 20)
    rows = timeline.load(last=last or (200 if medians else 10))
    if medians:
        print(timeline.latency_report(rows))
        return 0
    if page:
        Path(page).write_text(timeline.html_report(rows))
        print(f"{len(rows)} turns written to {page}")
        return 0
    print(timeline.text_report(rows))
    return 0


def hub_timings(last):
    """The hub's stages of the last spoken turns, from the end of his speech: medians and p90."""
    from hub import voicetimes

    cfg = load_config()
    try:
        response = httpx.get(f"{cfg['hub_url'].rstrip('/')}/v1/voice/timing", params={"last": last},
                             headers={"X-Diablo-Token": cfg.get("hub_token", "")}, timeout=10, verify=tls.context())
        response.raise_for_status()
        found = response.json()
    except (httpx.HTTPError, KeyError, ValueError) as error:
        print(f"could not read the hub's timings: {error}")
        return 1
    print(voicetimes.text(found), end="")
    return 0


def said_rows(rows):
    """Per turn: what he heard, what Diablo said aloud (the beat first), what he wrote in the chat,
    and the sentences only one of the two has."""
    out = []
    for row in rows:
        info = row.get("info") or row
        heard = info.get("text") or ""
        spoken = ([info["beat"]] if info.get("beat") else []) + list(info.get("spoken") or [])
        written = info.get("written") or ""
        if not (heard or spoken or written):
            continue
        said_keys = {sentences.key(s) for line in spoken for s in sentences.split(line)}
        wrote = sentences.split(written) if written else []
        wrote_keys = {sentences.key(s) for s in wrote}
        only_said = [s for line in spoken for s in sentences.split(line) if sentences.key(s) not in wrote_keys]
        only_wrote = [s for s in wrote if sentences.key(s) not in said_keys] if written else []
        out.append({"at": row.get("at") or info.get("at"), "heard": heard, "spoken": spoken, "written": written,
                    "only_said": only_said, "only_wrote": only_wrote, "cut": bool(info.get("cut_off"))})
    return out


def said_cli(args):
    """Each recent turn: what he heard, what Diablo said aloud, what he wrote, and where they differ."""
    last, as_json = 10, False
    rest = list(args)
    while rest:
        flag = rest.pop(0)
        if flag == "--last" and rest and rest[0].isdigit():
            last = int(rest.pop(0))
        elif flag == "--json":
            as_json = True
        else:
            print("usage: diablo-ears said [--last N] [--json]")
            return 1
    rows = said_rows(timeline.load(last=last))
    if as_json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    for row in rows:
        stamp = time.strftime("%H:%M:%S", time.localtime(row["at"])) if row["at"] else "?"
        print(f"{stamp}  heard:  {row['heard'] or '(nothing)'}")
        print(f"          said:   {' | '.join(row['spoken']) or '(nothing)'}" + ("  [cut off]" if row["cut"] else ""))
        print(f"          wrote:  {' '.join(row['written'].split()) or '(nothing)'}")
        for line in row["only_said"]:
            print(f"          only said:  {line}")
        for line in row["only_wrote"]:
            print(f"          only wrote: {line}")
        print()
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # The dictation watcher asks four times a second; one log line each is noise.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    command = argv[0] if argv else "run"
    if command == "run":
        run()
        return 0
    word = argv[argv.index("--word") + 1] if "--word" in argv[:-1] else "diablo"
    if word not in wake.WORDS:
        print(f"no name {word!r}: one of {', '.join(wake.WORDS)}")
        return 1
    if command == "learn":
        from .ears_train import learn_main

        return learn_main(word)
    if command in ("train", "retrain"):
        return train_cli(fresh="--fresh" in argv, retrain=command == "retrain", word=word)
    if command == "status":
        return status()
    if command == "restart":
        return restart_cli(now="--now" in argv)
    if command == "share":
        try:
            names = wake.share(load_config())
        except Exception as error:
            print(f"the hub did not take them: {error}")
            return 1
        print(f"the phone can listen for {', '.join(names) or 'no trained name yet'}")
        return 0
    if command == "timings":
        return timings_cli(argv[1:])
    if command == "said":
        return said_cli(argv[1:])
    if command == "faces":
        from . import faceuse

        return faceuse.cli(argv[1:])
    if command == "tour":
        from .tts import Speaker

        cfg = Settings(load_config()).get()
        tour.run(cfg, Speaker(cfg, _Quiet()), on_line=lambda line: print(time.strftime("%H:%M:%S"), line, flush=True))
        return 0
    if command == "recordings":
        for row in recordings.listed(int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 10):
            stamp = time.strftime("%H:%M:%S", time.localtime(row.get("at", 0)))
            print(f"{row['id']}  {stamp}  {row.get('seconds', 0):5.1f} s  {row.get('kind', ''):9} {row.get('text', '')!r}")
        return 0
    if command == "recheck":
        return recheck_cli(argv[1] if len(argv) > 1 else "last")
    if command == "mouth":
        from . import lipsync

        return lipsync.main(argv[1:])
    if command == "chimes":
        for name in ("listen", "done", "never", "ok", "back", "mode_on", "mode_off", "dictate_on", "piece", "dictate_off", "thinking"):
            print(name)
            chime.play(name, wait=True)
            time.sleep(0.6)
        return 0
    print(USAGE)
    return 0 if command in ("-h", "--help", "help") else 1


if __name__ == "__main__":
    os.environ.setdefault("ORT_LOGGING_LEVEL", "3")
    sys.exit(main())
