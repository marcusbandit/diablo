"""A stand-in for Cartesia's /tts/sse: every word is a block of one sample value per language, with
silence at both ends and between words, and the word times to match."""

import base64
import json

import httpx

RATE = 24000
LEVEL = {"en": 4000, "da": 6000, "ja": 8000}
WORD_S = 0.1
SPACE_S = 0.02
EDGE_S = 0.12


def sse(*events):
    return [line for event in events for line in (f"event: {event.get('type')}", "data: " + json.dumps(event), "")]


def said(transcript, language, edge=EDGE_S):
    """(pcm, words) as the fake voice says the transcript."""
    level = LEVEL.get(language, 10000)
    pcm, words, at = bytearray(), [], edge
    pcm += bytes(2 * int(edge * RATE))
    for index, word in enumerate(transcript.split()):
        if index:
            pcm += bytes(2 * int(SPACE_S * RATE))
            at += SPACE_S
        pcm += level.to_bytes(2, "little", signed=True) * int(WORD_S * RATE)
        words.append((word, round(at, 4), round(at + WORD_S, 4)))
        at += WORD_S
    pcm += bytes(2 * int(edge * RATE))
    return bytes(pcm), words


class Voice:
    """`stream` takes httpx.stream's place. refuse: languages answered with a 400; error: languages
    whose stream carries an error event; timed: whether word times come back."""

    def __init__(self, refuse=(), error=(), timed=True):
        self.sent = []
        self.refuse, self.error, self.timed = set(refuse), set(error), timed

    def stream(self, method, url, headers=None, json=None, timeout=None, **more):
        body = dict(json)
        self.sent.append(body)
        voice = self

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def raise_for_status(self):
                if body["language"] in voice.refuse:
                    request = httpx.Request(method, url)
                    raise httpx.HTTPStatusError("bad language", request=request,
                                                response=httpx.Response(400, request=request))

            def iter_lines(self):
                if body["language"] in voice.error:
                    return iter(sse({"type": "error", "error": "unsupported language"}))
                pcm, words = said(body["transcript"], body["language"])
                events = [{"type": "chunk", "data": base64.b64encode(pcm).decode()}]
                if voice.timed:
                    events.append({"type": "timestamps", "word_timestamps": {
                        "words": [w for w, _, _ in words], "start": [a for _, a, _ in words],
                        "end": [b for _, _, b in words]}})
                events.append({"type": "done"})
                return iter(sse(*events))

        return Response()

    def asked(self):
        return [(body["language"], body["transcript"]) for body in self.sent]
