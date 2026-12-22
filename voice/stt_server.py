"""Local speech to text on the desktop box's GPU, OpenAI compatible, for the hub on the tailnet.

POST /v1/audio/transcriptions takes a multipart file and answers {"text", "language",
"duration"}; POST /v1/read takes 16 kHz mono s16le samples, with the prompt in X-Prompt, percent-encoded, and answers
{"text", "duration", "took"}: one reading of a line that is still being said, or of a finished one that mixes
two languages (voice/whole.py), where a stretch of speech the model skipped is read again on its own. GET /v1/health answers {"ok"}. Every call needs the bearer token in
~/.config/diablo-stt/token. One faster-whisper model, loaded on the first request and
dropped after DIABLO_STT_IDLE seconds without one by exiting, so the
CUDA context goes with it and systemd starts a fresh, empty process, and only loaded while the GPU has
DIABLO_STT_MIN_FREE_MB free, so a game keeps its VRAM and the hub falls back to the cloud.

    python -m voice.stt_server --host <this box tailscale ip> --port 8757
"""

import argparse
import difflib
import email.parser
import email.policy
import gc
import hmac
import io
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import unquote

import anyio
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from hub import answers

log = logging.getLogger("diablo.stt_server")

TOKEN_PATH = Path(os.environ.get("DIABLO_STT_TOKEN", Path.home() / ".config/diablo-stt/token"))
MODEL = os.environ.get("DIABLO_STT_MODEL", "large-v3-turbo")
DEVICE = os.environ.get("DIABLO_STT_DEVICE", "cuda")
COMPUTE = os.environ.get("DIABLO_STT_COMPUTE", "int8_float16")
IDLE = float(os.environ.get("DIABLO_STT_IDLE", "300"))
MIN_FREE_MB = int(os.environ.get("DIABLO_STT_MIN_FREE_MB", "2500"))
MAX_BYTES = 25 * 1024 * 1024
FREE_TTL = 10.0
LOAD_COOLDOWN = 60.0
RATE = 16000
WINDOW_S = 28.0
SHORTEST_S = 12.0
TOKENS = 40
SKIPPED_S = 0.6
WORD_S = 0.35
LETTER_S = 0.07
SKIPPED_PAD_S = 0.2
SKIPPED_MOST = 2
SKIPPED_SURE = -0.85
ENGLISH_SURE = 0.8
BESIDE = 3
SAME = 0.5
TOKENS_PER_S = 9
TEMPERATURES = (0.0, 0.2)


class Busy(RuntimeError):
    pass


