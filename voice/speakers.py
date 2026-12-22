"""What the computer itself is playing, so the ears never answer the speakers.

The microphone hears the room, and the room includes the speakers. There is no echo
canceller on the desktop box, so this listens to the default sink's monitor instead, the exact
audio going out, and offers three things:

- said_name(): a second wake detector runs on the speaker audio. When "Diablo" just came
  out of the speakers (a video, a Telegram voice note, his own voice from another app), a
  wake on the mic at the same moment is that echo, not Marcus.
- level(): how loud the computer is playing, so the setup can refuse a take with music
  under it.
- Hush: pauses every MPRIS player that is playing (Spotify, Firefox, Anibeam) and resumes
  exactly those afterwards, so a request is not drowned out and the transcript is only him.
- Hold: the same moment handled the way his dictation key handles it, by gvoice's rules in
  ~/.config/gvoice/settings.json (pause, dim or mute, per app). Falls back to Hush when
  gvoice is not on this machine. A single reference counted SoundHold sits under every
  Hold, so his listening turn and Diablo's spoken reply share one hold: overlapping ones
  give the sound back once, and a short gap keeps it held between back to back replies.
"""

import collections
import logging
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from . import duck, echo, wake
from .config import gvoice_dir

log = logging.getLogger("diablo.speakers")

# The speaker detector counts a name at a lower bar than the mic: refusing an echo
# costs nothing, missing one costs a loose firing. Scores are kept as a share of each
# name's own threshold (Detector.level), so one bar fits Diablo and Milim alike.
ECHO_FACTOR = 0.5
REOPEN_S = 30.0
# Monitor output from PipeWire is exact digital silence when nothing is playing; skip wake-model
# inference after SILENCE_TAIL_S (longer than the 1.3 s wake window) so silent speakers cost 0% CPU.
SILENCE_RMS = 1e-4
SILENCE_TAIL_S = 1.6


def default_sink():
    try:
        return subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True,
                              timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


