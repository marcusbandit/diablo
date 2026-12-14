import contextlib
import io
import logging
import queue
import re
import random
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

import httpx

from . import captions, chime, clips, eyes, hubclient, interrupt, jevfast, kokoro, mouth, ownsound, playback, spoken
from . import state as vstate
from hub import cues, feelings, fishaudio, personas, pronunciation, saying, speechjoin, voices

log = logging.getLogger("diablo.tts")


def _wav_seconds_bytes(wav_bytes):
    """Seconds of audio in a WAV, bounded by the bytes actually present.

    Streamed WAVs (Cartesia) carry a placeholder size of 0xFFFFFFFF in the
    header, which the wave module reads as a day of audio. The byte count is
    the truth about what was received, so the header may only shorten it.
    """
    try:
        with wave.open(io.BytesIO(wav_bytes)) as handle:
            rate = handle.getframerate()
            frame_bytes = handle.getnchannels() * handle.getsampwidth()
            claimed = handle.getnframes() / rate
            present = len(wav_bytes) / (rate * frame_bytes)
            return min(claimed, present)
    except (OSError, EOFError, ValueError, ZeroDivisionError, wave.Error):
        return 0.0


def _wav_seconds(path):
    try:
        with wave.open(str(path)) as handle:
            return handle.getnframes() / handle.getframerate()
    except (OSError, EOFError):
        return 0.0


# Silence he leaves between one utterance ending and the next beginning.
# Varied so back to back replies breathe like speech instead of a tape deck.
GAP_SECONDS = (1.5, 2.5)
# How long a line asked to be ready waits for its audio, which is on its way, before it is fetched anew.
READY_WAIT_S = 4.0

# Jev tags the eyes while the speech is fetched and is usually back first (about 0.3 s against
# 0.5 s). Once the audio is in, he waits at most this much longer, then speaks with neutral eyes.
EYES_WAIT = 0.3

CLIP_PAUSE_S = 0.6


class TimedWav(bytes):
    """WAV bytes with the speech service's word timestamps riding along: `words` is
    [(word, start, end)] in seconds from the clip start, or None. `sent` is what the voice was sent,
    {"text", "engine", "model"}, for the record on the reply (hub/voiced.py)."""

    words = None
    model = None
    local = False
    sent = None

    def by(self, engine, model, text):
        self.sent = {"text": text, "engine": engine, "model": model}
        return self


def scrubbed(text):
    """A line without what a voice would read out wrongly, its cues in place."""
    if isinstance(text, cues.Line):
        return cues.Line(interrupt.scrub(str(text)), cues.between(text.expressive, interrupt.tidy))
    return interrupt.scrub(text)


def _wav(pcm, rate):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm)
    return buf.getvalue()


cartesia_events = speechjoin.cartesia_events

CARTESIA_RATE = speechjoin.RATE
OUT_SKIP_S = 600
_out = {"until": 0.0}
_fish_out = {"until": 0.0}


def refused_for_credits(error):
    """True when Cartesia refused a line because the plan's credits ran out (hub/usage.py has the twin)."""
    answer = getattr(error, "response", None)
    status = getattr(answer, "status_code", None)
    if status == 402:
        return True
    if status not in (403, 429):
        return False
    try:
        answer.read()
        text = answer.text.lower()
    except Exception:
        return False
    return any(w in text for w in ("credit", "overage"))