def free_vram_mb():
    if DEVICE != "cuda":
        return None
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=3).stdout
        return int(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def load_whisper():
    """The cached model without a call to Hugging Face; the hub only when there is no copy."""
    from faster_whisper import WhisperModel
    try:
        return WhisperModel(MODEL, device=DEVICE, compute_type=COMPUTE, local_files_only=True)
    except Exception:
        return WhisperModel(MODEL, device=DEVICE, compute_type=COMPUTE)


def cuts(pieces, length):
    """Where to cut a clip into stretches of WINDOW_S at most, at the longest pause there is past SHORTEST_S.
    pieces are the (start, end) of its speech, all in samples. Whisper follows a prompt only for the 30 s it
    hears first, so a longer line is read a stretch at a time, each with the prompt."""
    out, at = [], 0
    while length - at > WINDOW_S * RATE:
        first, last = at + SHORTEST_S * RATE, at + WINDOW_S * RATE
        pauses = [(min(after, last) - max(before, first), (max(before, first) + min(after, last)) / 2)
                  for (_, before), (after, _) in zip(pieces, pieces[1:]) if before < last and after > first]
        at = int(max(pauses)[1]) if pauses else int(last)
        out.append(at)
    return out


_ROUND = re.compile(r"(\w.{0,39}?)(?:\W*\1){3,}")


def skipped(pieces, words):
    """The stretches of speech no word of a reading covers, as (start, end) in seconds. pieces are the (start, end) of the
    speech and words of the words. Whisper now and then leaves a phrase out, most often a Japanese one beside a
    long English sentence."""
    out = []
    for start, end in pieces:
        at = start
        for first, last in [*sorted(words), (end, end)]:
            if min(first, end) - at >= SKIPPED_S:
                out.append((at, min(first, end)))
            at = max(at, last)
            if at >= end:
                break
    return sorted(sorted(out, key=lambda one: one[0] - one[1])[:SKIPPED_MOST])


def covered(word):
    """The (start, end) a word accounts for. A short word that lasts far too long stands over something said before it
    that the model left out."""
    return max(word.start, word.end - WORD_S - LETTER_S * len(_letters(word.word))) if word.word.isascii() else word.start, word.end


def _letters(text):
    return re.sub(r"[\W_]+", "", text).lower()


def has(near, text):
    """Whether the words beside a gap say already what was heard in it, so the gap was only a word timed wrong."""
    near, heard = _letters(near), _letters(text)
    same = difflib.SequenceMatcher(None, near, heard, autojunk=False).find_longest_match(0, len(near), 0, len(heard)).size
    return same >= min(len(heard), max(2, SAME * len(heard)))


class Engine:
    def __init__(self, loader=load_whisper, free=free_vram_mb, idle=IDLE, min_free=MIN_FREE_MB):
        self.loader = loader
        self.free = free
        self.idle = idle
        self.min_free = min_free
        self.model = None
        self.used = 0.0
        self.load_failed = None
        self.free_seen = None
        self.inflight = 0
        self.lock = threading.Lock()
        self.count = threading.Lock()

    def room(self):
        if self.model is not None:
            return True
        if self.load_failed is not None and time.monotonic() - self.load_failed < LOAD_COOLDOWN:
            return False
        if self.free_seen is None:
            self.refresh()
        free = self.free_seen
        return free is None or free >= self.min_free

    def refresh(self):
        self.free_seen = self.free()

    def enter(self):
        with self.count:
            self.inflight += 1

    def leave(self):
        with self.count:
            self.inflight -= 1

    def _ensure(self):
        if self.model is None:
            if not self.room():
                raise Busy("not enough free VRAM to load the model")
            start = time.monotonic()
            try:
                self.model = self.loader()
            except Exception:
                self.load_failed = time.monotonic()
                raise
            self.load_failed = None
            log.info("loaded %s %s on %s in %.1fs", MODEL, COMPUTE, DEVICE, time.monotonic() - start)
        return self.model

    def transcribe(self, data, language=None, prompt=None):
        with self.lock:
            model = self._ensure()
            self.used = time.monotonic()
            segments, info = model.transcribe(io.BytesIO(data), language=language or None, beam_size=5,
                                              vad_filter=True, condition_on_previous_text=False,
                                              initial_prompt=prompt or None)
            text = " ".join(s.text.strip() for s in segments).strip()
            self.used = time.monotonic()
            return {"text": text, "language": info.language, "duration": round(info.duration, 2), "model": MODEL}

    def read(self, audio, prompt=None):
        """One reading of samples told English, which with the right prompt writes the Japanese in it in its own
        script. A reading that runs on is cut short, so no pass holds the model for long."""
        with self.lock:
            model = self._ensure()
            self.used = start = time.monotonic()
            if not len(audio):
                return {"text": "", "duration": 0.0, "took": 0.0}
            edges = [0, len(audio)]
            if len(audio) > WINDOW_S * RATE:
                from faster_whisper.vad import VadOptions, get_speech_timestamps
                pieces = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=200, speech_pad_ms=60))
                edges[1:1] = cuts([(one["start"], one["end"]) for one in pieces], len(audio))
            parts = []
            for begin, end in zip(edges, edges[1:]):
                segments, _ = model.transcribe(audio[begin:end], language="en", beam_size=5, vad_filter=True, temperature=TEMPERATURES,
                                               condition_on_previous_text=False, initial_prompt=prompt or None, word_timestamps=bool(prompt),
                                               max_new_tokens=int(TOKENS + TOKENS_PER_S * (end - begin) / RATE))
                segments = list(segments)
                parts += self._filled(model, audio[begin:end], segments) if prompt else [segment.text.strip() for segment in segments]
            self.used = time.monotonic()
            return {"text": " ".join(filter(None, parts)), "duration": round(len(audio) / RATE, 2), "took": round(self.used - start, 3)}

    def _filled(self, model, audio, segments):
        """The text of the segments, with what they skipped read on its own and put in its place. Without those readings the
        line stands as it was read."""
        plain = [segment.text.strip() for segment in segments]
        words = [word for segment in segments for word in segment.words or ()]
        try:
            found = self._skipped(model, audio, words) if words else []
        except Exception as error:
            log.warning("what the model skipped was not read (%s)", type(error).__name__)
            return plain
        if not found:
            return plain
        parts, last = [], 0
        for at, text in found:
            parts += ["".join(word.word for word in words[last:at]).strip(), text]
            last = at
        return [*parts, "".join(word.word for word in words[last:]).strip()]

    def _skipped(self, model, audio, words):
        """(the number of words before it, its text) for each stretch of speech the words leave out. It is read as Japanese,
        the one the model skips most, unless it is clearly English: told English, it would translate the Japanese."""
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        pieces = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=200, speech_pad_ms=0))
        found = []
        for start, end in skipped([(one["start"] / RATE, one["end"] / RATE) for one in pieces], [covered(word) for word in words]):
            part = audio[int(max(0.0, start - SKIPPED_PAD_S) * RATE):int((end + SKIPPED_PAD_S) * RATE)]
            language = "en" if dict(model.detect_language(part)[2]).get("en", 0.0) >= ENGLISH_SURE else "ja"
            heard, _ = model.transcribe(part, language=language, beam_size=5, temperature=0.0, condition_on_previous_text=False,
                                        max_new_tokens=int(TOKENS + TOKENS_PER_S * len(part) / RATE))
            text = " ".join(dict.fromkeys(one.text.strip() for one in heard if one.avg_logprob >= SKIPPED_SURE)).strip()
            at = sum(covered(word)[0] < (start + end) / 2 for word in words)
            beside = "".join(word.word for word in words[max(0, at - BESIDE):at + BESIDE])
            if _letters(text) and not _ROUND.search(text) and not answers.INVENTED.search(text) and not has(beside, text):
                found.append((at, text))
        return found

    def reap(self, now=None, then=None):
        now = time.monotonic() if now is None else now
        with self.lock, self.count:
            if self.model is not None and self.inflight == 0 and now - self.used >= self.idle:
                self.model = None
                gc.collect()
                log.info("unloaded after %.0fs idle", now - self.used)
                if then is not None:
                    then()
                return True
        return False

    def status(self):
        return {"ok": self.room(), "loaded": self.model is not None, "model": MODEL, "compute": COMPUTE}


