"""The ears' control panel on 127.0.0.1:8758, for the Voice page of the desktop app.

    GET  /v1/ears                    everything the page draws, polled about 3 times a second
    GET  /v1/ears/live               only the meters and the state, polled about 30 times a second;
                                     "busy" says why a restart now would cut him off, "" when idle
    POST /v1/ears/train              {"fresh", "retrain", "word"} starts a setup session for a name,
                                     "diablo" (the default) or "milim"; pressed while he is in a
                                     turn, it starts as soon as the turn is over
    POST /v1/ears/train/done         ends the name step and keeps every name it heard
    POST /v1/ears/train/stop         stops it, or the start still waiting; takes saved are kept
    POST /v1/ears/listen             {"on": bool} turns listening for the name on or off
    GET  /v1/ears/clips?word=        a name's recordings, newest first: "activation", every real
                                     call from everyday use with its score, and "training", the
                                     takes from the guided setup (voice/wakeclips.py)
    POST /v1/ears/clips/delete       {"word", "group", "id"} deletes one of those recordings
    POST /v1/ears/play               {"kind": "wake", "id"} or {"kind": "talk", "clip", "end_s"}
                                     plays back what woke him, through the speakers;
                                     {"kind": "activation" or "training", "word", "id"} one of a
                                     name's recordings
    POST /v1/ears/review             {"action", "id"} one step through the near misses, sounds that came
                                     close to a name and woke nobody (voice/modules/nearmiss/nearmiss.py): next, yes,
                                     no, skip, again, stop or status; yes, no and skip name the clip
    POST /v1/ears/stops/forget       drops every take of how he says "stop" and "no" (voice/modules/talkover/takes.py)
    POST /v1/ears/duck               {"on", "level"} the setting for turning other sound down
                                     while he talks; {"keep_up": bool} keeps it up for this
                                     conversation (voice/duck.py)
    POST /v1/ears/say                {"text", "ask", "interview", "persona", "key"} an offer the hub makes on its
                                     own, said once he is quiet, in the persona's voice ("diablo" or
                                     "milim"), with the question window after it unless ask is false (a
                                     new mail); interview true keeps Jev's desktop commands out of his
                                     answers; a key already taken answers ok and says nothing; 409
                                     with why when he is busy
    POST /v1/ears/open               {"key"} listens for his next words without the name, with the
                                     listening chime, for as long as after a question; a key already
                                     taken answers ok and opens nothing; 409 with why when he is
                                     busy, or it is no time for an open mic
    POST /v1/ears/read               {"text", "persona", "message"} reads a chat message aloud, from
                                     the audio he kept of it where there is any (voice/spoken.py);
                                     the card it puts up carries the message's id and the orb
                                     leaves it out; 409 with why when he cannot
    POST /v1/ears/read/stop          ends it
    POST /v1/ears/clip               {"paths": [...]} plays audio files on this box in order, through
                                     his own speaker queue, so a reply waits until the last clip is
                                     over (voice/clips.py); answers at once with their seconds

POSTs need the header X-Diablo-Ears: 1. A web page cannot send a custom header to another
origin without a preflight, which this server never answers. Requests whose Host is not
loopback are refused, which closes DNS rebinding. It binds to loopback only.
"""

import json
import logging
import re
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import clips, duck, modules, platform, wake, wakeclips

log = logging.getLogger("diablo.ears.api")

PORT = 8758
WAKES_KEPT = 12
# A short clip of the room around every wake, so he can hear what woke Diablo.
WAKE_CLIPS = Path.home() / ".local/state/diablo/wakes"
WAKE_LOG = WAKE_CLIPS / "log.json"
# A few more than the list shows, so a clip outlives its dot by a little.
CLIPS_KEPT = WAKES_KEPT * 2
_ID_RE = re.compile(r"^[0-9]{10,16}$")
# The dictation check plays this much of his talk before and after the wake.
TALK_BEFORE_S, TALK_AFTER_S = 3.2, 0.8
# The word to train for the step that learns how he says "stop" and "no", which is no name of anybody's.
STOPS = "stops"
takes = modules.Later("modules.talkover.takes")


