"""His voice on a line, at the rate of the line (line.py) and as it is made. One kind of voice of two:

    Streamed   Cartesia over one socket that stays open for the whole talk, so a sentence sounds a quarter of a second after it was written
    Whole      any other voice he has set up (hub/tts.py), which gives a sentence once all of it is made

What he always says is made before the line is open and waits in `clips`, so it sounds at once.
"""

import asyncio
import base64
import contextlib
import json
import logging
import subprocess
import uuid

from ... import personas, saying, settings, tts, usage, voices
from . import store
from .line import RATE

log = logging.getLogger("diablo.dialogue")

SOCKET = "wss://api.cartesia.ai/tts/websocket?cartesia_version=2026-08-14"
OPEN_S, SOUND_S = 5, 6
ORIGIN = "dialogue"
AT_ONCE = 2


class Mute(Exception):
    """No voice says anything, so there is no talking to anybody."""


def made(language):
    return Streamed(language) if "cartesia" in voices.order(settings.get, local=False, keyring=False) and not usage.is_out("cartesia") else Whole(language)


def ready():
    """Whether he has a voice the hub can speak with."""
    return tts.available()


class Voice:
    def __init__(self, language):
        self.language = language
        self.clips = {}

    def made(self, text):
        """The sound of something that was made beforehand, or nothing."""
        return self.clips.get(text, b"")

    async def ready(self, texts):
        """Makes these before they are wanted. Raises Mute."""
        turn = asyncio.Semaphore(AT_ONCE)

        async def make(text):
            async with turn:
                utterance = self.utter()
                await utterance.say(text)
                await utterance.end()
                self.clips[text] = b"".join([pcm async for pcm in utterance.sound()])

        making = [asyncio.create_task(make(text)) for text in dict.fromkeys(texts) if text not in self.clips]
        try:
            await asyncio.gather(*making)
        finally:
            for each in making:
                each.cancel()
            await asyncio.gather(*making, return_exceptions=True)

    def utter(self):
        """Something he is about to say: say() for each sentence, end() after the last one, and sound() for how it sounds."""
        raise NotImplementedError

    async def close(self):
        return


class Streamed(Voice):
    def __init__(self, language, url=SOCKET, persona=None):
        super().__init__(language)
        self.url, self.persona = url, persona or personas.DIABLO
        self.socket = self.reader = None
        self.opening = asyncio.Lock()
        self.open_ones = {}
        self.closed = False

    def utter(self):
        return Utterance(self)

    async def connected(self):
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException

        async with self.opening:
            if self.closed:
                raise Mute("the talk is over")
            if self.socket is None:
                try:
                    self.socket = await connect(self.url, additional_headers={"X-API-Key": settings.get("tts_api_key") or ""}, open_timeout=OPEN_S, max_size=None)
                except (WebSocketException, OSError, asyncio.TimeoutError) as error:
                    raise Mute(f"the voice cannot be reached: {type(error).__name__}") from None
                self.reader = asyncio.create_task(self.read(self.socket))
        return self.socket

    async def send(self, message):
        from websockets.exceptions import ConnectionClosed

        for again in (False, True):
            socket = await self.connected()
            try:
                return await socket.send(json.dumps(message))
            except ConnectionClosed:
                if self.socket is socket:
                    self.socket = None
                if again:
                    raise Mute("the voice hung up") from None

    async def read(self, socket):
        """Hands every piece of sound to the one it belongs to."""
        from websockets.exceptions import ConnectionClosed

        with contextlib.suppress(ConnectionClosed):
            async for raw in socket:
                event = json.loads(raw)
                utterance = self.open_ones.get(event.get("context_id"))
                if utterance is not None:
                    utterance.take(event)
        if self.socket is socket:
            self.socket = None
        for utterance in set(self.open_ones.values()):
            utterance.lose("the voice hung up")

    def message(self, context, text, more):
        return {
            "model_id": settings.get("tts_model") or "sonic-latest",
            "voice": personas.voice(settings, self.persona),
            "language": self.language,
            "speed": float(settings.get("speech_rate") or 1.0) if self.language.startswith("en") else 1.0,
            "context_id": context,
            "transcript": text,
            "continue": more,
            "max_buffer_delay_ms": 0,
            "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": RATE},
        }

    async def close(self):
        self.closed = True
        socket, self.socket = self.socket, None
        if socket is not None:
            await socket.close()
        if self.reader is not None:
            await asyncio.gather(self.reader, return_exceptions=True)


