"""Other sound goes quiet while Marcus talks with Diablo, and comes back after.

From the moment the ears listen until the exchange ends, every other
app's stream (a PipeWire sink input: a video in the browser, Spotify) is turned down
to `level` percent of its own volume. His master volume is never touched. Streams that start
while the conversation is on are turned down within a fraction of a second, so a video he
starts mid-exchange never plays over him. Diablo's own voice and chimes are never touched:
a stream is his when it carries his name, or when its process id is the ears' own. The pid
is what holds on a box whose ALSA default goes through the PulseAudio plugin, where the voice
once showed up as "ALSA plug-in [python3.12]" and was turned down as he spoke (2026-11-16).
Children do not count: the ears start real apps, and those are turned down like any other.

Discord in a call is never turned down, by the duck or by a hold: he is talking to the people on it
(#727). Discord without a call goes down like any other app.

It turns a stream down through its PipeWire soft volume, never the volume pactl and the
mixer show (see PipeWire). WirePlumber saves the mixer volume per app and gives it to the app's
next stream; it never sees the soft one, so no ducked level can stick to an app. Turning down
with pactl once did: a chat app and the browser were saved near silent and started that way
for good (2026-12-11).

When it ends, each stream's soft volume goes back to the stream's own volume, which is exact by
construction, and a volume he changed while it was down already won, since a mixer write beats
the soft one. That happens the moment the exchange ends, with no linger, and the sound hold
(voice/speakers.py) plays what it paused only after that, through before_resume() and
on_release: "There shall never be a moment where video is playing that was playing before,
where there is no audio" (Marcus, 2026-11-22). The hold's own dims go through dim() and lift()
here, the same way.

What is turned down is written to ~/.local/state/diablo/ducked.json, so a crash gives
everything back on the next start and a stop gives it back on the way out. On start and every
CHECK_S seconds with no conversation on, check() lifts any stream whose soft volume still sits
below its own.

Settings, in ~/.config/diablo/duck.json, edited from the central card's Settings:
    {"on": true, "level": 20}

"Don't turn it down" keeps the sound up for the rest of the conversation: suspend().
"""

import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from . import platform

log = logging.getLogger("diablo.duck")

CONFIG_FILE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "diablo" / "duck.json"
STATE_FILE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "diablo" / "ducked.json"
DEFAULTS = {"on": True, "level": 20}
LEVELS = (10, 15, 20, 30)
POLL_S = 0.25
SLACK = 700
DUCK_STEPS, DUCK_SECONDS = 3, 0.09
RESTORE_STEPS, RESTORE_SECONDS = 6, 0.3
SUSPEND_IDLE_S = 600.0
CHECK_S = 30.0
LEGACY_DAYS = 14
OWN = ("diablo", "pw-play")
DISCORD = ("discord", "vesktop", "legcord", "armcord", "webcord", "equibop", "dissent")
ALL = "all"


def settings(path=None):
    path = path or CONFIG_FILE
    try:
        raw = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    if isinstance(raw.get("on"), bool):
        out["on"] = raw["on"]
    try:
        out["level"] = max(0, min(100, int(round(float(raw.get("level", out["level"]))))))
    except (TypeError, ValueError, OverflowError):
        pass
    return out


def save_settings(changes, path=None):
    path = Path(path or CONFIG_FILE)
    current = settings(path)
    if isinstance(changes.get("on"), bool):
        current["on"] = changes["on"]
    if changes.get("level") is not None:
        current["level"] = changes["level"]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(current) + "\n")
    tmp.replace(path)
    return settings(path)