def keep_clip(audio, at=None):
    """Writes the audio around a wake, keeps the newest CLIPS_KEPT. Returns its id or None."""
    clip = str(int((at or time.time()) * 1000))
    try:
        wake.write_wav(WAKE_CLIPS / f"{clip}.wav", audio)
        old = sorted(WAKE_CLIPS.glob("*.wav"))[:-CLIPS_KEPT]
        for path in old:
            path.unlink(missing_ok=True)
    except (OSError, ValueError) as error:
        log.warning("wake clip not kept: %s", error)
        return None
    return clip
# From the moment the wake word fires to the end of his reply, the mic belongs to the turn.
BUSY = ("waking", "listening", "thinking", "speaking")
QUIET = ("asleep", "untrained", "off")
WAITING_LINE = "One moment while I finish speaking."


class Live:
    """What the service is doing right now, written by the service and the session."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = "starting"
        self.holding = False
        self._score = 0.0
        self._threshold = None
        self._peak = 0.0
        self.wakes = self._load()

    @staticmethod
    def _load():
        """The last wakes survive a restart, so a loose one at night can be heard in the morning."""
        try:
            wakes = json.loads(WAKE_LOG.read_text())
        except (OSError, ValueError):
            return []
        return [w for w in wakes if isinstance(w, dict)][-WAKES_KEPT:]

    def set_state(self, state):
        with self.lock:
            self.state = state
            self.holding = self.holding and state == "listening"

    def set_holding(self, on):
        with self.lock:
            self.holding = bool(on)

    def score(self, value, threshold=None):
        with self.lock:
            self._score = float(value)
            if threshold is not None:
                self._threshold = float(threshold)
            # Peak hold with a slow fall, so a 160 ms wake is visible on a 10 Hz poll.
            self._peak = max(self._peak * 0.9, self._score)

    def wake(self, score, voice, outcome, clip=None, word=None):
        with self.lock:
            self.wakes = (self.wakes + [{
                "at": time.time(), "score": round(float(score), 3),
                "voice": None if voice is None else round(float(voice), 3), "outcome": outcome,
                "clip": clip, "word": word or "diablo",
            }])[-WAKES_KEPT:]
            wakes = list(self.wakes)
        try:
            WAKE_CLIPS.mkdir(parents=True, exist_ok=True)
            tmp = WAKE_LOG.with_suffix(".tmp")
            tmp.write_text(json.dumps(wakes))
            tmp.replace(WAKE_LOG)
        except OSError:
            pass

    def snapshot(self):
        with self.lock:
            return {"state": self.state, "holding": self.holding, "score": self._score, "peak": self._peak,
                    "threshold": self._threshold, "wakes": list(self.wakes)}


class Controller:
    """Glue between the HTTP handlers and the service loop."""

    def __init__(self, live, start_session, listening, set_listening, mic_level, speaker_level, on_wait=None,
                 on_offer=None, busy=None, on_clip=None, on_read=None, on_read_stop=None,
                 live_state=None, on_live_mute=None, on_live_mode=None, on_open=None):
        self.live = live
        self.loop_busy = busy or (lambda: "")
        self.start_session = start_session
        self.listening = listening
        self.set_listening = set_listening
        self.mic_level = mic_level
        self.speaker_level = speaker_level
        self.session = None
        self.waiting = None
        self.on_wait = on_wait
        self.on_offer = on_offer
        self.on_clip = on_clip
        self.on_open = on_open
        self.on_read = on_read
        self.on_read_stop = on_read_stop
        self.live_state = live_state or (lambda: {"active": False, "muted": False})
        self.on_live_mute = on_live_mute
        self.on_live_mode = on_live_mode
        self.failed = ""
        self.lock = threading.Lock()
        self.player = None
        self.playing_until = 0.0

    def busy(self):
        """Why restarting the ears now would cut Marcus off or lose something, or "" when idle."""
        state = self.live.snapshot()["state"]
        if state not in QUIET:
            return state
        if self.session is not None and self.session.active:
            return "learning" if not self.session.holds_mic else "training"
        if self.waiting is not None:
            return "a setup waiting to start"
        if self.playing():
            return "playing a recording"
        return self.loop_busy()

    def levels(self):
        """The cheap part, for the meters: no files read."""
        live = self.live.snapshot()
        mode = self.live_state() or {}
        return {
            "busy": self.busy(),
            "state": live["state"],
            "holding": live["holding"],
            "live_mode": bool(mode.get("active")),
            "live_muted": bool(mode.get("muted")),
            "mic": self.mic_level(),
            "speakers": self.speaker_level(),
            "score": live["score"],
            "peak": live["peak"],
        }

    def status(self):
        from . import ears_train

        live = self.live.snapshot()
        words = {}
        for name in wake.WORDS:
            own = wake.meta(name) if wake.trained(name) else None
            words[name] = {"trained": own is not None, "model": own, "samples": ears_train.saved(name),
                           "live_wakes": wake.live_counts(_model_since(own or {}), name),
                           "newest_call": wake.newest_live(name)}
        diablo = words["diablo"]
        info = diablo["model"]
        return {
            "busy": self.busy(),
            "state": live["state"],
            "holding": live["holding"],
            "listening": self.listening(),
            "trained": diablo["trained"],
            "model": info,
            "samples": diablo["samples"],
            "live_wakes": diablo["live_wakes"],
            # The meters come from GET /v1/ears/live; reading the mic here would reset its peak.
            "live": {
                "speakers": self.speaker_level(),
                "score": live["score"],
                "peak": live["peak"],
                "threshold": live["threshold"] if live["threshold"] is not None else (info or {}).get("threshold"),
                "voice_min": (info or {}).get("speaker_min"),
            },
            "wakes": live["wakes"],
            # Every name he wakes on, Diablo and Milim, each with its own model and takes.
            "words": words,
            # How often he has been heard to say "stop" and "no", None while talking over him is not set up here.
            "stops": takes.summary() if modules.on("talkover") and takes.ready() else None,
            "session": self.session_snapshot(),
            "duck": duck.DUCK.status(),
        }

    def session_snapshot(self):
        with self.lock:
            if self.waiting is not None:
                return {"active": True, "stage": "waiting", "said": WAITING_LINE, "retrain": self.waiting["retrain"],
                        "word": self.waiting["word"]}
            if self.failed:
                return {"active": False, "stage": "failed", "error": self.failed}
            return self.session.snapshot() if self.session is not None else None

    def train(self, body):
        # One at a time, even when two requests land together.
        with self.lock:
            if self.session is not None and self.session.active:
                if not self.session.holds_mic:
                    return 409, {"error": "He is still learning from the last recording."}
                return 409, {"error": "A setup is already running."}
            word = str(body.get("word") or "diablo").strip().lower()
            if word not in (*wake.WORDS, STOPS) or word == STOPS and not modules.on("talkover"):
                return 400, {"error": f"No name {word!r} to learn."}
            if word == STOPS and not takes.ready():
                return 400, {"error": "He does not know your voice yet. Dictate a little first."}
            if word == STOPS:
                body = {}
            if body.get("retrain") and ears_samples_short(word):
                return 400, {"error": "Not enough saved takes to learn from yet. Record them first."}
            asked = {"fresh": bool(body.get("fresh")), "retrain": bool(body.get("retrain")), "word": word}
            self.failed = ""
            if self.waiting is not None or self.live.snapshot()["state"] in BUSY:
                # The mic is the turn's until it ends: he finishes his reply, then the setup starts.
                self.waiting = asked
                if self.on_wait is not None:
                    self.on_wait()
                return 200, {"ok": True, "waiting": True}
            self.session = self.start_session(**asked)
            return 200, {"ok": True}

    def handover(self):
        """Called by the service loop between turns: starts a setup that was asked for during one."""
        with self.lock:
            if self.waiting is None or (self.session is not None and self.session.active):
                return False
            asked, self.waiting = self.waiting, None
            try:
                self.session = self.start_session(**asked)
            except Exception as error:
                log.exception("the setup asked for during a turn did not start")
                self.session, self.failed = None, str(error) or type(error).__name__
                return False
            return True

    def done(self):
        session = self.session
        if session is None or not session.active:
            return 200, {"ok": True, "running": False}
        return 200, {"ok": True, "running": True, "names": session.finish()}

    def autolearn(self, now=None):
        """Starts a quiet learning once enough new wakes from everyday use are saved for a name.

        AUTO_LEARN_AFTER of them since that name's model was trained, at most once every
        AUTO_LEARN_EVERY_S per name, and only when no setup runs. The ears keep answering
        through it. Returns True when one started.
        """
        now = time.time() if now is None else now
        with self.lock:
            if self.waiting is not None or (self.session is not None and self.session.active):
                return False
            for word in wake.WORDS:
                if not wake.trained(word) or now - _last_autolearn(word) < AUTO_LEARN_EVERY_S:
                    continue
                # From the last try as well: one that kept the old model, or crashed, would otherwise
                # see the same wakes as new every time and learn again four times a day.
                since = max(_model_since(wake.meta(word)), _last_autolearn(word))
                if sum(wake.live_counts(since, word).values()) < AUTO_LEARN_AFTER:
                    continue
                _mark_autolearn(now, word)
                try:
                    self.session = self.start_session(fresh=False, retrain=True, quiet=True, word=word)
                except Exception:
                    log.exception("the learning from everyday wakes did not start")
                    return False
                log.info("learning %s from the wakes saved since %s", word, wake.meta(word).get("trained_at"))
                return True
            return False

    @staticmethod
    def forget_stops():
        if not modules.on("talkover"):
            return 404, {"error": "not found"}
        takes.forget()
        return 200, {"ok": True}

    def stop(self):
        with self.lock:
            if self.waiting is not None:
                self.waiting = None
                return 200, {"ok": True, "running": True}
        if self.session is None or not self.session.active:
            return 200, {"ok": True, "running": False}
        self.session.stop()
        return 200, {"ok": True, "running": True}

    def listen(self, body):
        self.set_listening(bool(body.get("on", True)))
        return 200, {"ok": True, "listening": self.listening()}

    def live_mute(self, body):
        if self.on_live_mute is None:
            return 503, {"error": "live mute not available"}
        muted = None if body.get("toggle") or "muted" not in body else bool(body.get("muted"))
        state = self.on_live_mute(muted)
        return 200, {"ok": True, "muted": bool(state)}

    def live_mode(self, body):
        if self.on_live_mode is None:
            return 503, {"error": "live mode toggle not available"}
        want = None if body.get("toggle") or "on" not in body else bool(body.get("on"))
        state = self.on_live_mode(want)
        return 200, {"ok": True, "on": bool(state)}

    def duck(self, body):
        if "keep_up" in body:
            duck.DUCK.suspend(bool(body.get("keep_up")))
        changes = {}
        if isinstance(body.get("on"), bool):
            changes["on"] = body["on"]
        if body.get("level") is not None:
            try:
                changes["level"] = max(0, min(100, int(body["level"])))
            except (TypeError, ValueError):
                return 400, {"error": "level is a whole number from 0 to 100"}
        if changes:
            duck.DUCK.configure(changes)
        return 200, {"ok": True, "duck": duck.DUCK.status()}

    def say(self, body):
        text = " ".join(str(body.get("text") or "").split())
        if not text:
            return 400, {"error": "say what"}
        if self.on_offer is None:
            return 503, {"error": "the ears take no offers"}
        with self.lock:
            setup = self.waiting is not None or (self.session is not None and self.session.active)
        if setup:
            return 409, {"ok": False, "why": "a voice setup is running"}
        persona = str(body.get("persona") or "").strip().lower() or None
        extra = {**({"ask": False} if body.get("ask") is False else {}),
                 **({"interview": True} if body.get("interview") else {}),
                 **({"persona": persona} if persona else {}),
                 **({"key": str(body["key"])[:120]} if body.get("key") else {})}
        ok, why = self.on_offer(text, **extra)
        return (200, {"ok": True}) if ok else (409, {"ok": False, "why": why})

    def open(self, body):
        if self.on_open is None:
            return 503, {"error": "the ears open no mic"}
        with self.lock:
            setup = self.waiting is not None or (self.session is not None and self.session.active and self.session.holds_mic)
        if setup or self.playing():
            return 409, {"ok": False, "why": "busy (a voice setup is running)" if setup else "busy (playing a recording)"}
        ok, why = self.on_open(str(body.get("key") or "")[:120] or None)
        return (200, {"ok": True}) if ok else (409, {"ok": False, "why": why})

    def read(self, body):
        text = str(body.get("text") or "").strip()
        if not text:
            return 400, {"error": "read what"}
        if self.on_read is None:
            return 503, {"error": "the ears read no messages"}
        with self.lock:
            setup = self.waiting is not None or (self.session is not None and self.session.active)
        if setup:
            return 409, {"ok": False, "why": "a voice setup is running"}
        ok, why = self.on_read(text, persona=str(body.get("persona") or "").strip().lower() or None,
                               message=str(body.get("message") or "").strip() or None)
        return (200, {"ok": True}) if ok else (409, {"ok": False, "why": why})

    def read_stop(self):
        return 200, {"ok": True, "stopped": bool(self.on_read_stop and self.on_read_stop())}

    def clip(self, body):
        paths = body.get("paths")
        if isinstance(paths, str):
            paths = [paths]
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p.strip() for p in paths):
            return 400, {"error": "paths is a list of audio files"}
        if len(paths) > CLIPS_MAX:
            return 400, {"error": f"at most {CLIPS_MAX} clips at once"}
        if self.on_clip is None:
            return 503, {"error": "the ears play no clips"}
        paths = [p.strip() for p in paths]
        try:
            with self.lock:
                session = self.session
                setup = self.waiting is not None or (session is not None and session.active
                                                     and (session.holds_mic or not session.quiet))
            if setup:
                return 409, {"ok": False, "why": "a voice setup is running"}
            ok, why, seconds = self.on_clip(paths)
        finally:
            clips.drop_inbox(paths)
        return (200, {"ok": True, "seconds": round(seconds, 2)}) if ok else (409, {"ok": False, "why": why})

    def review(self, body):
        if not modules.on("nearmiss"):
            return 409, {"ok": False, "why": "near misses are switched off on this desk"}
        from .modules.nearmiss import nearmiss

        def play(path):
            code, found = self.clip({"paths": [str(path)]})
            return code == 200, str(found.get("why") or found.get("error") or "")

        found = nearmiss.review(str(body.get("action") or "next"), clip=body.get("id"), play=play)
        return (200 if found.get("ok") else 409), found

    def playing(self):
        """True while a clip plays back, so its own "Diablo" never wakes him."""
        return time.monotonic() < self.playing_until

    def play(self, body):
        kind = str(body.get("kind") or "")
        if kind == "wake":
            clip = str(body.get("id") or "")
            path = WAKE_CLIPS / f"{clip}.wav"
            if not _ID_RE.match(clip) or not path.exists():
                return 404, {"error": "That clip is gone; only the latest wakes keep theirs."}
            audio = wake.read_wav(path)
        elif kind == "talk":
            audio, error = self._talk_piece(body)
            if error:
                return 404, {"error": error}
        elif kind in wakeclips.GROUPS:
            path = wakeclips.path(body.get("word") or "diablo", kind, body.get("id"))
            if path is None:
                return 404, {"error": "That recording is gone."}
            audio = wake.read_wav(path)
        else:
            return 400, {"error": "kind must be wake, talk, activation or training"}
        self._play(audio)
        return 200, {"ok": True, "seconds": round(len(audio) / wake.RATE, 2)}

    @staticmethod
    def clips(query):
        word = str((query.get("word") or ["diablo"])[0]).strip().lower()
        if word not in wake.WORDS:
            return 400, {"error": f"No name {word!r}."}
        return 200, {"word": word, **wakeclips.all_listed(word)}

    @staticmethod
    def delete_clip(body):
        word = str(body.get("word") or "diablo").strip().lower()
        group = str(body.get("group") or "")
        if word not in wake.WORDS or group not in wakeclips.GROUPS:
            return 400, {"error": "word must be a name he wakes on and group activation or training"}
        if not wakeclips.delete(word, group, body.get("id")):
            return 404, {"error": "That recording is gone."}
        log.info("deleted %s recording %s of %s", group, body.get("id"), word)
        return 200, {"ok": True}

    @staticmethod
    def _talk_piece(body):
        """The stretch of a held out dictation he woke on, only one the model itself names."""
        from . import dictation

        clip, end_s = str(body.get("clip") or ""), body.get("end_s")
        named = (wake.meta() or {}).get("talk_fire_clips") or []
        if not any(f.get("clip") == clip and f.get("end_s") == end_s for f in named):
            return None, "He did not wake on that dictation."
        try:
            audio = wake.read_wav(dictation.CLIPS / clip)
        except (OSError, ValueError):
            return None, "gvoice no longer has that dictation."
        end = int(float(end_s) * wake.RATE)
        start = max(0, end - int(TALK_BEFORE_S * wake.RATE))
        return audio[start: end + int(TALK_AFTER_S * wake.RATE)], None

    def _play(self, audio):
        with self.lock:
            if self.player is not None and self.player.poll() is None:
                self.player.kill()
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
                path = Path(handle.name)
            wake.write_wav(path, audio)
            self.playing_until = time.monotonic() + len(audio) / wake.RATE + 1.0
            try:
                self.player = platform.standing().audio.play_file(path)
            except (OSError, platform.Unsupported) as error:
                self.playing_until = 0.0
                path.unlink(missing_ok=True)
                raise RuntimeError(f"pw-play failed: {error}")
            threading.Thread(target=lambda p=self.player: (p.wait(), path.unlink(missing_ok=True)),
                             daemon=True).start()


CLIPS_MAX = 20
AUTO_LEARN_AFTER = 20
AUTO_LEARN_EVERY_S = 6 * 3600
AUTO_LEARN_FILE = Path.home() / ".local/state/diablo/autolearn.json"


def _trained_at(info):
    try:
        return time.mktime(time.strptime(str(info.get("trained_at")), "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _model_since(info):
    """When the model's samples were read, so wakes kept during its learning still count as new."""
    try:
        return float(info["samples_at"])
    except (KeyError, TypeError, ValueError):
        return _trained_at(info)


