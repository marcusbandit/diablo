"""The setup for the ears, run inside the ears service and drawn by the desktop app.

A Session asks Marcus for one thing: his name, said as many times as he likes with a short
break each time, in one open recording. No tick, no take that is too early or too late: the
loudness curve finds each name, and the quiet between two is the break. It ends when he
presses Done (POST /v1/ears/train/done), after NAMES_QUIET_S with no new name once he has
said it NAMES_ENOUGH times, or at NAMES_MAX_S. Every name found is saved as a take, kept on
the audio alone (wake.name_takes): only a click, a sound far too long for one word, or one cut
off by the recording's start or end is left out, and the page says which and why. Nothing the
model or the recogniser thinks of a take decides it. The whole recording is kept as well, so
takes can be cut again later, and the breaks are saved as this room.

Then the mic goes straight back to the ears and the learning runs beside them, so he can be
used while he learns. Every step is published through snapshot(), which the service serves
at GET /v1/ears. A session with retrain=True skips straight to the learning, and with quiet
it says nothing: that is the learning the ears start by themselves once enough new wakes
from everyday use are saved (see Controller.autolearn in voice/ears_api.py).

The learning itself runs as a separate process in a capped systemd scope
(`python -m voice.ears learn`), so the service stays small; it reports progress as JSON
lines on stdout.

Each name trains on its own: a Session for word "milim" records and learns Milim, and speaks
in her voice, while Diablo's model keeps answering.
"""

import json
import logging
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

from . import chime, wake

log = logging.getLogger("diablo.train")

FIRST_INTRO = "I will learn how you say my name, so I answer only you."
MORE_INTRO = "I already have {have} recordings of my name. Let us add more."
NAMES_INTRO = "Say my name as many times as you like, with a short pause between each. Press Done when you are finished."
NONE_HEARD = "I did not hear my name, so nothing has changed."
LEARN_LINE = "I will learn your voice now. You may speak to me while I do."
LEARNED_NOISY = "I have finished, but I still woke on other sounds. More recordings would help."
LEARNED_MISSES = "I have finished, but I missed some of your recordings. A few more would help."
LEARNED = "I have finished. I know your voice better now."
PAUSED_LINE = "I've paused what was playing, so I only hear you. It comes back when we're done."

NAMES_MAX_S = 300.0
NAMES_ENOUGH = 10
NAMES_QUIET_S = 10.0
# With no name at all in this long, the step ends.
NAMES_NONE_S = 45.0
# How often the names so far are counted for the page.
COUNT_EVERY_S = 0.3
# Digital level of the computer's own output during a name above which the take is marked as
# heard over it. It is kept and learned all the same.
BLEED_RMS = 0.004
# Whole setup recordings kept per name, newest first.
RECORDINGS_KEPT = 20
# Output still buffered behind his last spoken line reaches the tap this long after it ends.
TAP_GRACE_S = 0.3
REPO = Path(__file__).resolve().parent.parent
# Lines of the learning that move its progress bar: six logged steps a fit, for a trial model and the
# real one, then the calibration line. See wake.train, wake._learn and wake._fit_mined.
LEARN_TICKS = 2 * wake.NETS * (1 + wake.ROUNDS) * 6 + 1
# The ears are free to hear a spoken line from the setup in these states.
IDLE = ("asleep", "untrained", "training", "off")


class Stopped(Exception):
    pass


def _take(found):
    """A take as the page shows it: kept or not, why not, and how long the sound was."""
    return {"ok": found["ok"], "why": found["why"],
            "seconds": round((found["b"] - found["a"]) * wake.HOP / wake.RATE, 2)}


def saved(word=None):
    samples = wake.word_of(word).samples
    kinds = ("pos", "speech", "room", *wake.LIVE_KINDS.values())
    return {kind: len(list((samples / kind).glob("*.wav"))) for kind in kinds}


class _Loudness:
    """The 20 ms loudness curve of a stream that arrives in blocks of any size."""

    def __init__(self):
        self.frames, self.rest = [], np.zeros(0, dtype=np.float32)

    def add(self, block):
        audio = np.concatenate([self.rest, block])
        whole = len(audio) // wake.HOP * wake.HOP
        self.frames.extend(wake.envelope_db(audio[:whole]).tolist())
        self.rest = audio[whole:]

    def db(self):
        return np.asarray(self.frames, dtype=np.float64)


