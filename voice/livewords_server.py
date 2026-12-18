"""Writes speech down while it is still being said, for the words that show in the chat as he talks.

    python -m voice.livewords_server [MODEL_DIR]

A streaming transducer (NVIDIA Nemotron 3.5 ASR, 0.6B, int8, through sherpa-onnx) kept loaded on the
CPU, apart from the ears and away from the GPU, so the full transcription never waits for it. It
listens on a Unix socket only this user can open. One connection is one utterance: a line of JSON,
{"language": "auto"}, then 16 kHz mono s16le audio; a line of JSON, {"text": "..."}, comes back each time
the words change. Nothing is written to disk or logged.

Everything he has said so far is also read again and again as a whole (Rereader, voice/whole.py), by the Whisper of
diablo-stt on the GPU, which knows what a word meant once it has heard the rest. From its first reading on that is
what shows, each line with "revise": true, settled so that only what two readings agree on rewrites an
earlier word (livewords.settled). "said" in the request, in coach mode, is what he heard last. The readers below are what
shows until then, and whenever that service is away or the GPU is full.

In coach mode ({"language": "coach"}) he mixes Japanese into English, which the transducer cannot
write: it picks one language for the whole utterance. There SenseVoice small (int8, CPU) reads the
utterance phrase by phrase, cut at his pauses, so every phrase gets its own language. The words of the
phrase he is still saying may change, so those lines carry "revise": true and replace what was shown.
Without that model coach mode is read like any other utterance, in the language "without_coach" names
when it does.

Where a Japanese answer was asked for ({"language": "japanese"}) SenseVoice is told the speech is
Japanese. With "whole": true the clip is read once, after the sender stops writing, and one line comes
back, its text empty when there is no speech in it. That is the reading the answer is judged by
(voice/stt.py); without the model the connection closes with no line. A second reader trained on Japanese alone, a
ReazonSpeech zipformer (int8, CPU), goes over the same clip: "second" is what it hears, and "told" what it
hears when it leans to the words of "expect". It knows short words that SenseVoice writes as noise."""

import asyncio
import copy
import json
import logging
import os
import re
import sys
import tempfile
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from hub import japanesefirst
from voice import config, livewords, whole

log = logging.getLogger("livewords")
THREADS = int(os.environ.get("DIABLO_LIVEWORDS_THREADS", "2"))
IDLE = float(os.environ.get("DIABLO_LIVEWORDS_IDLE", "300"))
REAP_EVERY = 10.0
LANGUAGES = ("en", "ja", "auto")
READ_BYTES = 2560
MAX_OPEN = 4
CHUNK = 512
SPEECH = 0.5
STEP_S = 0.4
PAUSE_S = 0.35
LONG_S = 8.0
LONG_PAUSE_S = 0.15
MAX_PHRASE_S = 12.0
PAD_S = 0.3
LEAN = 2.0
PATHS = 8
SPOKEN = ("en", "ja")
REREAD_S = 0.6
REREAD_QUIET_S = 0.3
REST = 3.0
REST_MOST_S = 1.5
FIRST_S = 0.7
SECTION_S = 16.0
SECTION_MOST_S = 27.0
HELD_S = 1.8
STALE_S = 5.0
JAPANESE = "\u3000-\u30ff\u3400-\u9fff\uff00-\uffef"
BETWEEN = re.compile(f"(?<=[{JAPANESE}]) +(?=[{JAPANESE}])")


def load(folder):
    import sherpa_onnx

    folder = Path(folder)
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(folder / "tokens.txt"), encoder=str(folder / "encoder.int8.onnx"),
        decoder=str(folder / "decoder.int8.onnx"), joiner=str(folder / "joiner.int8.onnx"),
        num_threads=THREADS, provider="cpu")


class Utterance:
    """One stream of the recognizer, and the words it has given so far."""

    revises = False

    def __init__(self, recognizer, language="auto"):
        self.recognizer = recognizer
        self.stream = recognizer.create_stream()
        self.stream.set_option("language", language if language in LANGUAGES else "auto")
        self.text = ""

    def hear(self, audio):
        """The words after this audio, or None when they did not grow."""
        self.stream.accept_waveform(livewords.RATE, audio)
        while self.recognizer.is_ready(self.stream):
            self.recognizer.decode_stream(self.stream)
        text = livewords.grown(self.text, " ".join(self.recognizer.get_result(self.stream).split()))
        if text == self.text:
            return None
        self.text = text
        return text