class PipeWire:
    """What the Linux mixer seam is made of: the playback streams, read with pw-dump and turned down through
    their soft volume.

    A stream has two volumes. channelVolumes is the one pactl, pavucontrol and the app itself
    set, and WirePlumber saves it per app. softVolumes is the gain PipeWire applies, which a
    channelVolumes write overrides, and which WirePlumber never saves. Ducking writes only the
    soft volume, so his saved app volumes never see a ducked level, a stream that closes while
    down leaves nothing behind, and giving back means setting the soft volume to the channel
    volume, which nobody but him or the app changed. Volumes here are in pactl units, 65536 for
    100% on its cubic scale, the same as the hold's ops; index is the pactl sink-input index,
    which is the node's object.serial."""

    def __init__(self):
        self.ids = {}

    @staticmethod
    def _run(cmd):
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout if done.returncode == 0 else None

    def streams(self):
        """The playback streams, or None when pw-dump did not answer: an empty list would read
        as every stream gone."""
        out = self._run(["pw-dump"])
        if out is None:
            return None
        try:
            raw = json.loads(out or "[]")
        except ValueError:
            return None
        streams, ids, talking = [], {}, False
        for obj in raw if isinstance(raw, list) else []:
            if not isinstance(obj, dict) or obj.get("type") != "PipeWire:Interface:Node":
                continue
            info = obj.get("info") or {}
            props = info.get("props") or {}
            if props.get("media.class") == "Stream/Input/Audio" and discord(props):
                talking = True
            if props.get("media.class") != "Stream/Output/Audio":
                continue
            index = _pid(props.get("object.serial"))
            if index is None:
                continue
            params = next((p for p in (info.get("params") or {}).get("Props") or []
                           if isinstance(p, dict) and p.get("channelVolumes")), {})
            ids[index] = obj.get("id")
            soft = params.get("softVolumes")
            streams.append({
                "index": index,
                "app": str(props.get("application.name") or ""),
                "binary": str(props.get("application.process.binary") or ""),
                "node": str(props.get("node.name") or ""),
                "pid": _pid(props.get("application.process.id")),
                "title": str(props.get("media.name") or ""),
                "volume": [units(v) for v in params.get("channelVolumes") or []],
                "soft": [units(v) for v in soft] if soft else None,
                "call": discord(props),
            })
        for stream in streams:
            stream["call"] = stream["call"] and talking
        self.ids = ids
        return streams

    def set_volume(self, index, values):
        """The mixer volume, through pactl. Only recover() uses it, for a ducked.json written
        before the duck moved to the soft volume."""
        self._run(["pactl", "set-sink-input-volume", str(index), *[str(int(round(v))) for v in values]])

    def set_soft(self, index, values):
        """Whether the stream took it: False for one streams() did not list, or when pw-cli failed."""
        node = self.ids.get(index)
        if node is None or not values:
            return False
        gains = ", ".join(f"{linear(v):.10f}" for v in values)
        return self._run(["pw-cli", "set-param", str(node), "Props", f"{{ softVolumes: [ {gains} ] }}"]) is not None


class Mixer:
    """The mixer seam of this platform, as the duck asks for it. Without one there are no streams to turn down."""

    def streams(self):
        return platform.standing().mixer.streams()

    def set_soft(self, index, values):
        return platform.act("mixer", "set_soft", index, values)[0]

    def set_volume(self, index, values):
        return platform.act("mixer", "set_volume", index, values)[0]


def discord(props):
    """Whether a PipeWire node is a Discord client's. One that holds a microphone is in a call."""
    names = " ".join(str(props.get(key) or "") for key in (
        "application.name", "application.process.binary", "application.id", "node.name")).lower()
    return any(name in names for name in DISCORD)


def units(gain):
    """A linear gain in pactl units (65536 is 100% on pactl's cubic scale)."""
    try:
        return int(round(max(0.0, float(gain)) ** (1 / 3) * 65536))
    except (TypeError, ValueError):
        return 0


def linear(value):
    return max(0.0, float(value) / 65536) ** 3


def _pid(value):
    try:
        pid = int(value)
    except (TypeError, ValueError):
        return None
    return pid if pid > 0 else None