def _autolearn_key(word):
    return "at" if word in (None, "diablo") else f"at_{word}"


def _last_autolearn(word=None):
    try:
        return float(json.loads(AUTO_LEARN_FILE.read_text())[_autolearn_key(word)])
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0


def _mark_autolearn(at, word=None):
    try:
        AUTO_LEARN_FILE.parent.mkdir(parents=True, exist_ok=True)
        try:
            marks = json.loads(AUTO_LEARN_FILE.read_text())
        except (OSError, ValueError):
            marks = {}
        marks = marks if isinstance(marks, dict) else {}
        marks[_autolearn_key(word)] = at
        AUTO_LEARN_FILE.write_text(json.dumps(marks))
    except OSError as error:
        log.warning("could not note the learning: %s", error)


def ears_samples_short(word=None):
    """Fewer than 10 takes training would actually use, judged the way training judges them."""
    usable = 0
    for path in (wake.word_of(word).samples / "pos").glob("*.wav"):
        try:
            usable += len(wake.take_word(wake.read_wav(path))) > 0
        except (OSError, ValueError):
            continue
        if usable >= 10:
            return False
    return True


def handler_for(controller):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _local(self):
            # A DNS rebinding page reaches 127.0.0.1 under its own host name; refuse it.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return host in ("127.0.0.1", "localhost", "::1")

        def do_GET(self):
            if not self._local():
                return self._send(403, {"error": "local only"})
            path, _, query = self.path.partition("?")
            if path == "/v1/ears/live":
                return self._send(200, controller.levels())
            if path == "/v1/ears/clips":
                try:
                    return self._send(*controller.clips(parse_qs(query)))
                except Exception as error:
                    log.exception("listing the recordings failed")
                    return self._send(500, {"error": str(error)})
            if path != "/v1/ears":
                return self._send(404, {"error": "not found"})
            try:
                self._send(200, controller.status())
            except Exception as error:
                log.exception("status failed")
                self._send(500, {"error": str(error)})

        def do_POST(self):
            if not self._local():
                return self._send(403, {"error": "local only"})
            if self.headers.get("X-Diablo-Ears") != "1":
                return self._send(403, {"error": "missing X-Diablo-Ears header"})
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}") if length else {}
            except ValueError:
                return self._send(400, {"error": "bad json"})
            path = self.path.split("?")[0]
            try:
                if path == "/v1/ears/train":
                    return self._send(*controller.train(body))
                if path == "/v1/ears/train/done":
                    return self._send(*controller.done())
                if path == "/v1/ears/train/stop":
                    return self._send(*controller.stop())
                if path == "/v1/ears/listen":
                    return self._send(*controller.listen(body))
                if path == "/v1/ears/live/mute":
                    return self._send(*controller.live_mute(body))
                if path == "/v1/ears/live/mode":
                    return self._send(*controller.live_mode(body))
                if path == "/v1/ears/stops/forget":
                    return self._send(*controller.forget_stops())
                if path == "/v1/ears/play":
                    return self._send(*controller.play(body))
                if path == "/v1/ears/clips/delete":
                    return self._send(*controller.delete_clip(body))
                if path == "/v1/ears/duck":
                    return self._send(*controller.duck(body))
                if path == "/v1/ears/say":
                    return self._send(*controller.say(body))
                if path == "/v1/ears/open":
                    return self._send(*controller.open(body))
                if path == "/v1/ears/read":
                    return self._send(*controller.read(body))
                if path == "/v1/ears/read/stop":
                    return self._send(*controller.read_stop())
                if path == "/v1/ears/review":
                    return self._send(*controller.review(body))
                if path == "/v1/ears/clip":
                    return self._send(*controller.clip(body))
            except Exception as error:
                log.exception("request failed")
                return self._send(500, {"error": str(error)})
            return self._send(404, {"error": "not found"})

    return Handler