class Session:
    """One setup run. The service hands it the mic while holds_mic is true, and only then."""

    STOPPED = "Stopped. Every name so far is kept."
    NO_MIC = "No audio from the microphone. Any names so far are kept."

    def __init__(self, cfg, mic, settings, live=None, tap=None, fresh=False, retrain=False,
                 speaker=None, learn=None, quiet=False, word=None):
        from .ears import _Quiet

        self.cfg, self.mic, self.settings, self.live, self.tap = cfg, mic, settings, live, tap
        self.fresh, self.retrain, self.quiet = fresh, retrain, quiet
        self.word = wake.word_of(word)
        if speaker is None:
            from .tts import Speaker

            speaker = Speaker(cfg, _Quiet())
            speaker._gap = lambda: 0.3
            # Milim asks for her own name in her own voice.
            speaker.persona = self.word.name
        self.speaker = speaker
        self.learn = learn or (lambda cancel: learn_in_scope(cancel, self.word.name))
        self.cancel = threading.Event()
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.thread = None
        self.began = 0.0
        self.state = {
            "active": False, "stage": "starting", "said": "", "recording": False,
            "holds_mic": not retrain, "names": 0, "heard_s": 0.0, "last": None,
            "takes": [], "progress": 0.0, "log": [], "metrics": None, "error": "",
            "paused": [], "retrain": retrain, "quiet": quiet, "started": time.time(),
            "word": self.word.name,
        }

    # ------------------------------------------------------------ state

    def _set(self, **changes):
        with self.lock:
            self.state.update(changes)

    def _append(self, key, item):
        with self.lock:
            self.state[key] = self.state[key] + [item]

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.state))

    @property
    def active(self):
        return self.state["active"]

    @property
    def holds_mic(self):
        """True while the setup itself reads the mic; the ears answer as usual the rest of the time."""
        return self.state["active"] and self.state["holds_mic"]

    # ------------------------------------------------------------ control

    def start(self):
        self._set(active=True)
        self.thread = threading.Thread(target=self._run, name="ears-train", daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.cancel.set()
        self.speaker.stop_now()

    def finish(self):
        """Done was pressed: the name step ends and keeps every name it heard. Only while it
        records, so a press during the intro cannot end it before it starts."""
        if not (self.state["stage"] == "names" and self.state["recording"]):
            return False
        self.done.set()
        return True

    def _check(self):
        if self.cancel.is_set():
            raise Stopped()

    # ------------------------------------------------------------ steps

    def say(self, text):
        self._check()
        self._set(said=text)
        if self.quiet:
            return
        state, _, _ = self.speaker.say(text, self.settings.get(), interruptible=False)
        if state == "unspoken":
            # No voice available: give the words on screen time to be read.
            self.cancel.wait(min(len(text) / 18, 4))
        self._check()

    def tell(self, text):
        """A line once the mic is back with the ears: spoken only while they are idle, else shown."""
        if self.live is not None and self.live.snapshot()["state"] not in IDLE:
            self._set(said=text)
            return
        try:
            self.say(text)
        except Stopped:
            pass

    def record_names(self):
        """His name, over and over, in one recording; saves each one found. Returns how many."""
        names = list((self.word.samples / "pos").glob("*.wav"))
        # Numbered after the highest one, so a deleted take never gets a good one overwritten.
        n = max((int(p.stem) for p in names if p.stem.isdigit()), default=-1) + 1
        self._set(names=0, heard_s=0.0, takes=[])
        self.say(NAMES_INTRO)
        blocks, first, lost = self.hear(NAMES_ENOUGH, NAMES_QUIET_S)
        kept = self._save_names(blocks, first, n)
        if lost is not None:
            raise lost
        self._check()
        return kept

    def hear(self, enough, quiet_s):
        """One open recording of a word said again and again, until Done, or quiet_s of silence once there are enough of
        them. The mic's blocks, when the first came, and what went wrong with the mic, if anything."""
        self.mic.drain()
        self.began = began = time.monotonic()
        loud = _Loudness()
        blocks, first, counted, lost = [], None, 0.0, None
        self.done.clear()
        self._set(stage="names", recording=True)
        try:
            while not self.done.is_set() and not self.cancel.is_set():
                try:
                    stamp, block = self.mic.read(timeout=2.0)
                except queue.Empty as error:
                    lost = error
                    break
                if stamp < began:
                    continue
                first = stamp if first is None else first
                blocks.append(block)
                loud.add(block)
                heard = len(loud.frames) * wake.HOP / wake.RATE
                if heard - counted < COUNT_EVERY_S:
                    continue
                counted = heard
                db = loud.db()
                found = wake.name_takes(db, live=True)
                kept = sum(t["ok"] for t in found)
                self._set(names=kept, heard_s=round(heard, 1), takes=[_take(t) for t in found])
                if (heard >= NAMES_MAX_S or (kept >= enough and wake.quiet_s(db) >= quiet_s)
                        or (not kept and heard >= NAMES_NONE_S)):
                    break
        finally:
            self._set(recording=False)
        return blocks, first, lost

    def _save_names(self, blocks, first, n):
        if not blocks:
            return 0
        audio = np.concatenate(blocks)
        stamp = time.strftime('%Y%m%d-%H%M%S')
        self._keep_recording(audio, stamp)
        db = wake.envelope_db(audio)
        found = wake.name_takes(db)
        spans = [(t["a"], t["b"]) for t in found if t["ok"]]
        words = iter(wake.cut_names(audio, spans, around=wake.sounds(db)))
        takes = []
        for t in found:
            take = _take(t)
            if t["ok"]:
                wake.write_wav(self.word.samples / "pos" / f"{n:03d}.wav", next(words))
                take.update(file=f"{n:03d}.wav", bled=self._bleed(first, (t["a"], t["b"])))
                n += 1
            takes.append(take)
        room = wake.between_names(audio, db)
        if len(room) >= int(wake.CLIP_S * wake.RATE):
            wake.write_wav(self.word.samples / "room" / f"{stamp}-names.wav", room)
        kept = [t for t in takes if t["ok"]]
        self._set(takes=takes, names=len(kept), last=kept[-1] if kept else None)
        return len(kept)

    def _keep_recording(self, audio, stamp):
        """The whole recording, so every take in it can be found and cut again later."""
        folder = self.word.samples / "recordings"
        try:
            wake.write_wav(folder / f"{stamp}.wav", audio)
            old = sorted(folder.glob("*.wav"))
            for stale in old[: max(len(old) - RECORDINGS_KEPT, 0)]:
                stale.unlink(missing_ok=True)
        except OSError as error:
            log.warning("the whole recording was not kept: %s", error)

    def _bleed(self, first, span):
        """Whether the computer played sound while this name was said. Only noted, never a reason to drop it."""
        if self.tap is None or first is None:
            return False
        a, b = span
        since = max(first + a * wake.HOP / wake.RATE, self.began + TAP_GRACE_S)
        until = first + b * wake.HOP / wake.RATE
        if until <= since:
            return False
        return self.tap.level(since=since, until=until) > BLEED_RMS

    def run_learning(self):
        self._set(stage="learning", progress=0.0)
        ticks = 0
        for event in self.learn(self.cancel):
            if "log" in event:
                line = event["log"].strip()
                self._append("log", line)
                if line.startswith("step ") or line.startswith("calibrating"):
                    ticks += 1
                    self._set(progress=min(ticks / LEARN_TICKS, 0.98))
            if "metrics" in event:
                self._set(metrics=event["metrics"], progress=1.0)
            if "error" in event:
                raise RuntimeError(event["error"])
        self._check()
        metrics = self.state["metrics"]
        if not metrics:
            raise RuntimeError("The learning ended without a model.")
        if metrics["validation_fires"]:
            self.tell(LEARNED_NOISY)
        elif metrics["held_out_recall_clean"] < 0.8:
            self.tell(LEARNED_MISSES)
        else:
            self.tell(LEARNED)
        return metrics

    # ------------------------------------------------------------ the run

    def _steps(self):
        from . import speakers

        if not self.retrain:
            if self.fresh:
                # Set aside, never deleted: a start over that gets stopped loses nothing.
                for kind in ("pos", "recordings"):
                    old = self.word.samples / kind
                    if old.exists() and any(old.iterdir()):
                        old.rename(self.word.samples / f"{kind}.before-{time.strftime('%Y%m%d-%H%M%S')}")
            have = saved(self.word)["pos"]
            with speakers.Hush() as hush:
                self._set(paused=list(hush.paused), stage="intro")
                if hush.paused:
                    self.say(PAUSED_LINE)
                self.say(MORE_INTRO.format(have=have) if have else FIRST_INTRO)
                if not self.record_names():
                    self.say(NONE_HEARD)
                    return
                chime.play("done")
                self.say(LEARN_LINE)
            # From here on the ears have the mic back and answer as usual.
            self._set(holds_mic=False)
        self.run_learning()

    def _run(self):
        try:
            self._steps()
            self._set(stage="done")
        except Stopped:
            self._set(stage="stopped", said=self.STOPPED)
        except queue.Empty:
            self._set(stage="failed", error=self.NO_MIC)
        except Exception as error:
            log.exception("setup failed")
            self._set(stage="failed", error=str(error))
        finally:
            self._set(active=False, recording=False, holds_mic=False)


def learn_in_scope(cancel, word="diablo"):
    """Runs `python -m voice.ears learn --word <name>` in a capped scope and yields its JSON events."""
    command = [
        "systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=8000M", "-p", "MemorySwapMax=0",
        sys.executable, "-m", "voice.ears", "learn", "--word", wake.word_of(word).name,
    ]
    proc = subprocess.Popen(command, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    def stopper():
        while proc.poll() is None:
            if cancel.wait(0.5):
                proc.kill()
                return

    threading.Thread(target=stopper, daemon=True).start()
    try:
        for line in proc.stdout:
            try:
                yield json.loads(line)
            except ValueError:
                continue
    finally:
        proc.wait()
    if proc.returncode and not cancel.is_set():
        yield {"error": f"The learning stopped with exit code {proc.returncode}."}


def learn_main(word=None):
    """`python -m voice.ears learn [--word milim]`: train from the saved takes, one JSON event per line."""
    from .config import load_config

    def emit(event):
        print(json.dumps(event), flush=True)

    try:
        word = wake.word_of(word)
        wake.synth_confusables(load_config()["piper_dir"], progress=lambda s: emit({"log": s}), word=word)
        wake.synth_voices(progress=lambda s: emit({"log": s}), word=word)
        metrics = wake.train(progress=lambda s: emit({"log": s}), word=word)
        if metrics.get("installed"):
            try:
                wake.share(progress=lambda s: emit({"log": s}))
            except Exception as error:
                emit({"log": f"the phone keeps the last models: {error}"})
        emit({"metrics": metrics})
        return 0
    except Exception as error:
        emit({"error": str(error)})
        return 1