def _spawn_player(path):
    return subprocess.Popen(
        [*chime.PLAYER, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


class Speaker:
    """Fetches speech and plays it one utterance at a time.

    Every caller goes through `say`, which holds the turn lock from the moment
    playback starts until the clip's measured length has passed and the player
    has exited. The next utterance then waits a further random gap before it
    starts, so he can never talk over himself, whichever thread asked.
    """

    def __init__(self, cfg, capture, clock=time.monotonic, sleep=time.sleep, gap=None, spawn=None, hold=None,
                 output=None, local=None, clips_wait=None, turn=None):
        self.capture = capture
        self.cfg = cfg
        self._holder = hold
        self.speaking = False
        # The line playing now and every line of the last reply with how it ended, so a cut knows
        # what Marcus heard.
        self.line = ""
        self.lines = []
        self.short = False
        self.missed = []
        # What each clip of the last reply was sent to its voice as, with when it started.
        self.sent = []
        self._turn = turn or threading.Lock()
        self._clear_at = 0.0
        self._clock = clock
        self._sleep = sleep
        self._gap = gap or (lambda: random.uniform(*GAP_SECONDS))
        self._spawn = spawn or _spawn_player
        self._output = output if output is not None else (None if spawn else playback.Output())
        self._local = local if local is not None else (None if spawn else kokoro.ENGINE)
        self._clips_wait = clips_wait if clips_wait is not None else (
            None if spawn or output is not None else clips.wait_quiet)
        # Breath between sentences of one reply; the turn gap is for separate replies.
        self.pause = 0.25
        self._killed = threading.Event()
        self._waiting = False
        self._clips = threading.Condition()
        self._clips_queued = 0
        self._clipping = False
        self._clips_cut = threading.Event()
        # Who is speaking, Diablo or Milim: every line is fetched in that persona's voice, the
        # one the hub's settings name for them (hub/personas.py).
        self._bound = threading.local()
        self._persona = personas.DIABLO
        # Called with the feeling Milim starts a reply on, as soon as it is known (ears.show_feeling).
        self.on_feeling = None
        # The Fish voice and pace the hub last named for each persona (hub/voicebook.py), which beat
        # the settings copy: a voice picked for a reply is said in on that very reply.
        self.voices = {}
        self._once = set()
        self.reading = False
        self._ready = {}

    @property
    def persona(self):
        """Whose voice speaks: the one the line at hand is bound to, on the thread making it, else the one set last."""
        return getattr(self._bound, "who", None) or self._persona

    @persona.setter
    def persona(self, who):
        self._persona = who

    @contextlib.contextmanager
    def speaking_for(self, who):
        """Everything this thread makes meanwhile is in who's voice, whatever is set elsewhere."""
        before = getattr(self._bound, "who", None)
        self._bound.who = who
        try:
            yield
        finally:
            self._bound.who = before

    def use_voice(self, spec):
        persona = personas.valid(spec.get("persona"))
        voice = str(spec.get("id") or "").strip()
        if persona and voice:
            self.voices[persona] = {"fish.voice_id": voice, **({"fish.speed": str(spec["speed"])}
                                                                if spec.get("speed") else {})}
            if spec.get("once"):
                self._once.add(persona)
            else:
                self._once.discard(persona)
            log.info("%s speaks in %s from here on", persona, spec.get("name") or voice[:8])

    def settle(self, persona=None):
        """The voices the hub named hold for its turn only: once a new turn or an offer starts, its persona,
        or every persona when none is given, goes back to the settings copy until the hub names a voice
        again, so a voice picked for one reply ends and a default changed in the app is not held back."""
        for who in [persona] if persona else list(personas.PERSONAS):
            self.voices.pop(who, None)
            self._once.discard(who)

    def follow_on(self):
        """He has spoken since the last line, so the next one needs no pause before it."""
        self._clear_at = 0.0

    def keep_ready(self, lines, cfg):
        """Makes the audio of lines likely to be said next, on threads of their own, so saying one of them
        starts at once. Only the newest set is kept."""
        ready = {}
        for line in lines:
            key = (self.persona, line)
            ready[key] = ready.get(key) or self._ready.get(key) or self._make_ready(line, cfg)
        self._ready = ready

    def _make_ready(self, line, cfg):
        made, who = {"done": threading.Event(), "face": None}, self.persona

        def make():
            try:
                with self.speaking_for(who):
                    made["face"] = self.fetch_face(line, cfg, made_ready=False)
            except Exception:
                log.exception("could not make a line ahead of time")
            finally:
                made["done"].set()

        threading.Thread(target=make, daemon=True, name="ready").start()
        return made

    def voiced(self, cfg):
        """The settings narrowed to the speaking persona, with the voice the hub named for her."""
        return {**personas.voiced(cfg or {}, self.persona), **self.voices.get(self.persona, {})}

    def stop_now(self):
        """Kills whatever is playing this instant, or ends a wait for a clip beside the ears.
        Nothing happens when he is silent."""
        if self.speaking or self._waiting:
            self._killed.set()
            return True
        return False

    def cut_clips(self):
        """His name was heard: clips handed to the ears stop, the one playing and every one
        queued, so his turn is not held up behind them. A reply of his is never cut here."""
        with self._clips:
            if not self._clips_queued:
                return False
            self._clips_cut.set()
            if self._clipping:
                self._killed.set()
        log.info("his name cut the clips off")
        return True

    def _cloud_wav(self, text, cfg):
        """The line in the first cloud voice of tts.order that says it (hub/voices.py), or None. Only
        Fish gets its expression cues (hub/cues.py).
        A voice that fails hands the line to the next; the last one's failure is raised."""
        names = voices.order(cfg.get, local=False)
        for index, name in enumerate(names):
            try:
                wav = self._cloud_one(name, text, cfg)
            except (httpx.HTTPError, fishaudio.Error, OSError, ValueError) as error:
                if index == len(names) - 1:
                    raise
                log.warning("%s could not say the line (%s), the next voice takes it", name,
                            getattr(error, "status", None) or type(error).__name__)
                continue
            if wav is not None:
                return wav
        return None

    def _cloud_one(self, name, text, cfg):
        if name == "fish":
            if time.monotonic() < _fish_out["until"]:
                return None
            return self._fish(text, cfg)
        if name == "cartesia":
            if time.monotonic() < _out["until"]:
                return None
            return self._cartesia(str(text), cfg)
        if name == "openai":
            said = saying.for_speech(str(text))
            response = httpx.post(
                "https://api.openai.com/v1/audio/speech",
                headers={"Authorization": f"Bearer {cfg.get('tts_api_key', '')}"},
                json={"model": "tts-1", "input": said, "voice": "onyx", "response_format": "wav"},
                timeout=60,
            )
            response.raise_for_status()
            return TimedWav(response.content).by("openai", "tts-1", said)
        return None

    def _cartesia(self, text, cfg):
        """One line from Cartesia's streaming endpoint, with the timestamp of every word. The
        stream is read whole: the reply plays a line once it is in, as it always has. Japanese
        readings and listed words are said in their own language and set into the line said
        whole in English, so a switch sounds like one voice going on (hub/speechjoin.py)."""
        model = cfg.get("tts_model") or "sonic-latest"
        base = str(cfg.get("utterance_language") or "en")
        runs = [(code, run) for code, run in pronunciation.spoken(text, base) if run.strip()]
        if not runs:
            runs = [(base, saying.for_speech(text))]
        if len(runs) > 1 or runs[0][0] != base:
            log.info("speech in %d runs: %s", len(runs),
                     "; ".join(f"{code}: {run.strip()!r}" if code != base else f"{code}: {len(run.strip())} chars"
                               for code, run in runs))
        headers = {"X-API-Key": cfg.get("tts_api_key", ""), "Cartesia-Version": "2026-08-14"}
        voice = cfg.get("tts_voice_id") or ""
        rate = float(cfg.get("speech_rate") or 1.0)
        sent = []
        refused = []

        def fetch(transcript, language):
            sent.append(len(transcript))
            body = {
                "model_id": model,
                "transcript": transcript,
                "voice": voice,
                "speed": rate if language.startswith("en") else 1.0,
                "language": language,
                "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": CARTESIA_RATE},
                "add_timestamps": True,
            }
            try:
                with httpx.stream("POST", "https://api.cartesia.ai/tts/sse", headers=headers, json=body,
                                  timeout=60) as response:
                    try:
                        response.raise_for_status()
                    except httpx.HTTPStatusError as error:
                        if refused_for_credits(error):
                            refused.append(language)
                        raise
                    return cartesia_events(response.iter_lines())
            except (httpx.HTTPStatusError, ValueError) as error:
                status = getattr(getattr(error, "response", None), "status_code", None)
                if language == base or (status is not None and status not in (400, 422)):
                    raise
                raise speechjoin.Refused(f"{language}: {status or error}") from error

        ok = False
        try:
            pcm, words = speechjoin.speak(runs, base, fetch, voice=["cartesia", model, voice, rate],
                                          cache=speechjoin.clips())
            ok = True
        finally:
            if refused:
                _out["until"] = time.monotonic() + OUT_SKIP_S
            hubclient.report_usage(cfg, "cartesia", model, "characters", sum(sent), "desk", ok=ok,
                                   failure="credits" if refused else "")
        wav = TimedWav(_wav(pcm, CARTESIA_RATE)).by("cartesia", model, "".join(run for _, run in runs))
        wav.words = words
        return wav

    def _kokoro_wav(self, text, cfg):
        """One line from Kokoro on this box, in the persona's local voice, with word times. Japanese
        runs go to her Japanese voice and are set into the English line as on the Cartesia path.
        None when Kokoro is off, missing or fails, so Piper gets the line."""
        engine = self._local
        if not engine or str(cfg.get("kokoro") or "on").strip().lower() in ("off", "0", "false", "no"):
            return None
        voice = personas.kokoro_voice(cfg, self.persona)
        ja_voice = personas.kokoro_voice(cfg, self.persona, japanese=True)
        base = str(cfg.get("utterance_language") or "en")
        runs = [(code, run) for code, run in pronunciation.spoken(text, base) if run.strip()]
        if not runs:
            runs = [(base, saying.for_speech(text))]
        rate = float(cfg.get("speech_rate") or 1.0)
        sent = []

        def fetch(transcript, language):
            sent.append(len(transcript))
            if language.startswith("ja"):
                if not engine.speaks("ja"):
                    raise speechjoin.Refused("ja: no Japanese reader")
                return engine.say(transcript, ja_voice)
            return engine.say(transcript, voice, rate)

        started = time.monotonic()
        ok = False
        try:
            pcm, words = speechjoin.speak(runs, base, fetch, voice=["kokoro", voice, ja_voice, rate],
                                          cache=speechjoin.clips())
            ok = True
        except kokoro.Unavailable:
            return None
        except Exception:
            log.exception("kokoro could not say the line, piper takes it")
            return None
        finally:
            if sent and getattr(engine, "ready", True):
                hubclient.report_usage(cfg, "kokoro", kokoro.MODEL, "characters", sum(sent), "desk", ok=ok)
        log.info("kokoro said %d chars in %.2f s (%s)", sum(sent), time.monotonic() - started, voice)
        wav = TimedWav(_wav(pcm, kokoro.RATE)).by("kokoro", kokoro.MODEL, "".join(run for _, run in runs))
        wav.words = words
        return wav

    def _fish(self, text, cfg):
        """One line from Fish Audio's streaming endpoint with the time of every word, read whole
        like Cartesia's. S3 Pro reads English and Japanese mixed, so the whole reply goes out in
        one request with readings, kana and its expression cues in place (hub/pronunciation.py
        `acted`), never cut into runs."""
        get = cfg.get
        api_key = fishaudio.key(get)
        name = fishaudio.model(get)
        voice = str(get("fish.voice_id") or "").strip() or personas.fish_voice(cfg, self.persona)
        lag = fishaudio.latency(get)
        base = str(get("utterance_language") or "en")
        transcript = (pronunciation.acted(text, base, self.persona) if cues.on(get)
                      else pronunciation.whole(str(text), base))
        rate, loud = fishaudio.speed(get), fishaudio.volume(get)
        stats = {}
        try:
            pcm, words = fishaudio.speak(transcript, api_key, voice, base,
                                         rate if base.startswith("en") else 1.0, lag, name, stats=stats,
                                         volume=loud)
        except fishaudio.Error as error:
            if error.credits:
                _fish_out["until"] = time.monotonic() + OUT_SKIP_S
            hubclient.report_usage(cfg, "fish", name, "bytes", fishaudio.bytes_of(transcript), "desk", ok=False,
                                   failure="credits" if error.credits else "")
            raise
        used, transcript = stats.get("model") or name, stats.get("text") or transcript
        hubclient.report_usage(cfg, "fish", used, "bytes", fishaudio.bytes_of(transcript), "desk", ok=True)
        log.info("fish (%s) said %d bytes in one request, first audio %.0f ms, whole line %.0f ms", used,
                 fishaudio.bytes_of(transcript), (stats.get("first_audio_s") or 0) * 1000,
                 (stats.get("total_s") or 0) * 1000)
        wav = TimedWav(_wav(pcm, speechjoin.RATE)).by("fish", used, transcript)
        wav.words = words
        wav.model = used
        return wav

    def _piper_wav(self, text, cfg):
        piper_dir = Path(cfg["piper_dir"])
        binary = piper_dir / "piper"
        model = piper_dir / "voice.onnx"
        if not binary.exists() or not model.exists():
            return None
        out = piper_dir / "out.wav"
        text = saying.calm(text)
        try:
            subprocess.run(
                [str(binary), "--model", str(model), "--output_file", str(out)],
                input=text.encode(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=True,
            )
        except (subprocess.SubprocessError, OSError):
            return None
        return TimedWav(out.read_bytes()).by("piper", "", text)

    def _wait_for_turn(self):
        """Blocks until the gap after the previous utterance has passed."""
        remaining = self._clear_at - self._clock()
        while remaining > 0:
            self._sleep(min(remaining, 0.05))
            remaining = self._clear_at - self._clock()

    def _wait_for_clips(self):
        """Blocks while a clip plays outside the ears, so he never talks over a sample he started."""
        if self._clips_wait is None:
            return
        self._waiting = True
        try:
            self._clips_wait(stop=self._killed.is_set)
        except Exception:
            log.exception("could not check for clips playing, speaking anyway")
        finally:
            self._waiting = False

    def _take_turn(self, handed):
        """Takes the turn lock. Clips handed to the ears go first: a line asked for while any wait
        for their turn waits behind the last of them."""
        while True:
            if not handed:
                with self._clips:
                    while self._clips_queued:
                        self._clips.wait(0.05)
            self._turn.acquire()
            if handed or not self._clips_queued:
                return
            self._turn.release()

    def _latency(self):
        """Seconds from starting the player to the first sound reaching the speakers, so the
        mouth opens with the sound and not before it (setting mouth_latency_ms)."""
        try:
            return float((self.cfg or {}).get("mouth_latency_ms", 60)) / 1000
        except (TypeError, ValueError):
            return 0.06

    def prime(self):
        """A reply is coming: wake the output now, while the speech is fetched."""
        if self._output is None:
            return
        try:
            self._output.prime()
        except Exception:
            log.exception("could not open the voice stream ahead of the reply")

    def _cut(self, interruptible):
        return self._killed.is_set() or (interruptible and self.capture.interrupted.is_set())

    def _until(self, at, interruptible=None):
        """Sleeps until the monotonic time `at`. False when a cut came first."""
        while True:
            if interruptible is not None and self._cut(interruptible):
                return False
            remaining = at - self._clock()
            if remaining <= 0:
                return True
            self._sleep(min(remaining, 0.005))

    @staticmethod
    def _caption(track, at):
        if isinstance(track, dict) and track.get("caption"):
            try:
                captions.heard(track["caption"], at)
            except Exception:
                log.exception("the reply card could not follow this line")

    def _play(self, wav_bytes, interruptible, duration, track=None, on_heard=None):
        if self._output is not None:
            try:
                return self._play_out(wav_bytes, interruptible, duration, track, on_heard)
            except playback.Unavailable:
                log.exception("the voice stream failed, playing this clip through pw-play")
        return self._play_spawned(wav_bytes, interruptible, duration, track, on_heard)

    def _play_out(self, wav_bytes, interruptible, duration, track, on_heard):
        """Plays on the stream and follows its clock: the mouth is anchored to the moment the
        first sample is heard, on_heard runs at that moment, and this returns once the last
        sample (or the cut) has been heard."""
        try:
            samples, rate = mouth._pcm(wav_bytes)
            clip = self._output.play(samples, rate)
        except Exception as error:
            raise playback.Unavailable(str(error)) from error
        asked = self._clock()
        while not clip.started.wait(0.02):
            if self._cut(interruptible):
                self._output.cut(clip)
                clip.finished.wait(1.0)
                return "interrupted", 0.0, duration
            if self._clock() - asked > 2.0:
                self._output.close()
                raise playback.Unavailable("the voice stream never asked for audio")
        if clip.heard_at is None:
            return "interrupted", 0.0, duration
        mouth.playing(track, clip.seconds, at=clip.heard_wall)
        self._caption(track, clip.heard_wall)
        state = "done"
        if on_heard is not None and self._until(clip.heard_at, interruptible):
            try:
                on_heard()
            except Exception:
                log.exception("the start of speech hook failed")
        while not clip.finished.wait(0.02):
            if self._clock() > clip.heard_at + clip.seconds + 2.0:
                self._output.close()
                break
            if self._cut(interruptible):
                self._output.cut(clip)
                clip.finished.wait(1.0)
                state = "interrupted"
                break
        if clip.ended_at is not None:
            self._until(clip.ended_at)
        if clip.cut:
            state = "interrupted"
        heard_at = clip.heard_at if clip.heard_at is not None else asked
        return state, max(0.0, (clip.ended_at or self._clock()) - heard_at), duration

    def _play_spawned(self, wav_bytes, interruptible, duration, track=None, on_heard=None):
        with tempfile.NamedTemporaryFile(suffix=".wav", dir="/tmp/opencode", delete=False) as handle:
            handle.write(wav_bytes)
            path = handle.name
        sound = ownsound.GATE.open(expected=duration)
        try:
            proc = self._spawn(path)
            started = self._clock()
            mouth.playing(track, duration, self._latency())
            self._caption(track, time.time() + self._latency())
            if on_heard is not None:
                on_heard()
            # Hold for the clip's full measured length even if the player exits
            # early; the length is the truth about how long he is talking.
            while proc.poll() is None or self._clock() - started < duration:
                if self._cut(interruptible):
                    proc.kill()
                    proc.wait()
                    return "interrupted", self._clock() - started, duration
                self._sleep(0.04)
            return "done", self._clock() - started, duration
        finally:
            ownsound.GATE.close(sound)
            try:
                Path(path).unlink()
            except OSError:
                pass

    def _fetch(self, text, cfg):
        """Text to WAV bytes from the voices of tts.order in turn (hub/voices.py): with the
        default order Fish once a key is set, then Cartesia, then Kokoro when the order names it,
        with Piper always last. A voice out of credits is skipped for OUT_SKIP_S. None when nothing can
        speak."""
        text = scrubbed(text)
        if not saying.calm(text).strip():
            return None
        try:
            wav = self._cloud_wav(text, cfg)
        except (httpx.HTTPError, fishaudio.Error, OSError, ValueError) as error:
            log.warning("the cloud voice failed (%s), the local voice takes this line",
                        getattr(error, "status", None) or type(error).__name__)
            wav = None
        if wav is None and "kokoro" in voices.wanted(cfg.get):
            wav = self._kokoro_wav(str(text), cfg)
            if wav is not None:
                wav.local = True
        if wav is None:
            wav = self._piper_wav(str(text), cfg)
            if wav:
                wav = wav if isinstance(wav, TimedWav) else TimedWav(wav)
                wav.local = True
        return wav

    def _enter_hold(self, cfg):
        """Holds other sound for the reply, by the speech_hold setting. None when off."""
        try:
            from . import speakers

            cfg = cfg or self.cfg
            mode = speakers.speech_mode(cfg)
            if mode == "off":
                return None
            held = speakers.Hold(mode=mode, dim_to=speakers.speech_dim_to(cfg),
                                 gap=speakers.speech_gap(cfg), holder=self._holder)
            return held.__enter__()
        except Exception:
            log.exception("holding other sound failed, speaking anyway")
            return None

    def _speak(self, wavs, interruptible, cfg=None, on_heard=None, on_done=None, pause=None, handed=False):
        """Plays WAV byte strings back to back inside one turn.

        The mic is muted from the first clip to the last, a short pause sits
        between clips, and the turn gap is charged once at the end. Other sound
        is held from the first clip until the last has played, failed or been
        cut off (speakers.SoundHold, setting speech_hold).

        on_heard runs when the first sample of the first clip reaches the speakers, on_done when
        the last one has, before the mouth is cleared. Before each one it waits while a clip plays
        beside the ears (voice/clips.py). handed marks clips handed to the ears, which go first and
        stop at his name (cut_clips).
        """
        state, elapsed, duration = "unspoken", 0.0, 0.0
        held = None
        self._take_turn(handed)
        try:
            self._wait_for_turn()
            self._killed.clear()
            self.lines, self.sent = [], []
            self.short = False
            if handed:
                self._clipping = True
            began = False
            first_line = None
            try:
                for item in wavs:
                    wav, track = item if isinstance(item, tuple) else (item, None)
                    if not wav:
                        continue
                    caption = track.get("caption") if isinstance(track, dict) else None
                    line = str(caption.get("text") or "") if isinstance(caption, dict) else ""
                    if first_line is None and isinstance(track, dict) and track.get("caption"):
                        first_line = track["caption"].get("text")
                    self._wait_for_clips()
                    if self._killed.is_set() or vstate.is_muted() or (handed and self._clips_cut.is_set()):
                        self.short = True
                        break
                    if began:
                        self._sleep(self.pause if pause is None else pause)
                    else:
                        self.capture.begin_playback()
                        self.speaking = True
                        began = True
                        held = self._enter_hold(cfg)
                    clip = _wav_seconds_bytes(wav) or len(wav) / 48000.0
                    if track is None:
                        track = mouth.by_loudness(wav)
                    self.line = line
                    if getattr(wav, "sent", None):
                        self.sent.append({**wav.sent, "at": time.time()})
                    state, took, clip = self._play(wav, interruptible, clip, track, on_heard)
                    self.lines.append((line, state))
                    on_heard = None
                    elapsed += took
                    duration += clip
                    if state == "interrupted":
                        self.short = True
                        break
            finally:
                self.line = ""
                try:
                    captions.over()
                    if captions.bound():
                        captions.finish()
                    elif first_line is not None or not began:
                        captions.unheard(first_line)
                except Exception:
                    log.exception("closing the reply card's captions failed")
                if began and on_done is not None:
                    try:
                        on_done()
                    except Exception:
                        log.exception("the end of speech hook failed")
                if self._output is not None:
                    self._output.release()
                if began:
                    # cleared once the whole reply is over: between its sentences the track
                    # has simply run out, which shows the resting mouth
                    mouth.stopped()
                    self.speaking = False
                    self.capture.end_playback()
                    self._clear_at = self._clock() + self._gap()
                if held is not None:
                    try:
                        held.__exit__(None, None, None)
                    except Exception:
                        log.exception("giving back the sound failed")
        finally:
            self._clipping = False
            self._turn.release()
        return (state, elapsed, duration)

    def say(self, text, cfg, interruptible=True, on_heard=None, on_done=None):
        from . import state as vstate
        if vstate.is_deaf():
            captions.unheard(interrupt.scrub(text))
            return ("unspoken", 0.0, 0.0)
        self.cfg = cfg
        self.prime()
        self._bound.opens = True
        try:
            fetched = self.fetch_face(text, cfg)
        finally:
            self._bound.opens = False
        if fetched is None:
            captions.unheard(interrupt.scrub(text))
            return ("unspoken", 0.0, 0.0)
        return self._speak([fetched], interruptible, cfg, on_heard=on_heard, on_done=on_done)

    @staticmethod
    def _kept(line, persona):
        """The line as he said it before (voice/spoken.py), or None."""
        found = spoken.load(line, persona)
        if found is None:
            return None
        pcm, rate, words = found
        wav = TimedWav(_wav(pcm, rate))
        wav.words = words
        log.info("read from what he said before: %d characters", len(line))
        return wav

    def fetch_face(self, text, cfg, eyes_wait=EYES_WAIT, made_ready=True):
        """(wav, face track) for one line: the speech, with the mouth measured from it and the
        eyes Jev picked for its clauses, or None when the fetch gave nothing. Every reply goes
        through here, so the mouth plays the measured sounds, not just the loudness. A model
        still loading is not waited for; that line follows the loudness. eyes_wait 0 takes the
        eyes only when they are already in, so the first line of a reply never waits on them."""
        made = self._ready.get((self.persona, text)) if made_ready else None
        opens = getattr(self._bound, "opens", False)
        if made is not None and made["done"].wait(READY_WAIT_S) and made["face"] is not None:
            if opens and made["face"][1].get("feelings"):
                self._feels(made["face"][1]["feelings"][0][1])
            return made["face"]
        line = interrupt.scrub(str(text))
        persona = self.persona
        # beside the speech fetch, so the reply does not wait for it
        hers = feelings.spoken(text) if feelings.hers(persona) else None
        if hers:
            felt, looks = feelings.tag_soon(hers, jevfast.ask, self._feels if opens else None), lambda wait: None
        else:
            felt, looks = None, eyes.tag_soon(line)
        wav = self._kept(line, persona) if self.reading else None
        if wav is None:
            with self.speaking_for(persona):
                wav = self._fetch(text, self.voiced(cfg))
            if not wav:
                return None
            spoken.keep_soon(line, persona, wav)
        wait = 0.0 if self._killed.is_set() else eyes_wait
        face = dict(mouth.face_for(line, wav, looks(wait), load=False))
        words, source = captions.timings(line, mouth.seconds(wav), face.get("starts"), getattr(wav, "words", None))
        face["caption"] = {"text": line, "words": words, "source": source, **self._acted(text, wav)}
        if felt is not None:
            face["feelings"] = feelings.timed(hers, felt(wait), words)
        return wav, face

    def _feels(self, feeling):
        """Milim's face is in the feeling of her first sentence before its sound starts."""
        if self.on_feeling is not None:
            self.on_feeling(feeling)

    @staticmethod
    def _acted(text, wav):
        """For the reply card's expressive text: which voice says the line, and the cues it was sent."""
        sent = getattr(wav, "sent", None)
        if not sent:
            return {}
        line = scrubbed(text)
        written = cues.placed(line, sent["text"])
        dropped = cues.has(cues.expressive(line)) and not cues.has(sent["text"])
        return {"voice": {"engine": sent["engine"], "model": sent["model"], "dropped": dropped},
                **({"cues": written} if written else {})}

    def play_wav(self, wav, interruptible=False, on_heard=None):
        """Plays audio already in hand, such as a cached acknowledgement."""
        from . import state as vstate
        if vstate.is_deaf() or not wav:
            return ("unspoken", 0.0, 0.0)
        return self._speak([wav], interruptible, on_heard=on_heard)

    def play_clips(self, wavs, pause=CLIP_PAUSE_S):
        """Plays clips handed to the ears (voice samples, sounds) back to back as one utterance, in
        line with his replies: a reply asked for meanwhile waits until the last clip is over, and
        the clips wait for a reply already playing. His name cuts them off."""
        from . import state as vstate
        wavs = [wav for wav in wavs if wav]
        if vstate.is_deaf() or not wavs:
            return ("unspoken", 0.0, 0.0)
        with self._clips:
            self._clips_queued += 1
        try:
            return self._speak(wavs, True, pause=pause, handed=True)
        finally:
            with self._clips:
                self._clips_queued -= 1
                if not self._clips_queued:
                    self._clips_cut.clear()
                self._clips.notify_all()

    def say_stream(self, parts, cfg, interruptible=False, on_heard=None, on_done=None, cancel=None, on_ready=None):
        """Speaks lines as they arrive from parts, an iterable that may still be waiting on the
        next one, all in one turn.

        Fetching runs one line ahead of playback on its own thread: the next line is fetched
        while the current one plays, so its audio is in hand when the current one ends. A part may
        be (text, cue): cue() runs the moment that line starts playing, to show what it talks about. The first line does not wait for its eyes. on_ready
        runs once the first line's audio is in; cancel, an Event, stops the fetching and drops
        every line that has not started playing. Every line is in the voice set when it began.
        """
        from . import state as vstate
        if vstate.is_deaf():
            for _ in parts:
                pass
            captions.unheard()
            return ("unspoken", 0.0, 0.0)
        self.cfg = cfg
        self.prime()
        ready = queue.Queue(maxsize=1)
        stop, finished = threading.Event(), threading.Event()
        who = self.persona

        def halted():
            return stop.is_set() or (cancel is not None and cancel.is_set())

        def fetch_ahead():
            first, lines, over = True, iter(parts), object()
            try:
                while not halted() and (part := next(lines, over)) is not over:
                    if halted():
                        break
                    text, cue = part if isinstance(part, tuple) else (part, None)
                    # Measured here, ahead of playback, while the previous line plays.
                    self._bound.opens = first
                    try:
                        with self.speaking_for(who):
                            fetched = self.fetch_face(text, cfg, eyes_wait=0.0 if first else EYES_WAIT)
                    except Exception:
                        log.exception("a line of a reply could not be made")
                        fetched = None
                    if fetched is None:
                        if re.search(r"\w", scrubbed(text)):
                            log.warning("no voice could say a line of a reply, %d characters", len(str(text)))
                            self.missed.append(str(text))
                        continue
                    if first and on_ready is not None:
                        on_ready()
                    first = False
                    while not halted():
                        try:
                            ready.put((fetched, cue), timeout=0.05)
                            break
                        except queue.Full:
                            continue
                    # One line ahead, no more: the next is fetched once this one starts playing,
                    # so a cut wastes at most one fetch.
                    while not halted() and not ready.empty():
                        stop.wait(0.02)
            except Exception:
                log.exception("streamed fetch failed")
            finally:
                finished.set()

        threading.Thread(target=fetch_ahead, daemon=True, name="fetch-ahead").start()

        def wavs():
            while not (cancel is not None and cancel.is_set()):
                try:
                    item = ready.get(timeout=0.05)
                except queue.Empty:
                    if finished.is_set() and ready.empty():
                        return
                    continue
                if cancel is not None and cancel.is_set():
                    return
                item, cue = item
                if cue is not None:
                    try:
                        cue()
                    except Exception:
                        log.exception("a line's cue failed")
                yield item

        try:
            return self._speak(wavs(), interruptible, cfg, on_heard=on_heard, on_done=on_done)
        finally:
            stop.set()