def serve(controller, port=PORT, host="127.0.0.1"):
    server = ThreadingHTTPServer((host, port), handler_for(controller))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="ears-api", daemon=True).start()
    log.info("control panel on http://%s:%d/v1/ears", host, port)
    return server


def busy_of(panel):
    """Why the ears are busy from what the panel answered. An older service has no "busy" field:
    then any state but a quiet one is busy, and so is a setup still running (GET /v1/ears)."""
    if "busy" in panel:
        return str(panel["busy"] or "")
    state = str(panel.get("state") or "")
    if state not in QUIET:
        return state or "unknown"
    return "a setup" if (panel.get("session") or {}).get("active") else ""


STATE_STALE_S = 300.0


def busy_of_state(saved, now=None):
    """Why the ears are busy from the state file they write on every change (ears.json), for
    when the control panel does not answer: the state (a setup holding the mic writes
    "training"), an answer thinking or waiting to be said, speech control or dictation. "" when
    idle. A busy file not rewritten in STATE_STALE_S belongs to a hung or crashed service and
    raises ValueError, so it counts as not answering. A learning is not in the file; the restart
    looks for its process."""
    state = str(saved.get("state") or "")
    why = ""
    if state not in QUIET:
        why = state or "unknown"
    elif saved.get("thinking") or saved.get("pending"):
        why = "an answer on its way"
    elif saved.get("loop"):
        why = "speech control"
    elif saved.get("dictation"):
        why = "dictation"
    if why and (now if now is not None else time.time()) - float(saved.get("at") or 0) > STATE_STALE_S:
        raise ValueError(f"{why} in a state file untouched for over {STATE_STALE_S:.0f} s")
    return why


def wait_idle(read, quiet_s, say=print, clock=None, sleep=None, every_s=0.5, unreachable_s=60.0):
    """Returns once the ears have been idle quiet_s in a row, so a restart cuts nobody off.

    read returns the panel's answer, or None when the service is not running at all (nothing to
    cut off, so it returns at once). It raises OSError while the service runs but its panel does
    not answer; that counts as busy for unreachable_s and then as idle, so a broken panel cannot
    hold a restart forever. There is no cap past that: a long call must never be cut short. say
    gets one line when it starts waiting and on each new reason."""
    clock, sleep = clock or time.monotonic, sleep or time.sleep
    quiet_from, lost_from, last = None, None, ""
    while True:
        now = clock()
        try:
            panel = read()
            lost_from = None
            if panel is None:
                return
            why = busy_of(panel)
        except OSError as error:
            lost_from = lost_from if lost_from is not None else now
            why = "" if now - lost_from >= unreachable_s else f"the control panel does not answer ({error})"
        if why:
            quiet_from = None
            if why != last:
                say(f"waiting, the ears are busy: {why}")
            last = why
        else:
            last = ""
            quiet_from = quiet_from if quiet_from is not None else now
            if now - quiet_from >= quiet_s:
                return
        sleep(every_s)