def load_coach(folder, language="auto"):
    """decode(audio) -> (language, text), or None when the model is not installed."""
    import sherpa_onnx

    folder = Path(folder)
    model, tokens = folder / "model.int8.onnx", folder / "tokens.txt"
    if not model.is_file() or not tokens.is_file():
        return None
    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(model), tokens=str(tokens), num_threads=THREADS, use_itn=True, language=language, provider="cpu")

    def decode(audio):
        stream = recognizer.create_stream()
        stream.accept_waveform(livewords.RATE, audio)
        recognizer.decode_stream(stream)
        return stream.result.lang, stream.result.text

    return decode


def load_japanese(folder):
    """decode(audio, words) -> text of the ReazonSpeech reader, leaning to the words when there are any, or None
    when it is not installed."""
    import sherpa_onnx

    folder = Path(folder)
    parts = {name: folder / f"{name}-epoch-99-avg-1{kind}.onnx" for name, kind in (("encoder", ".int8"), ("decoder", ""), ("joiner", ".int8"))}
    tokens = folder / "tokens.txt"
    if not all(path.is_file() for path in (*parts.values(), tokens)):
        return None
    files = {name: str(path) for name, path in parts.items()}
    known = {line.split()[0] for line in tokens.read_text(encoding="utf-8").splitlines() if line.split()}
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8") as none:
        none.write("二 つ\n")
        none.flush()
        recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            **files, tokens=str(tokens), num_threads=THREADS, provider="cpu", decoding_method="modified_beam_search",
            max_active_paths=PATHS, hotwords_file=none.name, hotwords_score=LEAN, modeling_unit="cjkchar")

    def decode(audio, words=()):
        quiet = np.zeros(int(PAD_S * livewords.RATE), dtype=np.float32)
        words = [word for word in dict.fromkeys(re.sub(f"[^{JAPANESE}]", "", str(word)) for word in words) if word and set(word) <= known]
        stream = recognizer.create_stream("/".join(f"{word} :{LEAN}" for word in words)) if words else recognizer.create_stream()
        stream.accept_waveform(livewords.RATE, np.concatenate([quiet, audio, quiet]))
        recognizer.decode_stream(stream)
        return stream.result.text

    return decode


def written(language, text):
    """What of one reading is shown. A language he does not speak is a mishearing of noise, and so is
    the lone syllable SenseVoice writes over a tone or silence told it is Japanese."""
    if str(language).strip("<|>") not in SPOKEN:
        return ""
    text = BETWEEN.sub("", " ".join(str(text).split()))
    return text if any(c.isalnum() for c in text) and text.strip("。.？? ") not in japanesefirst.NOISE else ""


def joined(phrases):
    """The phrases as one line, with no space where Japanese meets Japanese."""
    line = ""
    for phrase in filter(None, phrases):
        if line and not BETWEEN.search(f"{line[-1]} {phrase[0]}"):
            line += " "
        line += phrase
    return line


