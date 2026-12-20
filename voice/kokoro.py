"""Kokoro-82M, the local voice the ears fall back to when Cartesia cannot speak.

Kokoro runs in a process of its own, diablo-kokoro.service (voice/kokoro_server.py, on
127.0.0.1:8769), never inside the ears: with torch, the misaki readers and spaCy it holds about
2 GB of memory, more than the ears' whole cap (deploy/diablo-ears.service). The server loads the model
once (the GPU when there is one, else the CPU) and keeps it, so a sentence comes back in well
under a second, about 70 ms on the desk's GPU in under a gigabyte of its memory. The ears talk
to it through Client; when the server is down, slow or fails, the line goes to Piper and the
ears stay up. Order at the desk is Cartesia, then Kokoro, then Piper (voice/tts.py).

Each persona has a Kokoro voice of her own beside her Cartesia one (hub/personas.py,
`kokoro_voice`): Diablo a British man, Milim a bright woman. Japanese runs (kana, and
Japanese script) are said by a Japanese Kokoro voice when the Japanese reader is installed,
and set into the English line the same way the Cartesia path does it (hub/speechjoin.py).

The engine is built from the official `kokoro` package and misaki; its loguru logging, the
phonemizer's word count warnings and torch's load warnings are kept out of the journal.
"""

import importlib.util
import logging
import threading
import time
import warnings

log = logging.getLogger("diablo.kokoro")

REPO = "hexgrad/Kokoro-82M"
MODEL = "kokoro-82m"
RATE = 24000
RELOAD_S = 60.0

LANGS = {"a": "a", "b": "b", "j": "j"}

for name in ("phonemizer", "misaki", "huggingface_hub"):
    logging.getLogger(name).setLevel(logging.ERROR)


def _quiet():
    try:
        from loguru import logger

        logger.remove()
        logger.disable("kokoro")
        logger.disable("misaki")
    except Exception:
        pass
    warnings.filterwarnings("ignore", module=r"torch\..*")
    warnings.filterwarnings("ignore", message=r".*(dropout|weight_norm|WeightNorm).*")


def _file(name):
    """A file of the model repo from the local Hugging Face cache, fetched once when missing. The
    cache is read first so a load makes no network call (and logs no hub warning) once the files
    are here, and works with the network down."""
    from huggingface_hub import hf_hub_download

    try:
        return hf_hub_download(repo_id=REPO, filename=name, local_files_only=True)
    except Exception:
        return hf_hub_download(repo_id=REPO, filename=name)


def has_japanese():
    """Whether the optional Japanese misaki reader packages are installed, checked without loading torch."""
    return (importlib.util.find_spec("fugashi") is not None
            and importlib.util.find_spec("unidic_lite") is not None)


class Unavailable(RuntimeError):
    """Kokoro is not installed here, or it failed to load."""


class Engine:
    """One resident model and a pipeline per language, used one line at a time."""

    def __init__(self, device=None):
        self._device = device
        self._model = None
        self._pipes = {}
        self._missing = set()
        self._voices = {}
        self._failed = None
        self._failed_at = 0.0
        self._load_lock = threading.Lock()
        self._run_lock = threading.Lock()
        self._pipe_lock = threading.Lock()

    @property
    def ready(self):
        return self._model is not None

    def _load(self):
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            if self._failed is not None and time.monotonic() < self._failed_at + RELOAD_S:
                raise Unavailable(self._failed)
            started = time.monotonic()
            try:
                _quiet()
                import torch
                from kokoro import KModel

                device = self._device or ("cuda" if torch.cuda.is_available() else "cpu")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    model = KModel(repo_id=REPO, config=_file("config.json"),
                                   model=_file("kokoro-v1_0.pth")).to(device).eval()
            except Exception as error:
                self._failed = f"{type(error).__name__}: {error}"
                self._failed_at = time.monotonic()
                log.warning("kokoro could not load, piper stays the fallback: %s", self._failed)
                raise Unavailable(self._failed) from error
            self._model = model
            log.info("kokoro loaded on %s in %.1f s", device, time.monotonic() - started)
            return model

    def warm(self, voices=()):
        """Loads the model, the English pipelines and the named voices, and says one word in
        each so the first real line runs warm; False when Kokoro cannot run here."""
        try:
            self._load()
            for lang in ("a", "b"):
                self._pipe(lang)
            for voice in voices:
                if voice and self.speaks("ja" if str(voice).startswith("j") else "en"):
                    self.say("Ready." if not str(voice).startswith("j") else "はい", voice)
            return True
        except Unavailable:
            return False
        except Exception:
            log.exception("warming kokoro failed")
            return False

    def _pipe(self, lang):
        pipe = self._pipes.get(lang)
        if pipe is not None:
            return pipe
        model = self._load()
        with self._pipe_lock:
            pipe = self._pipes.get(lang)
            if pipe is None:
                from kokoro import KPipeline

                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    pipe = KPipeline(lang_code=lang, repo_id=REPO, model=model)
                self._pipes[lang] = pipe
        return pipe

    def speaks(self, language):
        """Whether Kokoro reads this language here. Japanese needs misaki's Japanese reader, an
        extra install (misaki[ja] and unidic-lite); without it a Japanese run is said in English."""
        if not str(language).startswith("ja"):
            return True
        if "j" not in self._pipes and "j" not in self._missing:
            try:
                self._pipe("j")
            except Unavailable:
                raise
            except Exception as error:
                self._missing.add("j")
                log.info("no Japanese reader for kokoro, kana is said in English: %s", type(error).__name__)
        return "j" in self._pipes

    def say(self, text, voice, speed=1.0):
        """(16 bit PCM at RATE, [(word, start, end)]) for one run of text in one voice."""
        import numpy as np

        lang = LANGS.get(str(voice)[:1])
        if lang is None:
            raise ValueError(f"not a kokoro voice: {voice}")
        path = self._voices.get(voice)
        if path is None:
            try:
                path = self._voices.setdefault(voice, _file(f"voices/{voice}.pt"))
            except Exception as error:
                raise ValueError(f"not a kokoro voice: {voice}") from error
        chunks, words, at = [], [], 0.0
        with self._run_lock:
            pipe = self._pipe(lang)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                results = list(pipe(text, voice=path, speed=float(speed or 1.0)))
        for result in results:
            if result.audio is None:
                continue
            audio = result.audio.detach().cpu().numpy() if hasattr(result.audio, "detach") else np.asarray(result.audio)
            words.extend(_words(result.tokens or (), at))
            chunks.append(audio)
            at += len(audio) / RATE
        if not chunks:
            raise ValueError("kokoro gave no audio")
        audio = np.clip(np.concatenate(chunks), -1.0, 1.0)
        return (audio * 32767).astype("<i2").tobytes(), words