def mine(stream, pid=None):
    """A stream the ears' own process plays."""
    return _pid(stream.get("pid")) == (os.getpid() if pid is None else pid)


def own(stream, pid=None):
    """Diablo's voice and chimes: application name Diablo (or a bare pw-play), his voice node,
    or a stream from the ears' own process. pw-play names every node it makes pw-play, so the
    node name only counts when it is his."""
    if str(stream.get("app") or "").lower().startswith(OWN) or str(stream.get("node") or "").lower().startswith("diablo"):
        return True
    return mine(stream, pid)


def app_key(stream):
    return (stream.get("app") or stream.get("binary") or "unknown").lower()


def near(a, b):
    return len(a) == len(b) and len(a) > 0 and all(abs(x - y) <= SLACK for x, y in zip(a, b))


def lowered(volume, level):
    return [int(round(v * level / 100)) for v in volume]


_SOUND = r"(?:the\s+)?(?:sound|volume|music|video|audio|song|stream)"
_ANY = rf"(?:it|that|this|{_SOUND})"
_NOT = r"(?:don'?t|do\s+not|stop|quit|no\s+more)"
KEEP_UP = re.compile(
    rf"\b{_NOT}\s+(?:turning|turn)\s+{_ANY}\s+down\b"
    rf"|\b{_NOT}\s+(?:turning|turn)\s+down\s+{_ANY}\b"
    rf"|\b{_NOT}\s+(?:ducking|duck)\b"
    rf"|\b{_NOT}\s+(?:dimming|dim|lowering|lower|muting|mute)\s+{_SOUND}\b"
    rf"|\bkeep\s+{_SOUND}\s+(?:up|loud|on)\b"
    rf"|\bleave\s+{_SOUND}\s+(?:alone|up|be|loud|as\s+it\s+is)\b",
    re.I,
)


FILLER = re.compile(r"\b(?:diablo|please|just|now|ok(?:ay)?|and|so|hey|for\s+now|this\s+time|while\s+we\s+talk|thanks?|thank\s+you)\b", re.I)


def wants_sound_up(text):
    """"Don't turn it down", "stop ducking", "keep the music up", "leave the sound alone"."""
    return bool(KEEP_UP.search(text or ""))


def only_sound_up(text):
    """True when asking for the sound to stay up is all the line says, so nothing else in it
    needs the brain."""
    rest = FILLER.sub(" ", KEEP_UP.sub(" ", text or ""))
    return not re.sub(r"[^\w]+", "", rest)