class Utterance:
    """One go of speaking on the socket. The service forgets a context a second after its last sound, so a sentence that comes later than that begins a new
    one, and one that met a forgotten context is sent once more."""

    def __init__(self, voice):
        self.voice = voice
        self.pieces = asyncio.Queue()
        self.context, self.last, self.again = "", "", False
        self.ended = self.silenced = False

    async def say(self, sentence):
        words = saying.for_speech(sentence).strip()
        if not words or self.silenced:
            return
        self.last, self.again = f"{self.last} {words}".strip(), False
        await self.put(words)
        store.later(usage.record_speech, settings.get("tts_model") or "sonic-latest", words, origin=ORIGIN)

    async def put(self, words):
        if not self.context:
            self.context = uuid.uuid4().hex
            self.voice.open_ones[self.context] = self
        await self.voice.send(self.voice.message(self.context, words + " ", True))

    async def end(self):
        """No more sentences come."""
        self.ended = True
        if self.context:
            await self.voice.send(self.voice.message(self.context, "", False))
        else:
            self.pieces.put_nowait(None)

    def take(self, event):
        if event.get("context_id") != self.context:
            return
        if event.get("type") == "chunk":
            self.last = ""
            self.pieces.put_nowait(base64.b64decode(event.get("data") or ""))
        elif event.get("type") == "done":
            self.over()
            if self.ended:
                self.pieces.put_nowait(None)
        elif event.get("type") == "error":
            self.over()
            if self.last and not self.again:
                self.again = True
                self.pieces.put_nowait(self.last)
            elif self.last or not self.ended:
                self.lose(str(event.get("title") or event.get("error") or "the voice refused"))
            else:
                self.pieces.put_nowait(None)

    def over(self):
        self.voice.open_ones.pop(self.context, None)
        self.context = ""

    def lose(self, why):
        self.over()
        self.pieces.put_nowait(Mute(why))

    async def sound(self):
        """The sound as it comes, until all of it was said. Raises Mute."""
        while True:
            try:
                piece = await asyncio.wait_for(self.pieces.get(), SOUND_S)
            except asyncio.TimeoutError:
                if self.ended or self.last:
                    raise Mute("no sound came") from None
                continue
            if piece is None:
                return
            if isinstance(piece, Mute):
                raise piece
            if isinstance(piece, str):
                await self.put(piece)
                if self.ended:
                    await self.end()
                continue
            yield piece

    async def cut(self):
        """Nobody wants to hear the rest."""
        self.silenced = True
        context = self.context
        self.over()
        self.pieces.put_nowait(None)
        if context:
            with contextlib.suppress(Mute):
                await self.voice.send({"context_id": context, "cancel": True})


class Whole(Voice):
    def __init__(self, language, speak=None):
        super().__init__(language)
        self.speak = speak or self.spoken

    def spoken(self, sentence):
        """The sound of one sentence, on a thread. Raises Mute."""
        try:
            sound = tts.speak(sentence, language=self.language, origin=ORIGIN, persona=personas.DIABLO)
            return subprocess.run([tts._ffmpeg(), "-v", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-ar", str(RATE), "pipe:1"], input=sound, capture_output=True, check=True, timeout=20).stdout
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            raise Mute(str(error)) from None

    def utter(self):
        return Sentences(self)


class Sentences:
    """One go of speaking, a whole sentence at a time. The next one is made while the one before it sounds."""

    def __init__(self, voice):
        self.voice = voice
        self.jobs = asyncio.Queue()
        self.silenced = False

    async def say(self, sentence):
        if not self.silenced:
            self.jobs.put_nowait(asyncio.create_task(asyncio.to_thread(self.voice.speak, sentence)))

    async def end(self):
        self.jobs.put_nowait(None)

    async def sound(self):
        while (job := await self.jobs.get()) is not None:
            pcm = await job
            if self.silenced:
                return
            yield pcm

    async def cut(self):
        self.silenced = True
        self.jobs.put_nowait(None)
