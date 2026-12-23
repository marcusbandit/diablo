import contextlib
import functools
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

from . import captions, clips, growing, hubclient, interrupt, jevfast, kokoro, mouth, ownsound, platform, playback, spoken, tls
from . import state as vstate
from hub import cues, feelings, fishaudio, personas, pronunciation, saying, sentences, slots, speechjoin, voices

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
# Longer than Fish is tried again (fishaudio.BUSY_S), so a line already being tried is not begun anew.
READY_WAIT_S = 8.0

# Jev reads the feelings while the speech is fetched and is usually back first (about 0.3 s against
# 0.5 s). Once the audio is in, he waits at most this much longer, then speaks with a plain face.
EYES_WAIT = 0.3

CLIP_PAUSE_S = 0.6
HOLD_MOST_S = 8.0


class TimedWav(bytes):
    """WAV bytes with the speech service's word timestamps riding along: `words` is
    [(word, start, end)] in seconds from the clip start, or None. `sent` is what the voice was sent,
    {"text", "engine", "model"}, for the record on the reply (hub/voiced.py)."""

    words = None
    model = None
    local = False
    standin = False
    sent = None

    @property
    def engine(self):
        return (self.sent or {}).get("engine")

    def by(self, engine, model, text):
        self.sent = {"text": text, "engine": engine, "model": model}
        return self

    def tight(self):
        """The same clip without the silence around it (growing.without_silence), itself when it cannot be read."""
        try:
            with wave.open(io.BytesIO(self)) as handle:
                rate, channels, width = handle.getframerate(), handle.getnchannels(), handle.getsampwidth()
                if channels != 1 or width != 2:
                    return self
                pcm = handle.readframes(handle.getnframes())
        except (OSError, EOFError, ValueError, wave.Error):
            return self
        cut, words = growing.without_silence(pcm, rate, self.words)
        if len(cut) == len(pcm):
            return self
        out = TimedWav(_wav(cut, rate))
        out.__dict__.update(self.__dict__)
        out.words = words
        return out


def scrubbed(text):
    """A line without what a voice would read out wrongly, its cues in place."""
    if isinstance(text, cues.Line):
        return cues.Line(interrupt.scrub(str(text)), cues.between(text.expressive, interrupt.tidy))
    return interrupt.scrub(text)


_wav = growing.as_wav


cartesia_events = speechjoin.cartesia_events

CARTESIA_RATE = speechjoin.RATE
OUT_SKIP_S = 600
# Cartesia's plan renews once a month, so one out of credit is left alone this long.
CARTESIA_OUT_S = 6 * 3600
# A Fish that stayed full or broken through its retries is left alone this long, so the next parts of
# the same answer do not go back to it.
DOWN_SKIP_S = 60
_out = {"until": 0.0}
_fish_out = {"until": 0.0}
_SKIPPED = {"fish": _fish_out, "cartesia": _out}


def skipped(name):
    """Whether a cloud voice is left alone for now."""
    return name in _SKIPPED and time.monotonic() < _SKIPPED[name]["until"]