class Ducker:
    """One per ears process. update() follows the ears' state; the thread does the rest."""

    def __init__(self, backend=None, config_file=None, state_file=None, clock=time.monotonic, wall=time.time):
        self.backend = backend or Mixer()
        self.config_file = config_file or CONFIG_FILE
        self.state_file = Path(state_file or STATE_FILE)
        self.clock, self.wall = clock, wall
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.started = False
        self.running = False
        self.thread = None
        self.active = False
        self.engaged = False
        self.ended = False
        self.suspended = False
        self.suspended_at = 0.0
        self.checked_at = None
        self.held = {}
        self.legacy = {}
        self.foreign = lambda: set()
        self.exempt = lambda: []
        self.on_release = lambda: None
        self.his = set()
        self.spared = set()
        self.resumed = set()
        self.cfg = settings(self.config_file)

    def start(self):
        with self.lock:
            if self.started:
                return
            self.started = self.running = True
            self.recover()
        self.thread = threading.Thread(target=self._run, name="duck", daemon=True)
        self.thread.start()

    def stop(self):
        """Gives everything back now. Safe at exit and on a signal."""
        with self.lock:
            self.running = False
            self.active = False
            self._give_back(glide=False)
        self.wake.set()

    def update(self, active):
        """The ears' state writer calls this, so it never waits on the lock the thread holds
        while pw-cli runs."""
        active = bool(active)
        if active == self.active:
            return
        self.active = active
        self.wake.set()

    def suspend(self, on=True):
        """Keeps the sound up for the rest of this conversation, or the next one when none is on."""
        with self.lock:
            self.suspended = bool(on)
            self.suspended_at = self.clock()
            if on:
                self._give_back()
            elif self.started:
                self._tick()
        self.wake.set()

    def configure(self, changes):
        with self.lock:
            self.cfg = save_settings(changes, self.config_file)
            if self.started:
                if not self.cfg["on"]:
                    self._give_back()
                else:
                    self._relevel()
                    self._tick()
            return self.cfg

    def claim(self):
        """Called by the sound hold before it dims anything. Turns down what plays right now
        and returns the streams the hold must leave alone: those turned down here, or ALL while
        he asked for the sound to stay up."""
        with self.lock:
            if not self.started:
                return set()
            if self.suspended:
                return ALL
            if not self.cfg["on"]:
                return set()
            self._unspare()
            self._tick()
            return set(self.held)

    def calls(self):
        """The streams of a call he is in, which a hold must leave alone as well."""
        with self.lock:
            if not self.started:
                return set()
            return {s["index"] for s in self.backend.streams() or [] if s.get("call")}

    def quiet(self):
        """True when the ears run the duck and no conversation is on."""
        return self.started and not self._wanted()

    def dim(self, ops):
        """The sound hold's dims, [{"stream", "from", "to"}], made the same way as the duck's:
        on the soft volume, so WirePlumber never saves them either."""
        moves = [(op["stream"], op["from"], op["to"]) for op in ops if op.get("stream") is not None
                 and op.get("from") and op.get("to")]
        if not moves:
            return
        with self.lock:
            if self.backend.streams() is None:
                return
            self._ramp(moves, DUCK_STEPS, DUCK_SECONDS)

    def lift(self, ops):
        """The sound hold gives its dims back: each stream's soft volume goes back to its own
        volume, the exact one, whoever moved it since. While a conversation is on, a stream the
        duck would turn down goes straight to the duck's level instead, never up and down again,
        and the duck gives it back when the conversation ends."""
        with self.lock:
            streams = self.backend.streams()
            if streams is None:
                return
            live = {s["index"]: s for s in streams}
            ducking = self.started and self._wanted() and self.cfg["on"] and not self.suspended
            moves, taken = [], []
            for op in ops:
                stream = live.get(op.get("stream"))
                if stream is None or stream["index"] in self.held or not stream["volume"]:
                    continue
                soft = stream.get("soft")
                if soft and len(soft) == len(stream["volume"]):
                    if not any(v - x > SLACK for x, v in zip(soft, stream["volume"])):
                        continue
                    start = soft
                else:
                    start = op.get("to") if len(op.get("to") or []) == len(stream["volume"]) else stream["volume"]
                if ducking and self._takes(stream):
                    low = lowered(stream["volume"], self.cfg["level"])
                    self.held[stream["index"]] = {"app": app_key(stream), "name": stream["app"] or stream["binary"],
                                                  "from": stream["volume"], "to": low}
                    taken.append((stream["index"], start, low))
                    continue
                moves.append((stream["index"], start, stream["volume"]))
            if taken:
                self._save()
                self._ramp(taken, DUCK_STEPS, DUCK_SECONDS)
            if moves:
                self._ramp(moves, RESTORE_STEPS, RESTORE_SECONDS)

    def before_resume(self, names=(), streams=()):
        """The sound hold calls this right before it plays what it paused, and waits for it, so
        nothing it resumes plays turned down. With the conversation over, everything comes back
        now. Mid conversation, the streams of those players come back and their apps stay up
        until the next hold claims the sound, which pauses or dims them again by its rules."""
        with self.lock:
            if not self.started:
                return
            if not self._wanted():
                self._tick()
                return
            names = {str(n).lower() for n in names if n}
            streams = set(streams)
            self.spared |= names

            def theirs(index, stream):
                if index in streams:
                    return True
                found = {self.held[index]["app"]}
                if stream is not None:
                    found |= {stream["app"].lower(), stream["binary"].lower()}
                return bool(names & found)

            held = set(self.held)
            self._give_back(only=theirs)
            given = held - set(self.held)
            self.his |= given
            self.resumed |= given

    def _unspare(self):
        self.his -= self.resumed
        self.resumed = set()
        self.spared = set()

    def status(self):
        cfg = self.cfg
        return {"on": cfg["on"], "level": cfg["level"], "levels": list(LEVELS),
                "active": self.engaged, "suspended": self.suspended, "held": len(self.held)}

    def _wanted(self):
        return self.active

    def _run(self):
        while True:
            wait = self._step()
            if wait is None:
                return
            self.wake.wait(wait)
            self.wake.clear()

    def _step(self):
        """One pass of the thread: the seconds until the next, or None once stopped. A
        conversation that just ended hands on to on_release outside the lock, since the hold
        takes its own lock first and then this one."""
        with self.lock:
            if not self.running:
                return None
            try:
                self._tick()
            except Exception:
                log.exception("duck tick failed")
            ended, self.ended = self.ended, False
            fast = self.engaged or self.held or self._wanted()
            wait = POLL_S if fast else (2.0 if self.legacy else CHECK_S)
        if ended:
            try:
                self.on_release()
            except Exception:
                log.exception("the hold after the duck failed")
        return wait

    def _tick(self):
        wanted = self._wanted()
        if self.engaged and not wanted:
            self.engaged = False
            self.suspended = False
            self.spared = set()
            self.resumed = set()
            self.ended = True
        if self.held and (not wanted or not self.cfg["on"] or self.suspended):
            self._give_back()
        if self.suspended and not self.engaged and self.clock() - self.suspended_at > SUSPEND_IDLE_S:
            self.suspended = False
        if wanted and not self.engaged:
            self.engaged = True
            self.his = set()
            self.spared = set()
            self.resumed = set()
            self.cfg = settings(self.config_file)
        if wanted:
            self._free_call()
        if wanted and self.cfg["on"] and not self.suspended:
            self._sweep()
        elif not wanted and not self.held and (self.checked_at is None or self.clock() - self.checked_at >= (2.0 if self.legacy else CHECK_S)):
            self.checked_at = self.clock()
            self.check()

    def _free_call(self):
        """A hold's dim of Discord goes when he joins a call, whatever the duck's own settings."""
        foreign = self.foreign() or set()
        if not foreign:
            return
        for stream in self.backend.streams() or []:
            if stream.get("call") and stream["index"] in foreign and any(
                    v - s > SLACK for s, v in zip(stream.get("soft") or [], stream["volume"])):
                self.backend.set_soft(stream["index"], stream["volume"])

    def _sweep(self):
        streams = self.backend.streams()
        if streams is None:
            return
        live = {s["index"]: s for s in streams}
        calls = {s["index"] for s in streams if s.get("call")}
        if calls.intersection(self.held):
            # He joined a call while its app was down.
            self._give_back(only=lambda index, _: index in calls)
        changed = False
        for index in [i for i in self.held if i not in live]:
            self.held.pop(index)
            changed = True
        for index, entry in list(self.held.items()):
            if not near(live[index]["volume"], entry["from"]):
                # He, or the app, set the stream's own volume: that write already beats the
                # soft one, so the stream plays at his level and stays his until the end.
                self.held.pop(index)
                self.his.add(index)
                self.backend.set_soft(index, live[index]["volume"])
                changed = True
        for index, entry in self.held.items():
            # Any Props write on the stream, even one that keeps its volume or only sets mute,
            # puts its own volume back in charge, and the soft volume reads the same after it.
            # So the duck says its level again on every look.
            self.backend.set_soft(index, entry["to"])
        foreign = self.foreign() or set()
        moves = []
        for stream in streams:
            index, volume = stream["index"], stream["volume"]
            if index in self.held or index in foreign or not self._takes(stream):
                continue
            low = lowered(volume, self.cfg["level"])
            self.held[index] = {"app": app_key(stream), "name": stream["app"] or stream["binary"], "from": volume, "to": low}
            moves.append((index, volume, low))
            changed = True
        if changed:
            self._save()
        if moves:
            self._ramp(moves, DUCK_STEPS, DUCK_SECONDS)
            log.info("turned down %s", ", ".join(self.held[i]["name"] or str(i) for i, _, _ in moves))

    def _takes(self, stream):
        """A stream the duck turns down: not his, not a call he is in, not one he moved, not one his
        gvoice rules keep playing, not one spared because its player was just resumed."""
        if own(stream) or stream.get("call") or stream["index"] in self.his or not stream["volume"]:
            return False
        exempt = [m for m in self.exempt() or [] if m]
        names = [n for n in (stream["app"].lower(), stream["binary"].lower()) if n]
        return not any(m in n for m in exempt for n in names) and not self.spared.intersection(names)

    def _relevel(self):
        """A new level while turned down: the streams move to it from their own volume, except
        one he moved meanwhile, which is his and left where he put it."""
        streams = self.backend.streams()
        if streams is None:
            return
        live = {s["index"]: s for s in streams}
        moves = []
        for index, entry in list(self.held.items()):
            stream = live.get(index)
            if stream is None:
                continue
            if not near(stream["volume"], entry["from"]):
                self.held.pop(index)
                self.his.add(index)
                continue
            low = lowered(entry["from"], self.cfg["level"])
            if low != entry["to"]:
                moves.append((index, entry["to"], low))
                entry["to"] = low
        if moves:
            self._save()
            self._ramp(moves, DUCK_STEPS, DUCK_SECONDS)

    def _give_back(self, glide=True, only=None):
        """Everything held comes back, or only the streams only(index, live stream) picks. Each
        stream's soft volume goes back to its own volume as it is now, which nobody but him or
        the app sets, so it is exact. A stream that closed meanwhile needs nothing: no ducked
        level was ever saved for its app."""
        if not self.held:
            return
        streams = self.backend.streams()
        if streams is None:
            return
        live = {s["index"]: s for s in streams}
        picked = [i for i in list(self.held) if only is None or only(i, live.get(i))]
        moves, given = [], []
        for index in picked:
            entry = self.held.pop(index)
            stream = live.get(index)
            if stream is None or not stream["volume"]:
                continue
            start = entry["to"] if len(entry["to"]) == len(stream["volume"]) else stream["volume"]
            moves.append((index, start, stream["volume"]))
            given.append(entry["name"] or str(index))
        if moves:
            if glide:
                self._ramp(moves, RESTORE_STEPS, RESTORE_SECONDS)
            else:
                for index, _, end in moves:
                    self.backend.set_soft(index, end)
            log.info("gave back %s", ", ".join(given))
        self._save()

    def check(self):
        """The safety net, on start and every CHECK_S while no conversation is on: a stream whose
        soft volume sits below its own volume was left turned down by a run that died, or by a
        path nothing gave back, and gets its own volume again. Diablo's own streams and what the
        sound hold dims right now are left alone."""
        streams = self.backend.streams()
        if streams is None:
            return []
        foreign = self.foreign() or set()
        lifted = []
        for stream in streams:
            soft, volume = stream.get("soft"), stream["volume"]
            if own(stream) or stream["index"] in self.held or stream["index"] in foreign or not soft or len(soft) != len(volume):
                continue
            if any(v - s > SLACK for s, v in zip(soft, volume)):
                self.backend.set_soft(stream["index"], volume)
                lifted.append(stream["app"] or stream["binary"] or str(stream["index"]))
        if lifted:
            log.warning("lifted %s, left turned down", ", ".join(lifted))
        if self.legacy:
            before = len(self.legacy)
            self._mend_legacy(streams)
            if len(self.legacy) != before:
                self._save()
        return lifted

    def _ramp(self, moves, steps, seconds):
        for step in range(1, steps + 1):
            t = step / steps
            for index, start, end in moves:
                self.backend.set_soft(index, [a + (b - a) * t for a, b in zip(start, end)])
            if step < steps and seconds:
                time.sleep(seconds / steps)

    def _save(self):
        try:
            if not self.held and not self.legacy:
                self.state_file.unlink(missing_ok=True)
                return
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({
                "at": self.wall(),
                "soft": True,
                "held": [dict(entry, index=index) for index, entry in self.held.items()],
                "legacy": self.legacy,
            }))
            tmp.replace(self.state_file)
        except OSError as error:
            log.warning("ducked.json not written: %s", error)

    def recover(self):
        """What a run that died left turned down goes back up. A file from before the duck moved
        to the soft volume held streams whose own volume it had lowered: those get the volume
        it wrote down for them, where nobody moved it since."""
        try:
            saved = json.loads(self.state_file.read_text())
        except (OSError, ValueError):
            saved = None
        if isinstance(saved, dict):
            held = {}
            for entry in saved.get("held") or []:
                try:
                    held[int(entry["index"])] = {"app": str(entry["app"]), "name": str(entry.get("name") or ""),
                                                 "from": [int(v) for v in entry["from"]], "to": [int(v) for v in entry["to"]]}
                except (KeyError, TypeError, ValueError):
                    continue
            if held:
                log.info("giving back %d left turned down by the last run", len(held))
            if saved.get("soft"):
                self.held = held
                self._give_back(glide=False)
            else:
                self._legacy(held, saved.get("orphans"))
            legacy = saved.get("legacy") if isinstance(saved.get("legacy"), dict) else {}
            for key, entry in legacy.items():
                self.legacy.setdefault(str(key), entry)
        self._save()
        self.checked_at = self.clock()
        self.check()

    def _legacy(self, held, orphans):
        """A ducked.json from before the soft volume: the old duck lowered the mixer volume, which
        WirePlumber saved for the app. Streams still live and still down get the volume it wrote
        down; an app whose stream closed while down (an orphan) is kept in self.legacy, and its
        next stream that starts at the low level is lifted the same way, which mends the saved
        volume too."""
        streams = self.backend.streams()
        live = {s["index"]: s for s in streams or []}
        for index, entry in held.items():
            stream = live.get(index)
            if stream is not None and near(stream["volume"], entry["to"]):
                self._set_mixer(index, entry["from"])
            elif stream is None:
                self.legacy[entry["app"]] = {"from": entry["from"], "to": entry["to"], "at": self.wall()}
        for key, orphan in (orphans if isinstance(orphans, dict) else {}).items():
            if isinstance(orphan, dict) and "from" in orphan and "to" in orphan:
                self.legacy[str(key)] = {"from": orphan["from"], "to": orphan["to"], "at": orphan.get("at", self.wall())}
        if streams is not None:
            self._mend_legacy(streams)

    def _mend_legacy(self, streams):
        cutoff = self.wall() - LEGACY_DAYS * 86400
        for key in [k for k, o in self.legacy.items() if o.get("at", 0) < cutoff]:
            self.legacy.pop(key)
        for stream in streams:
            orphan = self.legacy.get(app_key(stream))
            if orphan is None or len(stream["volume"]) != len(orphan["from"]):
                continue
            if near(stream["volume"], orphan["to"]):
                self._set_mixer(stream["index"], orphan["from"])
                log.info("gave back the saved volume of %s", app_key(stream))
            self.legacy.pop(app_key(stream), None)

    def _set_mixer(self, index, values):
        if hasattr(self.backend, "set_volume"):
            self.backend.set_volume(index, values)

DUCK = Ducker()