def _words(tokens, offset):
    """Kokoro's token times as words that line up with the transcript split on spaces: closing
    punctuation rides on the word before it, opening quotes and brackets on the word after."""
    out = []
    joined = False
    prefix, prefix_at = "", None
    for token in tokens:
        text = str(getattr(token, "text", "") or "")
        start, end = getattr(token, "start_ts", None), getattr(token, "end_ts", None)
        spaced = bool(str(getattr(token, "whitespace", "") or ""))
        if text.strip() and start is not None and end is not None:
            if not any(ch.isalnum() for ch in text):
                if out and joined and not prefix:
                    word, first, _ = out[-1]
                    out[-1] = (word + text, first, offset + end)
                else:
                    prefix, prefix_at = prefix + text, prefix_at if prefix_at is not None else offset + start
            elif out and joined and not prefix:
                word, first, _ = out[-1]
                out[-1] = (word + text, first, offset + end)
            else:
                out.append((prefix + text, prefix_at if prefix else offset + start, offset + end))
                prefix, prefix_at = "", None
        joined = not spaced
    return out


URL = "http://127.0.0.1:8769"
DOWN_S = 30.0
JA_S = 300.0


class Client:
    """The ears' side: the same say and speaks as Engine, over HTTP to diablo-kokoro. Every
    failure raises Unavailable, which sends the line to Piper."""

    def __init__(self, url=URL, clock=time.monotonic):
        self.url = url.rstrip("/")
        self._clock = clock
        self._down_until = 0.0
        self._ja = None
        self._ja_at = 0.0
        self.ready = False

    def _down(self, error):
        if self._clock() >= self._down_until:
            log.warning("the kokoro server did not answer (%s), piper speaks for %d s",
                        type(error).__name__ if not isinstance(error, str) else error, int(DOWN_S))
        self._down_until = self._clock() + DOWN_S
        self.ready = False
        raise Unavailable(str(error))

    def _post(self, path, body, timeout, down=True):
        """The server's answer. Only a server that cannot be reached is marked down; a failed
        line (an unknown voice, a load still failing) costs that line alone."""
        import httpx

        if self._clock() < self._down_until:
            raise Unavailable("kokoro server down")
        try:
            response = httpx.post(self.url + path, json=body, timeout=httpx.Timeout(timeout, connect=0.5))
        except (httpx.ConnectError, httpx.TimeoutException) as error:
            if down:
                self._down(error)
            raise Unavailable(type(error).__name__) from error
        except httpx.HTTPError as error:
            raise Unavailable(type(error).__name__) from error
        if response.status_code >= 400:
            log.warning("kokoro %s answered %s: %s", path, response.status_code, response.text[:120])
            raise Unavailable(f"{path} answered {response.status_code}: {response.text[:120]}")
        return response

    def speaks(self, language):
        """Whether the server reads Japanese, asked again every JA_S so a reader installed later
        is found without restarting the ears."""
        if not str(language).startswith("ja"):
            return True
        if self._ja is None or self._clock() >= self._ja_at + JA_S:
            try:
                self._ja = bool(self._post("/health", {}, 3.0, down=False).json().get("ja"))
            except (Unavailable, ValueError):
                self._ja = False
            self._ja_at = self._clock()
        return self._ja

    def say(self, text, voice, speed=1.0):
        import json

        response = self._post("/say", {"text": text, "voice": voice, "speed": float(speed or 1.0)}, 25.0)
        self.ready = True
        words = [tuple(w) for w in json.loads(response.headers.get("x-words") or "[]")]
        return response.content, words

    def warm(self, voices=()):
        try:
            self._post("/warm", {"voices": list(voices)}, 120.0, down=False)
            self.ready = True
            return True
        except Exception as error:
            log.info("kokoro server not warmed: %s", error)
            return False


ENGINE = Client()


def warm(voices=()):
    """Asks the server to load the voices in the background, so the first fallback line runs warm."""
    thread = threading.Thread(target=ENGINE.warm, args=(tuple(voices),), name="kokoro-warm", daemon=True)
    thread.start()
    return thread