class Speakers:
    def __init__(self, detect=True):
        self.detect = detect and wake.trained()
        self.detector = wake.Detector() if self.detect else None
        self.scores = collections.deque(maxlen=125)  # (time, score), about 10 s: a near miss asks late
        self.levels = collections.deque(maxlen=250)  # (time, rms), about 20 s, a whole setup take
        self.proc = None
        self.sink = ""
        self.opened = 0.0
        self.lock = threading.Lock()
        self.running = True
        self._sound_at = 0.0
        self._sleeping = True
        self._open()
        threading.Thread(target=self._watch, daemon=True).start()

    def _open(self):
        self.sink = default_sink()
        self.opened = time.monotonic()
        if not self.sink:
            log.warning("no default sink, running without the speaker tap")
            return
        try:
            self.proc = self._spawn()
        except OSError as error:
            self.proc = None
            log.warning("speaker tap failed, running without it: %s", error)
            return
        echo.REFERENCE.restart()
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        log.info("speaker tap on %s.monitor", self.sink)

    def _spawn(self):
        return subprocess.Popen(
            # parec, not pw-record: pw-record --target does not resolve a ".monitor" name and
            # quietly records the default source instead, which is the microphone.
            ["parec", f"--device={self.sink}.monitor", "--format=float32le", f"--rate={wake.RATE}",
             "--channels=1", "--raw", "--latency-msec=40"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )

    def _watch(self):
        """Follows the default sink when it changes, such as headphones plugged in."""
        while self.running:
            time.sleep(REOPEN_S)
            if not self.running:
                return
            sink = default_sink()
            dead = self.proc is None or self.proc.poll() is not None
            # A new default sink, or parec gone with a PipeWire restart: open the tap again.
            if sink and (sink != self.sink or dead):
                if dead:
                    log.info("speaker tap closed, opening it again")
                self.close(stop=False)
                self._open()

    def _read(self, proc):
        size = wake.CHUNK * 4
        while self.running and proc.poll() is None:
            raw = proc.stdout.read(size)
            if len(raw) < size:
                break
            block = np.frombuffer(raw, dtype="<f4")
            if proc is self.proc:
                # The reference his own voice is taken out of the mic against (voice/echo.py).
                echo.REFERENCE.feed(block, time.monotonic())
            self.feed(block)

    def feed(self, block):
        now = time.monotonic()
        rms = float(np.sqrt(np.mean(block ** 2)))
        score = None
        if self.detector is not None:
            sound_at = getattr(self, "_sound_at", 0.0)
            sleeping = getattr(self, "_sleeping", True)
            if rms >= SILENCE_RMS:
                self._sound_at = now
                self._sleeping = False
                # Only this reader thread touches the detector, so inference runs outside the lock.
                self.detector.feed(wake.to_int16(block))
                score = self.detector.level
            elif not sleeping and now - sound_at <= SILENCE_TAIL_S:
                self.detector.feed(wake.to_int16(block))
                score = self.detector.level
            else:
                if not sleeping:
                    self.detector.reset()
                    self._sleeping = True
                score = 0.0
        with self.lock:
            self.levels.append((now, rms))
            if score is not None:
                self.scores.append((now, score))

    def said_name(self, at=None, seconds=1.5, bar=ECHO_FACTOR):
        """True when the speakers carried something that scored as the name around `at`,
        the mic block's own stamp, so a backed up mic queue still lines up with the tap. bar is the
        share of the name's threshold that counts."""
        if self.detector is None:
            return False
        at = time.monotonic() if at is None else at
        with self.lock:
            return any(score >= bar for when, score in self.scores if at - seconds <= when <= at + 0.5)

    def level(self, seconds=1.0, since=None, until=None):
        """Loudest 80 ms of output in a window: the last `seconds`, or since..until."""
        since = time.monotonic() - seconds if since is None else since
        until = float("inf") if until is None else until
        with self.lock:
            recent = [rms for when, rms in self.levels if since <= when <= until]
        return max(recent) if recent else 0.0

    def close(self, stop=True):
        if stop:
            self.running = False
        if self.proc is not None:
            self.proc.kill()
            self.proc = None


def _playerctl(*args):
    try:
        return subprocess.run(["playerctl", *args], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


class Hush:
    """Context manager: pauses the players that are playing, resumes only those."""

    def __init__(self):
        self.paused = []

    def __enter__(self):
        # One call for every player's status, so a slow player costs one timeout, not several.
        for line in _playerctl("-a", "-f", "{{playerName}} {{status}}", "status").splitlines():
            player, _, status = line.strip().rpartition(" ")
            if player and status == "Playing":
                _playerctl("-p", player, "pause")
                self.paused.append(player)
        if self.paused:
            log.info("paused %s", ", ".join(self.paused))
        return self

    def __exit__(self, *exc):
        for player in self.paused:
            _playerctl("-p", player, "play")
        self.paused = []


GVOICE_MEDIA = gvoice_dir() / "media.py"
# What a hold took, so ears that die mid-turn give the sound back on their next start.
HELD_FILE = Path.home() / ".local/state/diablo/media-held.json"
PAUSE_DROP_FILE = Path.home() / ".local/state/diablo/pause-dropped.json"
RECOVER_WITHIN = 600
_gvoice = None


def gvoice_media(path=GVOICE_MEDIA):
    """gvoice's media module, loaded once from its checkout, or None."""
    global _gvoice
    if _gvoice is None:
        try:
            import importlib.util

            spec = importlib.util.spec_from_file_location("gvoice_media", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.log = lambda *parts: log.info(" ".join(str(p) for p in parts))
            _gvoice = module
        except Exception as error:
            log.info("gvoice media not loaded, pausing players instead: %s", error)
            _gvoice = False
    return _gvoice or None


SPEECH_MODES = ("gvoice", "dim", "pause", "off")
DEFAULT_GAP_S = 1.5
DEFAULT_MODE = "gvoice"


def _setting(cfg, key, default=None):
    value = (cfg or {}).get(key)
    return default if value is None or value == "" else value


def speech_mode(cfg):
    """The setting speech_hold: gvoice (his gvoice rules, the default), dim, pause or off."""
    mode = str(_setting(cfg, "speech_hold", DEFAULT_MODE)).strip().lower()
    return mode if mode in SPEECH_MODES else DEFAULT_MODE


def speech_dim_to(cfg):
    """The setting speech_hold_dim_to, 0 to 100, or None to use gvoice's own dim level."""
    try:
        return max(0, min(100, int(round(float(_setting(cfg, "speech_hold_dim_to"))))))
    except (TypeError, ValueError, OverflowError):
        return None


def speech_gap(cfg):
    """The setting speech_hold_gap_s: how long a released hold waits for the next taker."""
    try:
        return max(0.0, min(30.0, float(_setting(cfg, "speech_hold_gap_s", DEFAULT_GAP_S))))
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_GAP_S


OWN = {"diablo", "pw-play"}


def own(source):
    """A sound Diablo plays himself: a chime or a reply. Holding it would dim his own voice."""
    if OWN.intersection(str(n).lower() for n in source.get("names") or []):
        return True
    streams = source.get("streams") or []
    return bool(streams) and all(duck.mine(s) for s in streams)


def rules_for(media, mode, dim_to=None):
    """gvoice's media rules bent to a speech_hold mode. gvoice returns them unchanged.

    dim and pause keep an app he excluded ("nothing") excluded, and otherwise replace the
    per app rules, so the mode he picked is the one that happens.
    """
    if mode not in ("dim", "pause"):
        return media
    level = media["dim_to"] if dim_to is None else dim_to
    action = "dim" if mode == "dim" else "pause"
    apps = [rule if rule.get("action") == "nothing" else dict(rule, action=action, dim_to=level)
            for rule in media.get("apps", [])]
    return {**media, "players": action, "others": "dim", "dim_to": level, "apps": apps}


class SoundHold:
    """One hold on other sound, shared by everything that talks over it.

    acquire() and release() are reference counted. The first acquire takes the sound
    (dim, pause, mute, by the rules it was given) and writes the crash file; the last
    release waits `gap` seconds before giving it back, and an acquire inside that gap
    cancels the wait, so a second reply inside one conversation never lets the sound pop
    back up between. The sound is given back once, to what it was before the first acquire,
    and only where nobody has touched it since. While held, the first acquire's rules win.

    Nothing it paused plays again before the conversation duck has given its sound back:
    the give back waits on duck.DUCK.before_resume() first. Once the conversation is over
    there is no gap, and the duck's end hands straight on to flush(), so the sound and what
    was paused come back in one step, the sound first. That includes the moment between a
    reply and a follow-up listen, since the ears are asleep for it.
    """

    def __init__(self, media=None, gap=DEFAULT_GAP_S, timer=threading.Timer):
        self._media = media
        self.gap = gap
        self._timer_factory = timer
        self._lock = threading.RLock()
        self.users = 0
        self.ops = []
        self.hush = None
        self.taken = False
        self.taken_at = 0.0
        self.resumes = ([], [])
        self._timer = None

    @property
    def media(self):
        return self._media if self._media is not None else gvoice_media()

    @property
    def paused(self):
        if self.hush is not None:
            return self.hush.paused
        names = [op.get("name") for op in self.ops if op.get("op") == "pause"]
        return list(dict.fromkeys(names))

    def acquire(self, mode=DEFAULT_MODE, dim_to=None):
        with self._lock:
            self.users += 1
            self._cancel()
            if not self.taken:
                self._take(mode, dim_to)

    def release(self, gap=None):
        with self._lock:
            self.users = max(0, self.users - 1)
            if self.users or not self.taken:
                return
            wait = self.gap if gap is None else gap
            if wait <= 0 or duck.DUCK.quiet():
                self._give_back()
                return
            self._cancel()
            timer = self._timer_factory(wait, lambda: self._expire(timer))
            timer.daemon = True
            self._timer = timer
            timer.start()

    def flush(self):
        """The conversation duck just gave the sound back: a hold that only waits out its gap
        gives back now, unless a new conversation began since."""
        with self._lock:
            if not self.users and self.taken and duck.DUCK.quiet():
                self._cancel()
                self._give_back()

    def release_all(self):
        """For shutdown: give the sound back now, whoever still holds it."""
        with self._lock:
            self.users = 0
            self._cancel()
            if self.taken:
                self._give_back()

    def _cancel(self):
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _expire(self, timer=None):
        with self._lock:
            if timer is not None and timer is not self._timer:
                return
            self._timer = None
            if not self.users and self.taken:
                self._give_back()

    def _take(self, mode, dim_to):
        self.taken = True
        self.taken_at = time.time()
        media = self.media
        if media is None:
            if duck.DUCK.claim() != duck.ALL and mode != "dim":
                self.hush = Hush().__enter__()
                self.resumes = ([p.split(".")[0] for p in self.hush.paused], [])
            return
        try:
            rules = rules_for(media.load_settings()["media"], mode, dim_to)
            calls = duck.DUCK.calls()
            sources = [src for src in media.discover(names=False) if not own(src)
                       and not calls.intersection(s.get("index") for s in src.get("streams") or [])]
            ops = media.plan(sources, rules)
            self.ops = leave_to_duck(ops, duck.DUCK.claim())
            self.resumes = paused_sound(self.ops, sources)
            if self.ops:
                _save_held(self.ops)
            media.apply(others(self.ops))
            duck.DUCK.dim(dims(self.ops))
        except Exception as error:
            log.warning("gvoice hold failed: %s", error)
            taken, self.ops = self.ops, []
            try:
                duck.DUCK.lift(dims(taken))
                media.undo(others(taken))
            except Exception:
                pass
            HELD_FILE.unlink(missing_ok=True)
            if mode != "dim":
                self.hush = Hush().__enter__()
                self.resumes = ([p.split(".")[0] for p in self.hush.paused], [])
            return
        if self.ops:
            log.info("held %s", ", ".join(f"{op['op']} {op.get('name')}" for op in self.ops))

    def drop_pause(self, player=None, persist=True):
        """Forgets held pause ops (e.g. when the user explicitly ordered pause mid-turn) so release will not unpause."""
        with self._lock:
            if self.ops:
                self.ops = [
                    op for op in self.ops
                    if op.get("op") != "pause" or (player and player.lower() not in str(op.get("player") or "").lower())
                ]
            if self.hush is not None:
                if player:
                    self.hush.paused = [p for p in self.hush.paused if player.lower() not in p.lower()]
                else:
                    self.hush.paused = []
        if persist:
            _write_pause_drop(player)

    def _apply_external_pause_drops(self):
        if self.taken_at <= 0:
            return
        drop = _read_pause_drop()
        if not drop or float(drop.get("at") or 0) < self.taken_at:
            return
        self.drop_pause(drop.get("player") or None, persist=False)

    def _ensure_resumed(self, players):
        """Verifies paused MPRIS players actually resumed, retrying briefly for browser tabs like Zen."""
        for player in players:
            if not player:
                continue
            for attempt in range(2):
                status = _playerctl("-p", player, "status").strip()
                if status != "Paused":
                    break
                time.sleep(0.12)
                _playerctl("-p", player, "play")
                log.info("retried resume on %s (%d)", player, attempt + 1)

    def _give_back(self):
        """The ops stay in self.ops until the dims are lifted, so for that whole time the duck
        reads them as the hold's (duck.DUCK.foreign): its sweep never takes a dimmed level for a
        stream's own, and its safety net never mistakes a live dim for one left behind."""
        self._apply_external_pause_drops()
        hush, ops, (names, streams) = self.hush, self.ops, self.resumes
        paused_players = list(hush.paused) if hush is not None else []
        paused_players += [op.get("player") for op in ops if op.get("op") == "pause" and op.get("player")]
        self.hush, self.taken, self.taken_at, self.resumes = None, False, 0.0, ([], [])
        try:
            if (hush is not None and hush.paused) or any(op.get("op") == "pause" for op in ops):
                try:
                    duck.DUCK.before_resume(names, streams)
                except Exception as error:
                    log.warning("giving the sound back before playing failed: %s", error)
            if hush is not None:
                hush.__exit__(None, None, None)
            if ops:
                try:
                    duck.DUCK.lift(dims(ops))
                except Exception as error:
                    log.warning("giving the dims back failed: %s", error)
        finally:
            self.ops = []
        if ops:
            try:
                self.media.undo(others(ops))
            except Exception as error:
                log.warning("gvoice release failed: %s", error)
            log.info("gave back %d", len(ops))
        if paused_players:
            self._ensure_resumed(paused_players)
        HELD_FILE.unlink(missing_ok=True)


def paused_sound(ops, sources):
    """The names and sink inputs of what the hold's ops pause, for the duck to give back before
    they play again."""
    pauses = [op for op in ops if op.get("op") == "pause"]
    ids = {op.get("id") for op in pauses} - {None}
    players = {op.get("player") for op in pauses} - {None}
    names, streams = [], []
    for src in sources:
        if src.get("id") in ids or src.get("player") in players:
            names += [n for n in src.get("names") or [] if n]
            streams += [s["index"] for s in src.get("streams") or [] if s.get("index") is not None]
    return names, streams


def dims(ops):
    """The hold's dims. The duck makes them on the soft volume (duck.Ducker.dim), never gvoice
    through pactl, so WirePlumber never saves a dimmed level for the app."""
    return [op for op in ops if op.get("op") == "dim"]


def others(ops):
    return [op for op in ops if op.get("op") != "dim"]


def leave_to_duck(ops, ducked):
    """The hold's ops without the dims the conversation duck (voice/duck.py) already owns, since
    two owners of one volume would each give back the other's level and leave it quiet. While he
    asked for the sound to stay up, the hold takes nothing at all: no dim, no pause, no mute."""
    if ducked == duck.ALL:
        return []
    if not ducked:
        return ops
    return [op for op in ops if op.get("op") != "dim" or op.get("stream") not in ducked]


def kept_playing():
    """The apps his gvoice rules mark "nothing": the duck leaves them playing as they are."""
    media = gvoice_media()
    if media is None:
        return []
    try:
        apps = media.load_settings()["media"].get("apps", [])
    except Exception:
        return []
    return [str(rule.get("match") or "").lower() for rule in apps if rule.get("action") == "nothing"]


_shared = SoundHold()
duck.DUCK.foreign = lambda: {op.get("stream") for op in list(_shared.ops) if op.get("op") == "dim"}
duck.DUCK.exempt = kept_playing
duck.DUCK.on_release = _shared.flush


def drop_pause(player=None):
    """Clears held pause ops on the shared hold when the user explicitly ordered pause."""
    _shared.drop_pause(player)


def shutdown():
    """Gives the shared hold back at once. Safe to call at exit or on a signal."""
    try:
        _shared.release_all()
    except Exception as error:
        log.warning("releasing the hold failed: %s", error)


class Hold:
    """Context manager: what plays while he talks to Diablo follows his dictation rules.

    gvoice decides per source, from the same settings file the Voice app edits: pause a
    player, dim it (Spotify to 35%), mute a game. Leaving gives back only what was taken,
    and only where he has not touched it since. Spoken replies enter the same shared hold
    with a speech_hold mode, see SoundHold.
    """

    def __init__(self, mode=DEFAULT_MODE, dim_to=None, gap=None, holder=None):
        self.holder = holder if holder is not None else _shared
        self.mode, self.dim_to, self.gap = mode, dim_to, gap
        self.entered = False

    @property
    def paused(self):
        return self.holder.paused

    @property
    def ops(self):
        return self.holder.ops

    def __enter__(self):
        self.holder.acquire(self.mode, self.dim_to)
        self.entered = True
        return self

    def __exit__(self, *exc):
        if self.entered:
            self.entered = False
            self.holder.release(self.gap)

    @staticmethod
    def recover(media=None):
        """Gives back what a hold left behind when the ears died inside a turn."""
        try:
            Hold._recover(media)
        except Exception as error:
            log.warning("gvoice recover failed: %s", error)

    @staticmethod
    def _recover(media=None):
        import json

        media = media if media is not None else gvoice_media()
        try:
            saved = json.loads(HELD_FILE.read_text())
            ops = saved["ops"] if isinstance(saved, dict) else saved
            age = time.time() - float(saved.get("at", 0)) if isinstance(saved, dict) else 1e9
        except (OSError, ValueError, KeyError, TypeError):
            return
        HELD_FILE.unlink(missing_ok=True)
        if age > RECOVER_WITHIN:
            ops = [op for op in ops if op.get("op") != "pause"]
        if ops:
            log.info("giving back %d left over from the last run", len(ops))
            try:
                duck.DUCK.lift(dims(ops))
            except Exception as error:
                log.warning("giving the dims back failed: %s", error)
        if media is not None and ops:
            try:
                # The dims go to gvoice too: a file from before the hold dimmed through the soft
                # volume lowered the mixer volume, and gvoice gives that back where it still is.
                media.undo(ops)
            except Exception as error:
                log.warning("gvoice recover failed: %s", error)


def _write_pause_drop(player=None):
    import json

    try:
        PAUSE_DROP_FILE.parent.mkdir(parents=True, exist_ok=True)
        PAUSE_DROP_FILE.write_text(json.dumps({"at": time.time(), "player": str(player or "")}))
    except OSError:
        pass


def _read_pause_drop():
    import json

    try:
        data = json.loads(PAUSE_DROP_FILE.read_text())
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _save_held(ops):
    import json

    try:
        HELD_FILE.parent.mkdir(parents=True, exist_ok=True)
        HELD_FILE.write_text(json.dumps({"at": time.time(), "ops": ops}))
    except OSError:
        pass
