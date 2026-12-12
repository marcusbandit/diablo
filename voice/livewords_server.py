"""Writes speech down while it is still being said, for the words that show in the chat as he talks.

    python -m voice.livewords_server [MODEL_DIR]

A streaming transducer (NVIDIA Nemotron 3.5 ASR, 0.6B, int8, through sherpa-onnx) kept loaded on the
CPU, apart from the ears and away from the GPU, so the full transcription never waits for it. It
listens on a Unix socket only this user can open. One connection is one utterance: a line of JSON,
{"language": "auto"}, then 16 kHz mono s16le audio; a line of JSON, {"text": "..."}, comes back each time
the words grow. Nothing is written to disk or logged."""

import asyncio
import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from voice import livewords

log = logging.getLogger("livewords")
THREADS = int(os.environ.get("DIABLO_LIVEWORDS_THREADS", "2"))
LANGUAGES = ("en", "ja", "auto")
READ_BYTES = 2560
MAX_OPEN = 4


def load(folder):
    import sherpa_onnx

    folder = Path(folder)
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(folder / "tokens.txt"), encoder=str(folder / "encoder.int8.onnx"),
        decoder=str(folder / "decoder.int8.onnx"), joiner=str(folder / "joiner.int8.onnx"),
        num_threads=THREADS, provider="cpu")


class Utterance:
    """One stream of the recognizer, and the words it has given so far."""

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


class Server:
    def __init__(self, recognizer):
        self.recognizer = recognizer
        self.worker = ThreadPoolExecutor(1)
        self.open = 0

    async def run(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.worker, fn, *args)

    async def serve(self, reader, writer):
        if self.open >= MAX_OPEN:
            writer.close()
            return
        self.open += 1
        try:
            asked = json.loads(await asyncio.wait_for(reader.readline(), 5))
            utterance = await self.run(Utterance, self.recognizer, str(asked.get("language") or "auto"))
            held = b""
            while data := await reader.read(READ_BYTES * 16):
                held += data
                whole = len(held) // 2 * 2
                audio = np.frombuffer(held[:whole], dtype="<i2").astype(np.float32) / 32768.0
                held = held[whole:]
                text = await self.run(utterance.hear, audio)
                if text is not None:
                    writer.write(json.dumps({"text": text}).encode() + b"\n")
                    await writer.drain()
        except (OSError, ValueError, AttributeError, asyncio.TimeoutError):
            pass
        finally:
            self.open -= 1
            writer.close()


async def main(folder):
    began = time.monotonic()
    recognizer = load(folder)
    Utterance(recognizer).hear(np.zeros(livewords.RATE * 2, dtype=np.float32))
    path = livewords.socket_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    was = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(Server(recognizer).serve, path=str(path))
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