def read_token(path=TOKEN_PATH):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def parse_form(content_type, body):
    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + body)
    if not message.is_multipart():
        raise HTTPException(400, "expected multipart/form-data")
    fields, files = {}, {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        payload = part.get_payload(decode=True) or b""
        if part.get_filename() is not None:
            files[name] = payload
        else:
            fields[name] = payload.decode("utf-8", "replace").strip()
    return fields, files


def create_app(engine=None, token=None):
    engine = engine or Engine()
    secret = token if token is not None else read_token()
    app = FastAPI()

    def check(request):
        sent = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not secret or not hmac.compare_digest(sent.encode("utf-8", "replace"), secret.encode()):
            raise HTTPException(401, "bad token")

    @app.get("/v1/health")
    @app.get("/health")
    def health(request: Request):
        check(request)
        body = engine.status()
        return JSONResponse(body, status_code=200 if body["ok"] else 503)

    @app.post("/v1/read")
    async def read(request: Request):
        check(request)
        engine.enter()
        try:
            body = await request.body()
            if len(body) > MAX_BYTES:
                raise HTTPException(413, "audio too large")
            audio = np.frombuffer(body[:len(body) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
            return await anyio.to_thread.run_sync(engine.read, audio, unquote(request.headers.get("x-prompt", "")))
        except Busy as error:
            raise HTTPException(503, str(error))
        except HTTPException:
            raise
        except Exception as error:
            log.exception("a reading failed")
            raise HTTPException(500, f"reading failed: {type(error).__name__}")
        finally:
            engine.leave()

    @app.post("/v1/audio/transcriptions")
    async def transcriptions(request: Request):
        check(request)
        engine.enter()
        try:
            return await _transcriptions(request)
        finally:
            engine.leave()

    async def _transcriptions(request):
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > MAX_BYTES:
            raise HTTPException(413, "audio too large")
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_BYTES:
                raise HTTPException(413, "audio too large")
            chunks.append(chunk)
        fields, files = await anyio.to_thread.run_sync(
            parse_form, request.headers.get("content-type", ""), b"".join(chunks))
        audio = files.get("file")
        if not audio:
            raise HTTPException(400, "missing file")
        start = time.monotonic()
        try:
            result = await anyio.to_thread.run_sync(engine.transcribe, audio, fields.get("language"),
                                                    fields.get("prompt"))
        except Busy as error:
            raise HTTPException(503, str(error))
        except Exception as error:
            log.exception("transcription failed")
            raise HTTPException(500, f"transcription failed: {type(error).__name__}")
        log.info("%.1fs of audio in %.2fs", result["duration"], time.monotonic() - start)
        return result

    app.state.engine = engine
    return app


def reaper(engine, every=FREE_TTL, leave=os._exit):
    while True:
        if engine.model is None:
            engine.refresh()
        time.sleep(every)
        engine.reap(then=lambda: _leave(leave))


def _leave(leave):
    log.info("exiting so the CUDA context goes too; systemd starts a fresh process")
    logging.shutdown()
    leave(0)


def main():
    parser = argparse.ArgumentParser(prog="diablo-stt")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8757)
    args = parser.parse_args()
    if not args.host or args.host in ("0.0.0.0", "::"):
        raise SystemExit("refusing to listen on every interface; pass the tailnet address")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if not read_token():
        raise SystemExit(f"no token at {TOKEN_PATH}; run deploy/stt-install.sh")
    import uvicorn
    app = create_app()
    threading.Thread(target=reaper, args=(app.state.engine,), daemon=True).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