class Reply:
    """What one reply is said in, from its first piece to its last: the voice of tts.order that said the
    last piece, and the Fish voice the hub named for it. turn is the turn it belongs to (Speaker.settle),
    None once named is settled."""

    def __init__(self, named=None):
        self.voice = None
        self.named = named
        self.turn = None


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
    return platform.standing().audio.play_file(path)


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
        # Called with the feeling a reply starts on and whose it is, as soon as it is known (ears.show_feeling).
        self.on_feeling = None
        # The Fish voice and pace the hub last named for each persona (hub/parts/voices/voicebook.py), which beat
        # the settings copy: a voice picked for a reply is said in on that very reply.
        self.voices = {}
        self._once = set()
        # How many turns each persona has begun, so a voice named for a newer one leaves a reply being said alone.
        self._turns = dict.fromkeys(personas.PERSONAS, 0)
        # Set while a message is read aloud: "whole" when he said every line of it before, else "part".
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

    @contextlib.contextmanager
    def _with(self, **values):
        """Sets what this thread makes lines with (reply, turn) for a while."""
        before = {name: getattr(self._bound, name, None) for name in values}
        self._bound.__dict__.update(values)
        try:
            yield
        finally:
            self._bound.__dict__.update(before)

    def in_advance(self, turn=None):
        """Everything this thread makes meanwhile is for later: it lets spoken lines go first at Fish
        (hub/slots.py) and is made in the voice in front or not at all."""
        return self._with(turn=turn or slots.Turn(ahead=True))

    def _reply(self):
        return getattr(self._bound, "reply", None)

    def may_grow(self):
        """What this thread makes meanwhile is played next, so it may be handed out while it is still being made."""
        return self._with(grows=True)

    def _may_grow(self, cfg):
        """Whether the line at hand may be played while it is still being made (voice/growing.py)."""
        return bool(getattr(self._bound, "grows", False) and getattr(self._output, "grows", False) and growing.on(cfg))

    def _is_ahead(self):
        turn = getattr(self._bound, "turn", None)
        return turn is not None and turn.ahead

    def _held(self):
        """The voice the reply at hand is already in, or None."""
        reply = self._reply()
        return reply.voice if reply is not None else None

    def _took(self, wav, name=None):
        """The reply at hand goes on in the voice that said this piece."""
        reply, name = self._reply(), name or getattr(wav, "engine", None)
        if reply is None or not name:
            return
        if reply.voice and reply.voice != name:
            log.warning("%s failed in the middle of a reply, %s says the rest of it", reply.voice, name)
        reply.voice = name

    def _fits(self, wav, cfg):
        """Whether a line made ahead is in the voice this reply is in, or would begin in now."""
        engine = getattr(wav, "engine", None)
        if engine is None:
            return True
        wanted = self._held() or next((name for name in voices.order(cfg.get) if not skipped(name)), None)
        return engine == wanted or (not self._held() and engine in voices.LOCAL and wanted in voices.LOCAL)

    def _fallen(self, cfg):
        """Whether the reading at hand is not in the voice in front, so nothing kept in that one fits it: it
        left that voice, or a line still has to be made while that voice is left alone."""
        front = voices.order(cfg.get)[:1]
        if self._held() is not None:
            return self._held() not in front
        return self.reading != "whole" and any(skipped(name) for name in front)

    @staticmethod
    def _named(spec):
        voice = str(spec.get("id") or "").strip()
        return {"fish.voice_id": voice, **({"fish.speed": str(spec["speed"])} if spec.get("speed") else {})} if voice else {}

    def use_voice(self, spec):
        persona = personas.valid(spec.get("persona"))
        voice = str(spec.get("id") or "").strip()
        if persona and voice:
            self.voices[persona] = self._named(spec)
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
            self._turns[who] = self._turns.get(who, 0) + 1
            self.voices.pop(who, None)
            self._once.discard(who)

    def follow_on(self):
        """He has spoken since the last line, so the next one needs no pause before it."""
        self._clear_at = 0.0

    def _ready_key(self, line, cfg):
        return self._key_of(line, self.voiced(cfg))

    def _key_of(self, line, voiced):
        return self.persona, line, voiced.get("fish.voice_id"), voiced.get("tts_voice_id")

    def make_ahead(self, line, cfg, spec=None):
        """Makes the audio of the first line of an answer that may never be said (voice/headstart.py): fetch_face()
        finds it by its words, as it does the lines of keep_ready(). spec, the voice the hub picked for it,
        is used without being taken as the persona's. Gives what let_go() takes."""
        named = self._named(spec or {})
        voiced = {**personas.voiced(cfg or {}, self.persona), **named}
        key = self._key_of(line, voiced)
        made = self._make_ready(line, cfg, grows=True, named=named)
        made["ahead"] = str(line)
        self._ready = {**{other: kept for other, kept in self._ready.items() if not kept.get("ahead")}, key: made}
        self.prime()
        return key, made

    def ready_start(self, words):
        """[the line made ahead, the rest] when words begins with one of make_ahead()'s, or None: an answer that is
        all in is said from that line on instead of being made anew in one piece."""
        lines = [made["ahead"] for (who, *_), made in self._ready.items() if made.get("ahead") and who == self.persona]
        for ahead in lines:
            wanted, parts = sentences.key(ahead), sentences.split(words)
            for count in range(1, len(parts) + 1):
                if sentences.key(" ".join(str(part) for part in parts[:count])) == wanted:
                    rest = parts[count:]
                    return [ahead, *([cues.join(rest)] if rest else [])]
        return None

    def let_go(self, ahead):
        """A line of make_ahead() is not going to be said."""
        key, made = ahead
        if self._ready.get(key) is made:
            self._ready = {other: kept for other, kept in self._ready.items() if other != key}
        fishaudio.PLACES.drop(made["turn"])

    def keep_ready(self, lines, cfg):
        """Makes the audio of lines likely to be said next, on threads of their own, so saying one of them
        starts at once. Only the newest set is kept; what is left of an older one is not asked for any more."""
        ready, before = {}, self._ready
        for line in lines:
            key = self._ready_key(line, cfg)
            made = ready.get(key) or before.get(key)
            if made is None or (made["done"].is_set() and made["face"] is None):
                made = self._make_ready(line, cfg)
            ready[key] = made
        self._ready = ready
        for key, made in before.items():
            if ready.get(key) is not made:
                fishaudio.PLACES.drop(made["turn"])

    def keep_recording(self, line, fetch, cfg):
        """Has a line said by a recording, the wav fetch() gives, instead of the voice: it goes beside the lines of keep_ready()
        and is gone with them. The voice says the line itself when there is no recording."""
        made = {"done": threading.Event(), "face": None, "turn": slots.Turn(ahead=True)}

        def get():
            try:
                found = fetch()
                if found:
                    face = dict(mouth.face_for(line, found, load=False))
                    face["caption"] = {"text": line, **captions.timed(line, mouth.seconds(found), face.get("pieces"))}
                    face["feelings"] = []
                    made["face"] = TimedWav(found), face
            except Exception:
                log.exception("could not take a recording for a line")
            finally:
                made["done"].set()

        self._ready = {**self._ready, self._ready_key(line, cfg): made}
        threading.Thread(target=get, daemon=True, name="recording").start()

    def _make_ready(self, line, cfg, grows=False, named=None):
        made, who = {"done": threading.Event(), "face": None, "turn": slots.Turn(ahead=True)}, self.persona
        named = dict(self.voices.get(who, {}) if named is None else named)

        def make():
            reply = Reply(named)
            try:
                with self.speaking_for(who), self._with(reply=reply, grows=grows), self.in_advance(made["turn"]):
                    made["face"] = self.fetch_face(line, cfg, made_ready=False)
            except slots.Dropped:
                pass
            except Exception:
                log.exception("could not make a line ahead of time")
            finally:
                made["done"].set()

        threading.Thread(target=make, daemon=True, name="ready").start()
        return made

    def voiced(self, cfg):
        """The settings narrowed to the speaking persona, with the voice the hub named for her. A reply takes a
        voice picked for its own turn, and keeps it when a newer turn begins while it is said."""
        named, turn, reply = self.voices.get(self.persona, {}), self._turns.get(self.persona, 0), self._reply()
        if reply is not None:
            if reply.named is None:
                reply.turn = turn
            if reply.turn == turn:
                reply.named = dict(named)
            named = reply.named
        return {**personas.voiced(cfg or {}, self.persona), **named}

    def stop_now(self):
        """Kills whatever is playing this instant, or ends a wait for a clip beside the ears.
        Nothing happens when he is silent."""
        if self.speaking or self._waiting:
            self._killed.set()
            return True
        return False

    def hush(self):
        """Goes quiet at once and keeps the place, so he can go on from the word he stopped on or be cut there.
        False when nothing he plays can be held."""
        return bool(self.speaking and self._output is not None and self._output.hold())

    def go_on(self):
        """Goes on after hush(), from the start of the word he went quiet on."""
        if self._output is not None:
            self._output.go_on(playback.Clip.word_start)

    def _holding(self, since=None):
        """Whether he is quiet in a hold. One nobody has ended HOLD_MOST_S after since ends here."""
        if not getattr(self._output, "held", False):
            return False
        if since is not None and self._clock() - since > HOLD_MOST_S:
            log.warning("the voice was held for %.0f s and nobody let it go on", HOLD_MOST_S)
            self.go_on()
        return True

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
        A voice that fails hands the line, and the rest of its reply, to the next; the last one's failure is
        raised. A reply never goes back up the order, and a line made ahead is only tried in the first."""
        held = self._held()
        names = voices.order(cfg.get, local=False)
        if held in voices.LOCAL:
            return None
        names = [name for name in names[names.index(held) if held in names else 0:] if not skipped(name)]
        if self._is_ahead():
            names = names[:1]
        for index, name in enumerate(names):
            try:
                wav = self._cloud_one(name, text, cfg)
            except (httpx.HTTPError, fishaudio.Error, OSError, ValueError) as error:
                if name == "fish" and fishaudio.down(error) and not self._is_ahead():
                    _fish_out["until"] = max(_fish_out["until"], time.monotonic() + DOWN_SKIP_S)
                if index == len(names) - 1:
                    raise
                log.warning("%s could not say the line (%s), the next voice takes it", name,
                            getattr(error, "status", None) or type(error).__name__)
                continue
            if wav is not None:
                self._took(wav, name)
                return wav
        return None

    def _cloud_one(self, name, text, cfg):
        if name == "fish":
            if skipped(name):
                return None
            return self._fish(text, cfg)
        if name == "cartesia":
            if skipped(name):
                return None
            return self._cartesia(str(text), cfg)
        if name == "openai":
            said = saying.for_speech(str(text))
            response = httpx.post(
                "https://api.openai.com/v1/audio/speech",
                headers={"Authorization": f"Bearer {cfg.get('tts_api_key', '')}"},
                json={"model": "tts-1", "input": said, "voice": "onyx", "response_format": "wav"},
                timeout=60,
                verify=tls.context(),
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
                                  timeout=60, verify=tls.context()) as response:
                    try:
                        response.raise_for_status()
                    except httpx.HTTPStatusError as error:
                        if refused_for_credits(error):
                            refused.append(language)
                            error.credits = True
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
                _out["until"] = time.monotonic() + CARTESIA_OUT_S
                log.warning("cartesia is out of credit, not asked again for %d hours", CARTESIA_OUT_S // 3600)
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
        turn = getattr(self._bound, "turn", None)

        def make(on_audio=None):
            try:
                pcm, words = fishaudio.speak(transcript, api_key, voice, base,
                                             rate if base.startswith("en") else 1.0, lag, name, stats=stats,
                                             volume=loud, turn=turn,
                                             **({"on_audio": on_audio} if on_audio is not None else {}))
            except fishaudio.Error as error:
                if error.credits:
                    _fish_out["until"] = time.monotonic() + OUT_SKIP_S
                hubclient.report_usage(cfg, "fish", name, "bytes", fishaudio.bytes_of(transcript), "desk", ok=False,
                                       failure="credits" if error.credits else "")
                raise
            used, said = stats.get("model") or name, stats.get("text") or transcript
            hubclient.report_usage(cfg, "fish", used, "bytes", fishaudio.bytes_of(said), "desk", ok=True)
            waited, tries = stats.get("waited_s") or 0, stats.get("tries") or 1
            log.info("fish (%s) said %d bytes in one request, first audio %.0f ms, whole line %.0f ms%s%s", used,
                     fishaudio.bytes_of(said), (stats.get("first_audio_s") or 0) * 1000,
                     (stats.get("total_s") or 0) * 1000, f", waited {waited * 1000:.0f} ms" if waited >= 0.01 else "",
                     f", {tries} tries" if tries > 1 else "")
            wav = TimedWav(_wav(pcm, speechjoin.RATE)).by("fish", used, said)
            wav.words = words
            wav.model = used
            return wav

        if not self._may_grow(cfg):
            return make()
        return self._grown(text, cfg, make, stats, turn)

    def _grown(self, text, cfg, make, stats, turn):
        """The line as soon as growing.START_S of it is in, filled by a thread of its own; the whole line when
        that was as quick, and the failure when nothing came."""
        line, who, reply = growing.Growing(speechjoin.RATE), self.persona, self._reply()
        all_in = []

        def heard(pcm, words):
            if line.sent is None:
                line.model = stats.get("model")
                line.sent = {"text": stats.get("text") or str(text), "engine": "fish", "model": line.model}
            line.add(pcm, words)

        def done(wav, pcm, words):
            cut, words = growing.without_silence(pcm, line.rate, words, head=False)
            whole = TimedWav(_wav(cut, line.rate))
            whole.__dict__.update(wav.__dict__)
            whole.words = words
            line.finish(whole, cut)

        def fill():
            try:
                made()
            except Exception as error:
                log.exception("a line still being made broke")
                if not line.ready.is_set():
                    line.failed(error)
            finally:
                if not line.over.is_set():
                    # What waits for the whole line waits for ever otherwise.
                    if not all_in and str(text) not in self.missed:
                        self.missed.append(str(text))
                    whole = self._part(line, _wav(line.pcm, line.rate))
                    whole.words = line.words
                    line.finish(whole, line.pcm)

        def made():
            try:
                wav = make(heard)
            except Exception as error:
                if not line.ready.is_set():
                    line.failed(error)
                    return
                log.warning("a line broke off after %.1f s of it (%s), it is made once more", line.seconds,
                            getattr(error, "status", None) or type(error).__name__)
                self._mend(line, text, cfg, who, reply, turn, done)
                return
            all_in.append(True)
            done(wav, mouth.pcm_of(wav)[0], wav.words)

        threading.Thread(target=fill, daemon=True, name="growing").start()
        line.ready.wait()
        if line.error is not None:
            raise line.error
        return line.whole if line.whole is not None else line

    def _mend(self, line, text, cfg, who, reply, turn, done):
        """A line that broke off goes on from another take of it, from the first word that was not all there."""
        again = None
        try:
            with self.speaking_for(who), self._with(reply=reply, turn=turn, grows=False):
                again = self._fetch(text, cfg)
        except Exception:
            log.exception("the rest of a line could not be made")
        part = self._part(line)
        if not again:
            self.missed.append(str(text))
            done(part, line.pcm, line.words)
            return
        pcm, rate = mouth.pcm_of(again)
        if rate != line.rate:
            pcm = mouth.at_rate(pcm, rate, line.rate)
        pcm, words = growing.rest_of(line.pcm, line.words, line.played(), pcm, getattr(again, "words", None), line.rate)
        done(part, pcm, words)

    def _part(self, line, sound=b""):
        part = TimedWav(sound).by("fish", line.model, (line.sent or {}).get("text"))
        part.model = line.model
        return part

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

    @staticmethod
    def _quiet(at):
        """The mouth rests and the card stops on the word he went quiet on."""
        try:
            mouth.stopped()
            captions.held(at)
        except Exception:
            log.exception("the face could not go quiet with him")

    @staticmethod
    def _word_starts(clip, track):
        caption = track.get("caption") if isinstance(track, dict) else None
        if caption:
            clip.starts = [each[-2] for each in caption.get("parts") or caption.get("words") or []]

    @staticmethod
    def _more_known(track, clip, quiet):
        """The mouth and the card take what is known now of a line that is still being made."""
        try:
            if not quiet:
                mouth.playing(track, clip.seconds, at=clip.heard_wall)
            captions.retimed(track.get("caption"))
        except Exception:
            log.exception("the face could not follow a line still being made")

    @staticmethod
    def _again(track, seconds, at):
        try:
            mouth.playing(track, seconds, at=at)
            captions.went_on(at)
        except Exception:
            log.exception("the face could not go on with him")

    def _play(self, wav_bytes, interruptible, duration, track=None, on_heard=None):
        if self._output is not None:
            try:
                return self._play_out(wav_bytes, interruptible, duration, track, on_heard)
            except playback.Unavailable:
                log.exception("the voice stream failed, playing this clip through pw-play")
        if isinstance(wav_bytes, growing.Growing):
            wav_bytes.over.wait(HOLD_MOST_S)
            wav_bytes, track = wav_bytes.whole or TimedWav(_wav(wav_bytes.pcm, wav_bytes.rate)), wav_bytes.face or track
            duration = _wav_seconds_bytes(wav_bytes)
        return self._play_spawned(wav_bytes, interruptible, duration, track, on_heard)

    def _play_out(self, wav_bytes, interruptible, duration, track, on_heard):
        """Plays on the stream and follows its clock: the mouth is anchored to the moment the
        first sample is heard, on_heard runs at that moment, and this returns once the last
        sample (or the cut) has been heard."""
        grows = isinstance(wav_bytes, growing.Growing)
        try:
            if grows:
                version, track = wav_bytes.version, wav_bytes.face or track
                clip = wav_bytes.play(self._output)
            else:
                clip = self._output.play(*mouth._pcm(wav_bytes))
        except Exception as error:
            raise playback.Unavailable(str(error)) from error
        self._word_starts(clip, track)
        asked = moved = self._clock()
        while not clip.started.wait(0.02):
            if self._cut(interruptible):
                self._output.cut(clip)
                clip.finished.wait(1.0)
                return "interrupted", 0.0, duration
            if self._holding(since=asked):
                moved = self._clock()
            elif self._clock() - moved > 2.0:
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
        quiet, since, moved = False, None, clip.heard_at
        while not clip.finished.wait(0.02):
            held_at = clip.held_wall
            if held_at is not None:
                if not quiet:
                    quiet = True
                    self._quiet(held_at)
            elif quiet:
                quiet = False
                self._again(track, clip.seconds, clip.heard_wall)
            if grows and wav_bytes.version != version:
                version, track = wav_bytes.version, wav_bytes.face
                self._word_starts(clip, track)
                self._more_known(track, clip, quiet)
            if clip.growing:
                moved = self._clock()
            if self._holding(since):
                moved = self._clock()
                since = moved if since is None else since
            else:
                since = None
            if since is None and self._clock() > max(clip.heard_at + clip.seconds, moved) + 2.0:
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
        if grows:
            duration = clip.seconds
            if clip.dries:
                log.warning("a line ran dry %d times while it was made", clip.dries)
        heard_at = clip.heard_at if clip.heard_at is not None else asked
        return state, max(0.0, (clip.ended_at or self._clock()) - heard_at), duration

    def _play_spawned(self, wav_bytes, interruptible, duration, track=None, on_heard=None):
        with tempfile.NamedTemporaryFile(suffix=".wav", dir="/tmp/opencode", delete=False) as handle:
            handle.write(wav_bytes)
            path = handle.name
        sound = ownsound.GATE.open(expected=duration)
        try:
            try:
                proc = self._spawn(path)
            except platform.Unsupported as error:
                log.warning("the line was not played: %s", error)
                return "done", 0.0, duration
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
        with Piper always last. A voice out of credits is skipped for a while. None when nothing can
        speak, or when a line made ahead could not be said in the voice in front."""
        text = scrubbed(text)
        if not saying.calm(text).strip():
            return None
        try:
            wav = self._cloud_wav(text, cfg)
        except (httpx.HTTPError, fishaudio.Error, OSError, ValueError) as error:
            if self._is_ahead():
                log.info("a line was not made ahead (%s)", getattr(error, "status", None) or type(error).__name__)
                return None
            log.warning("the cloud voice failed (%s), the local voice takes this line",
                        getattr(error, "status", None) or type(error).__name__)
            wav = None
        if wav is None and "kokoro" in voices.wanted(cfg.get) and self._held() != "piper":
            wav = self._kokoro_wav(str(text), cfg)
            if wav is not None:
                wav.local = True
                self._took(wav, "kokoro")
        if wav is None:
            wav = self._piper_wav(str(text), cfg)
            if wav:
                wav = wav if isinstance(wav, TimedWav) else TimedWav(wav)
                wav.local = True
                self._took(wav, "piper")
        if isinstance(wav, (TimedWav, growing.Growing)) and wav.engine:
            wav.standin = wav.engine not in voices.order(cfg.get)[:1]
        if wav is None and self._held() in voices.LOCAL:
            # The local voice that took the reply over is gone too, so the cloud ones get another chance.
            self._reply().voice = None
            return self._fetch(text, cfg)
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

    def _hold_soon(self, cfg):
        """_enter_hold() on a thread of its own: call what it returns for the hold once it is in."""
        got, done = [], threading.Event()

        def take():
            try:
                got.append(self._enter_hold(cfg))
            finally:
                done.set()

        threading.Thread(target=take, daemon=True, name="hold").start()

        def held():
            done.wait()
            return got[0] if got else None

        return held

    def _speak(self, wavs, interruptible, cfg=None, on_heard=None, on_done=None, pause=None, handed=False, soon=False):
        """Plays WAV byte strings back to back inside one turn.

        The mic is muted from the first clip to the last, a short pause sits
        between clips, and the turn gap is charged once at the end. Other sound
        is held from the first clip until the last has played, failed or been
        cut off (speakers.SoundHold, setting speech_hold).

        on_heard runs when the first sample of the first clip reaches the speakers, on_done when
        the last one has, before the mouth is cleared. Before each one it waits while a clip plays
        beside the ears (voice/clips.py). handed marks clips handed to the ears, which go first and
        stop at his name (cut_clips). soon says the first line is still being made: the other sound is held
        meanwhile, so the line does not wait for that once it is there.
        """
        state, elapsed, duration = "unspoken", 0.0, 0.0
        held = holding = None
        self._take_turn(handed)
        try:
            self._wait_for_turn()
            if self._holding():
                self.go_on()
            self._killed.clear()
            self.lines, self.sent = [], []
            self.short = False
            if handed:
                self._clipping = True
            began = False
            first_line = None
            if soon and not vstate.is_muted():
                holding = self._hold_soon(cfg)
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
                        if holding is None:
                            held = self._enter_hold(cfg)
                    clip = wav.seconds if isinstance(wav, growing.Growing) else _wav_seconds_bytes(wav) or len(wav) / 48000.0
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
                if began:
                    self.speaking = False
                if self._output is not None:
                    self._output.release()
                if began:
                    # cleared once the whole reply is over: between its sentences the track
                    # has simply run out, which shows the resting mouth
                    mouth.stopped()
                    self.capture.end_playback()
                    self._clear_at = self._clock() + self._gap()
                if holding is not None:
                    held = holding()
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
        with self._with(opens=True, grows=True):
            fetched = self.fetch_face(text, cfg)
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
        feeling Jev read in each sentence, or None when the fetch gave nothing. Every reply goes
        through here, so the mouth plays the measured sounds, not just the loudness. A model
        still loading is not waited for; that line follows the loudness. eyes_wait 0 takes the
        feelings only when they are already in, so the first line of a reply never waits on them."""
        made = self._ready.get(self._ready_key(text, cfg)) if made_ready else None
        opens = getattr(self._bound, "opens", False)
        if made is not None:
            fishaudio.PLACES.hurry(made["turn"])
        if made is not None and made["done"].wait(READY_WAIT_S) and made["face"] is not None \
                and self._fits(made["face"][0], cfg):
            self._took(made["face"][0])
            if opens and made["face"][1].get("feelings"):
                self._feels(self.persona, made["face"][1]["feelings"][0][1])
            return made["face"]
        line = interrupt.scrub(str(text))
        persona = self.persona
        # beside the speech fetch, so the reply does not wait for it
        said = feelings.spoken(text)
        felt = feelings.tag_soon(said, jevfast.ask, functools.partial(self._feels, persona) if opens else None, persona=persona)
        wav = self._kept(line, persona) if self.reading and not self._fallen(cfg) else None
        if wav is None:
            with self.speaking_for(persona):
                wav = self._fetch(text, self.voiced(cfg))
            if not wav:
                return None
            if isinstance(wav, growing.Growing):
                wav.follow(lambda now: self._face_so_far(text, line, now, said, felt),
                           then=lambda whole: spoken.keep_soon(line, persona, whole))
                return wav, wav.face
            wav = wav.tight() if isinstance(wav, TimedWav) else wav
            spoken.keep_soon(line, persona, wav)
        else:
            wav = wav.tight()
        return wav, self._face(text, line, wav, said, felt(0.0 if self._killed.is_set() else eyes_wait))

    def _face(self, text, line, wav, said, felt):
        face = dict(mouth.face_for(line, wav, load=False))
        times = captions.timed(line, mouth.seconds(wav), face.get("pieces"), getattr(wav, "words", None))
        return self._captioned(face, text, line, wav, times, said, felt)

    def _face_so_far(self, text, line, wav, said, felt):
        """The face track of a line still being made, from what there is of it; the measured one once it is whole."""
        if wav.whole is not None:
            return self._face(text, line, wav.whole, said, felt(0.0))
        length = captions.expected(line, wav.seconds, wav.words)
        face = mouth.rough(line, _wav(wav.pcm, wav.rate), length)
        return self._captioned(face, text, line, wav, captions.timed(line, length, None, wav.words, part=True), said, felt(0.0))

    def _captioned(self, face, text, line, wav, times, said, felt):
        face["caption"] = {"text": line, **times, **self._acted(text, wav)}
        face["feelings"] = feelings.timed(said, felt, times["words"])
        return face

    def _feels(self, persona, feeling):
        """The face is in the feeling of the first sentence before its sound starts."""
        if self.on_feeling is not None:
            self.on_feeling(feeling, persona)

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
        be (text, cue): cue() runs the moment that line starts playing, to show what it talks about. The first line does not wait for its feelings. on_ready
        runs once the first line's audio is in; cancel, an Event, stops the fetching and drops
        every line that has not started playing. Every line is in the voice set when it began; should that one
        fail for good, the next voice of the order says the rest (Reply).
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
        who, reply = self.persona, Reply()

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
                        with self.speaking_for(who), self._with(reply=reply, grows=first):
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
            return self._speak(wavs(), interruptible, cfg, on_heard=on_heard, on_done=on_done, soon=True)
        finally:
            stop.set()