class Phrases:
    """An utterance in coach mode: the closed phrases stay as read, the open one is read again every
    STEP_S while he says it."""

    revises = True

    def __init__(self, decode, detector):
        self.decode, self.detector = decode, detector
        self.closed, self.phrase = [], []
        self.before = deque(maxlen=int(PAD_S * livewords.RATE) // CHUNK)
        self.left = np.zeros(0, dtype=np.float32)
        self.quiet = self.unread = 0
        self.open = self.text = ""

    def hear(self, audio):
        """The words after this audio, or None when they did not change."""
        self.left = np.concatenate([self.left, audio])
        while len(self.left) >= CHUNK:
            chunk, self.left = self.left[:CHUNK], self.left[CHUNK:]
            self._take(chunk)
        if self.unread >= STEP_S * livewords.RATE:
            self.open = self._read() or self.open
            self.unread = 0
        text = joined([*self.closed, self.open])
        if text == self.text:
            return None
        self.text = text
        return text

    def _take(self, chunk):
        speech = self.detector.prob(chunk) > SPEECH
        if not self.phrase:
            if speech:
                self.phrase, self.quiet, self.unread = [*self.before, chunk], 0, CHUNK
                self.before.clear()
            else:
                self.before.append(chunk)
            return
        self.phrase.append(chunk)
        self.unread += CHUNK
        self.quiet = 0 if speech else self.quiet + CHUNK
        long = len(self.phrase) * CHUNK
        pause = LONG_PAUSE_S if long >= LONG_S * livewords.RATE else PAUSE_S
        if self.quiet >= pause * livewords.RATE or long >= MAX_PHRASE_S * livewords.RATE:
            self.closed.append(self._read() or self.open)
            self.phrase, self.open, self.unread = [], "", 0

    def _read(self):
        return written(*self.decode(np.concatenate(self.phrase)))


class Whole:
    """A finished clip, read once. said() is "" when there is no speech in it, so a model never makes
    a word out of silence."""

    revises = False

    def __init__(self, decode, detector, second=None, expect=()):
        self.decode, self.detector, self.second, self.expect = decode, detector, second, expect
        self.parts = []

    def hear(self, audio):
        self.parts.append(audio)
        return None

    def said(self):
        """{text, second, told} of the clip, each "" when there is nothing in it."""
        audio = np.concatenate(self.parts) if self.parts else np.zeros(0, dtype=np.float32)
        chunks = (audio[at:at + CHUNK] for at in range(0, len(audio) - CHUNK + 1, CHUNK))
        if not any(self.detector.prob(chunk) > SPEECH for chunk in chunks):
            return {"text": "", "second": "", "told": ""}
        out = {"text": written(*self.decode(audio)), "second": "", "told": ""}
        if self.second is not None and len(audio) <= MAX_PHRASE_S * livewords.RATE:
            out["second"] = written("ja", self.second(audio))
            out["told"] = written("ja", self.second(audio, self.expect)) if self.expect else ""
        return out


class Rereader:
    """What he has said so far, read as a whole every REREAD_S while he goes on and once when he pauses, with a rest of
    REST times as long as a reading took after it, so the GPU is never his alone. The first one waits for FIRST_S of talk:
    Whisper makes words up from less. A line longer than SECTION_S is
    closed at a pause: Whisper hears half a minute at a time, so what lies further back has had its best reading.
    said is what he heard last, None when the talk is not about Japanese. needs_english says a Japanese word is
    asked of him, which the readers of the bare sound know better: then a reading counts once there is a sentence of
    English in it. quick is what the fast reader has of the line: a word or two that it hears as Japanese and Whisper as
    English is Japanese."""

    def __init__(self, detector, said=None, needs_english=False, read=whole.read, clock=time.monotonic):
        self.detector, self.said, self.needs_english, self.read, self.clock = detector, said, needs_english, read, clock
        self.left = np.zeros(0, dtype=np.float32)
        self.section, self.closed = [], []
        self.before_it = deque(maxlen=int(PAD_S * livewords.RATE) // CHUNK)
        self.heard = self.unread = self.quiet = 0
        self.before = self.shown = self.doubted = self.latest = ""
        self.talked = self.reads = 0
        self.rest_until = 0.0
        self.waits = None
        self.began = False
        self.quick = ""

    def take(self, audio):
        self.left = np.concatenate([self.left, audio])
        while len(self.left) >= CHUNK:
            chunk, self.left = self.left[:CHUNK], self.left[CHUNK:]
            speech = self.detector.prob(chunk) > SPEECH
            if not self.section and not speech:
                self.before_it.append(chunk)
                continue
            if not self.section:
                self.section = [*self.before_it]
                self.before_it.clear()
            self.section.append(chunk)
            if speech:
                self.heard += CHUNK
                self.talked += CHUNK
                self.waits = self.waits or self.clock()
            self.unread += CHUNK
            self.quiet = 0 if speech else self.quiet + CHUNK

    def due(self):
        """Whether it is time for a reading: he has said more since the last one, and pauses or it has rested."""
        if not self.heard:
            return False
        if self.quiet >= REREAD_QUIET_S * livewords.RATE:
            return True
        return self.talked >= FIRST_S * livewords.RATE and self.unread >= REREAD_S * livewords.RATE and self.clock() >= self.rest_until

    def reading(self):
        """The audio to read now, and whether the section closes with it."""
        audio = np.concatenate(self.section)
        closes = len(audio) >= SECTION_MOST_S * livewords.RATE or len(audio) >= SECTION_S * livewords.RATE and self.quiet >= REREAD_QUIET_S * livewords.RATE
        self.heard = self.unread = 0
        self.reads = len(self.section)
        return audio, closes

    def again(self, audio):
        """A reading of the audio, None when there is none to trust."""
        began = self.clock()
        text = self.read(audio, self.said)
        self.rest_until = self.clock() + min(REST_MOST_S, REST * (self.clock() - began))
        return text

    def put(self, text, closes):
        """The words after a reading, or None when they stay as they are. A section whose closing reading gave nothing stays
        open for another one, until it is as long as the model can hear: then it closes with the last words there were of it."""
        if not text:
            if closes and self.reads * CHUNK >= SECTION_MOST_S * livewords.RATE:
                self.close(self.latest)
            return None
        if whole.twice(text) and not whole.twice(self.doubted) and not closes:
            self.doubted = text
            return None
        self.doubted = text
        if self.said is not None and not self.closed and whole.misheard(text) and whole.japanese_alone(self.quick):
            text = self.quick
        whole_text = " ".join([*self.closed, text])
        self.latest = text
        if closes:
            self.close(text)
        if self.needs_english and not self.shown and not whole.mostly_english(whole_text):
            return None
        self.began, self.waits = True, self.clock() if self.heard else None
        shown, self.before = livewords.settled(self.shown, self.before, whole_text), whole_text
        if shown == self.shown:
            return None
        self.shown = shown
        return shown

    def close(self, text):
        self.closed += [text] if text else []
        self.section, self.latest = self.section[self.reads:], ""

    def leads(self):
        """Whether its words are the ones that show: not once he has talked on for STALE_S without a reading."""
        return self.began and (self.waits is None or self.clock() - self.waits < STALE_S)


class Lazy:
    """Loads a model factory once on first call, caching the result (including None on failure)."""

    def __init__(self, loader):
        self._loader = loader
        self._loaded = False
        self._value = None

    @property
    def loaded(self):
        return self._loaded and self._value is not None

    def get(self):
        if not self._loaded:
            self._value = self._loader()
            self._loaded = True
        return self._value


class Server:
    def __init__(self, recognizer, coach=None, japanese=None, rereader=None, idle=IDLE, clock=time.monotonic):
        self.recognizer = recognizer
        self.rereader = rereader
        self.coach = coach
        self.japanese = japanese
        self.idle = idle
        self.clock = clock
        self.worker = ThreadPoolExecutor(1)
        self.open = 0
        self.used = 0.0

    @property
    def has_models(self):
        return any(isinstance(slot, Lazy) and slot.loaded
                   for slot in (self.recognizer, self.coach, self.japanese, self.rereader))

    def _get(self, slot):
        return slot.get() if isinstance(slot, Lazy) else slot

    def _recognizer(self):
        return self._get(self.recognizer)

    def _warm(self, asked):
        language = str(asked.get("language") or "auto")
        if language == livewords.JAPANESE:
            self._get(self.japanese)
        elif language == livewords.COACH:
            self._get(self.coach)
        else:
            self._recognizer()
        self.used = self.clock()

    async def run(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.worker, fn, *args)

    def utterance(self, asked):
        self.used = self.clock()
        language = str(asked.get("language") or "auto")
        if language == livewords.JAPANESE:
            japanese = self._get(self.japanese)
            if japanese:
                return japanese(bool(asked.get("whole")), [str(one) for one in asked.get("expect") or ()])
            if asked.get("whole"):
                return None
            language = str(asked.get("without_coach") or "ja")
        if language == livewords.COACH:
            coach = self._get(self.coach)
            if coach:
                return coach()
            language = str(asked.get("without_coach") or "auto")
        return Utterance(self._recognizer(), language)

    async def tell(self, writer, text, revise):
        writer.write(json.dumps({"text": text, "revise": True} if revise else {"text": text}).encode() + b"\n")
        await writer.drain()

    async def reread(self, again, writer, audio, closes):
        """One reading of the whole line, beside the fast readers so neither waits for the other."""
        try:
            text = again.put(await asyncio.to_thread(again.again, audio), closes)
            if text is not None and not writer.is_closing():
                await self.tell(writer, text, True)
        except OSError:
            pass
        except Exception:
            log.exception("a reading of the whole line failed")

    async def serve(self, reader, writer):
        if self.open >= MAX_OPEN:
            writer.close()
            return
        self.open += 1
        self.used = self.clock()
        try:
            asked = json.loads(await asyncio.wait_for(reader.readline(), 5))
            if asked.get("warm"):
                await self.run(self._warm, asked)
                return
            utterance = await self.run(self.utterance, asked)
            if utterance is None:
                return
            rereader = None if self.rereader is None or isinstance(utterance, Whole) else self._get(self.rereader)
            again = None if rereader is None else await self.run(rereader, asked)
            held, reading, began, fast = b"", None, time.monotonic(), None
            while data := await reader.read(READ_BYTES * 16):
                self.used = self.clock()
                held += data
                even = len(held) // 2 * 2
                audio = np.frombuffer(held[:even], dtype="<i2").astype(np.float32) / 32768.0
                held = held[even:]
                text = await self.run(utterance.hear, audio)
                if again is not None:
                    fast = fast if text is None else text
                    again.quick = utterance.text
                    await self.run(again.take, audio)
                    if (reading is None or reading.done()) and again.due():
                        reading = asyncio.create_task(self.reread(again, writer, *again.reading()))
                    waits = again.leads() or again.said is not None and not whole.away() and time.monotonic() - began < HELD_S
                    text, fast = (None, fast) if waits else (fast, None)
                if text is not None:
                    await self.tell(writer, text, utterance.revises or again is not None)
            if isinstance(utterance, Whole):
                writer.write(json.dumps({**await self.run(utterance.said), "whole": True}).encode() + b"\n")
                await writer.drain()
        except (OSError, ValueError, AttributeError, asyncio.TimeoutError):
            pass
        finally:
            self.used = self.clock()
            self.open -= 1
            writer.close()

    def reap(self, now=None, then=None):
        now = self.clock() if now is None else now
        if self.idle > 0 and self.has_models and self.open == 0 and self.used > 0 and now - self.used >= self.idle:
            log.info("idle for %.0f s; exiting so model RAM returns to the OS", now - self.used)
            if then is not None:
                then()
            return True
        return False


def _load_silero(silero):
    from voice import vad

    return vad.SileroVAD(silero)


def coach_phrases(folder, silero, detector=None):
    """A maker of Phrases, or None when coach mode has to do without its model."""
    try:
        decode = load_coach(folder)
        if decode is None:
            log.warning("no coach model, coach mode is read like any other utterance")
            return None
        detector = _load_silero(silero) if detector is None else detector
        decode(np.zeros(livewords.RATE, dtype=np.float32))
    except Exception:
        log.exception("the coach model did not load")
        return None
    def phrases():
        own = copy.copy(detector)
        own.reset()
        return Phrases(decode, own)

    return phrases


def japanese_readers(folder, silero, second_folder=None, detector=None):
    """A maker of readers for speech known to be Japanese, or None without the model. The reader in second_folder
    may be missing."""
    try:
        decode = load_coach(folder, "ja")
        if decode is None:
            return None
        detector = _load_silero(silero) if detector is None else detector
        decode(np.zeros(livewords.RATE, dtype=np.float32))
    except Exception:
        log.exception("the Japanese reader did not load")
        return None
    second = None
    try:
        second = load_japanese(second_folder) if second_folder else None
        if second is None:
            log.warning("no second Japanese reader, short words are heard by one model alone")
    except Exception:
        log.exception("the second Japanese reader did not load")

    def reader(whole, expect=()):
        own = copy.copy(detector)
        own.reset()
        return Whole(decode, own, second, expect) if whole else Phrases(decode, own)

    return reader


def rereaders(silero, detector=None):
    """A maker of Rereaders, or None without a speech detector."""
    try:
        detector = _load_silero(silero) if detector is None else detector
    except Exception:
        log.exception("nothing is read again while he talks")
        return None

    def rereader(asked):
        own = copy.copy(detector)
        own.reset()
        about = asked.get("language") in (livewords.COACH, livewords.JAPANESE)
        return Rereader(own, str(asked.get("said") or "") if about else None, asked.get("language") == livewords.JAPANESE)

    return rereader


def _leave(path, leave=os._exit):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    logging.shutdown()
    leave(0)


async def _reap_loop(svc, path, every=REAP_EVERY, leave=os._exit):
    while True:
        await asyncio.sleep(every)
        svc.reap(then=lambda: _leave(path, leave))


async def main(folder):
    began = time.monotonic()
    silero = config.load_config()["silero_path"]
    vad_slot = Lazy(lambda: _load_silero(silero))

    def load_primary():
        started = time.monotonic()
        rec = load(folder)
        Utterance(rec).hear(np.zeros(livewords.RATE * 2, dtype=np.float32))
        log.info("loaded primary model in %.1f s", time.monotonic() - started)
        return rec

    svc = Server(
        Lazy(load_primary),
        Lazy(lambda: coach_phrases(livewords.coach_model_dir(), silero, vad_slot.get())),
        Lazy(lambda: japanese_readers(livewords.coach_model_dir(), silero, livewords.japanese_model_dir(), vad_slot.get())),
        Lazy(lambda: rereaders(silero, vad_slot.get())),
    )
    path = livewords.socket_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    was = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(svc.serve, path=str(path))
    finally:
        os.umask(was)
    reaper = asyncio.create_task(_reap_loop(svc, path))
    log.info("ready in %.1f s (lazy models, idle %.0f s)", time.monotonic() - began, svc.idle)
    try:
        async with server:
            await server.serve_forever()
    finally:
        reaper.cancel()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else livewords.model_dir()))
    except KeyboardInterrupt:
        pass
