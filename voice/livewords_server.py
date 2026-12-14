"""Writes speech down while it is still being said, for the words that show in the chat as he talks.

    python -m voice.livewords_server [MODEL_DIR]

A streaming transducer (NVIDIA Nemotron 3.5 ASR, 0.6B, int8, through sherpa-onnx) kept loaded on the
CPU, apart from the ears and away from the GPU, so the full transcription never waits for it. It
listens on a Unix socket only this user can open. One connection is one utterance: a line of JSON,
{"language": "auto"}, then 16 kHz mono s16le audio; a line of JSON, {"text": "..."}, comes back each time
the words grow. Nothing is written to disk or logged.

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
from voice import config, livewords

log = logging.getLogger("livewords")
THREADS = int(os.environ.get("DIABLO_LIVEWORDS_THREADS", "2"))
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
LEAN = 1.5
PATHS = 8
SPOKEN = ("en", "ja")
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


class Server:
    def __init__(self, recognizer, coach=None, japanese=None):
        self.recognizer = recognizer
        self.coach = coach
        self.japanese = japanese
        self.worker = ThreadPoolExecutor(1)
        self.open = 0

    async def run(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.worker, fn, *args)

    def utterance(self, asked):
        language = str(asked.get("language") or "auto")
        if language == livewords.JAPANESE:
            if self.japanese:
                return self.japanese(bool(asked.get("whole")), [str(one) for one in asked.get("expect") or ()])
            if asked.get("whole"):
                return None
            language = str(asked.get("without_coach") or "ja")
        if language == livewords.COACH:
            if self.coach:
                return self.coach()
            language = str(asked.get("without_coach") or "auto")
        return Utterance(self.recognizer, language)

    async def serve(self, reader, writer):
        if self.open >= MAX_OPEN:
            writer.close()
            return
        self.open += 1
        try:
            asked = json.loads(await asyncio.wait_for(reader.readline(), 5))
            utterance = await self.run(self.utterance, asked)
            if utterance is None:
                return
            held = b""
            while data := await reader.read(READ_BYTES * 16):
                held += data
                whole = len(held) // 2 * 2
                audio = np.frombuffer(held[:whole], dtype="<i2").astype(np.float32) / 32768.0
                held = held[whole:]
                text = await self.run(utterance.hear, audio)
                if text is not None:
                    line = {"text": text, "revise": True} if utterance.revises else {"text": text}
                    writer.write(json.dumps(line).encode() + b"\n")
                    await writer.drain()
            if isinstance(utterance, Whole):
                writer.write(json.dumps({**await self.run(utterance.said), "whole": True}).encode() + b"\n")
                await writer.drain()
        except (OSError, ValueError, AttributeError, asyncio.TimeoutError):
            pass
        finally:
            self.open -= 1
            writer.close()


def coach_phrases(folder, silero):
    """A maker of Phrases, or None when coach mode has to do without its model."""
    try:
        from voice import vad

        decode = load_coach(folder)
        if decode is None:
            log.warning("no coach model, coach mode is read like any other utterance")
            return None
        detector = vad.SileroVAD(silero)
        decode(np.zeros(livewords.RATE, dtype=np.float32))
    except Exception:
        log.exception("the coach model did not load")
        return None
    def phrases():
        own = copy.copy(detector)
        own.reset()
        return Phrases(decode, own)

    return phrases


def japanese_readers(folder, silero, second_folder=None):
    """A maker of readers for speech known to be Japanese, or None without the model. The reader in second_folder
    may be missing."""
    try:
        from voice import vad

        decode = load_coach(folder, "ja")
        if decode is None:
            return None
        detector = vad.SileroVAD(silero)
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


async def main(folder):
    began = time.monotonic()
    recognizer = load(folder)
    Utterance(recognizer).hear(np.zeros(livewords.RATE * 2, dtype=np.float32))
    silero = config.load_config()["silero_path"]
    coach = coach_phrases(livewords.coach_model_dir(), silero)
    japanese = japanese_readers(livewords.coach_model_dir(), silero, livewords.japanese_model_dir())
    path = livewords.socket_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    was = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(Server(recognizer, coach, japanese).serve, path=str(path))
    finally:
        os.umask(was)
    log.info("ready in %.1f s", time.monotonic() - began)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    try:
        asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else livewords.model_dir()))
    except KeyboardInterrupt:
        pass
