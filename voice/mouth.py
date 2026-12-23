"""Diablo's mouth while he speaks: which drawn mouth shows at each moment of a clip.

The timing is measured from the audio, not taken from the speech service. Cartesia does send
sound timestamps, but inside a word it only splits the time evenly, and even its word edges
miss the audio by 40 to 130 ms (measured 2026-11-11, issue #227). So the known text is aligned
against the clip itself with a phoneme CTC model (wav2vec2 trained on espeak sounds), which
finds where each sound starts. When the model is missing or the clip has no text (a cached
acknowledgement), the mouth follows the loudness of the clip instead: still in sync, only
three shapes. Japanese, also a word of it inside an English line, is timed mora by mora with one
mouth for each (voice/morae.py).

A track is a list of (seconds from clip start, shape). While a clip plays, the track sits in
~/.local/state/diablo/mouth.json with the wall clock time the sound starts, and the faces
play it against their own clock.

The shapes are Marcus's drawings in assets/faces/mouths/<shape>/: rest (m b p, silence),
open (vowels), mid (s t k n and most consonants), fv, oo (w r oo), l (l th), ee (ee y), h.
"""
import base64
import difflib
import io
import itertools
import json
import logging
import os
import re
import select
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

from hub import pronunciation, saying

from . import morae, state as vstate

log = logging.getLogger("diablo.mouth")
logging.getLogger("phonemizer").setLevel(logging.ERROR)

TRACK_FILE = vstate.STATE_DIR / "mouth.json"
MODEL = "facebook/wav2vec2-lv-60-espeak-cv-ft"
RETRY = 300            # seconds before a failed model load is tried again
# The worker runs in a scope of its own beside the ears (voice/state.py, own_scope): about 900 MB with the aligner on the GPU.
WORKER_MEMORY = "1800M"
IDLE = float(os.environ.get("DIABLO_MOUTH_IDLE", "300"))
LONGEST_SOUND = 0.22   # a sound with no next one closes after this, so pauses fall back to rest
VOICE_GONE = {"open": 0.14, "ee": 0.14, "oo": 0.14, "rest": LONGEST_SOUND}  # how long its last sound is heard
CONSONANT_GONE = 0.08
FRAME = 0.04           # loudness fallback resolution

VOWELS = set("aɑæʌɔoɒɐəɛeɪɜᵻäɤ")
# The languages Marcus speaks, as espeak names the one that reads their Latin letters. Japanese script
# is read by voice/morae.py in all of them: espeak spells it out, "Japanese letter" for every kana.
LANGS = {"en": "en-us", "da": "da", "es": "es", "ja": "en-us"}
_PUNCTUATION = ".,!?;:\"'()、。！？「」『』…"


def shape(phone):
    """One espeak/IPA sound to the drawn mouth that says it."""
    p = phone.replace("ː", "").replace("ˈ", "").replace("ˌ", "")
    if p in ("m", "b", "p", "β", ""):
        return "rest"
    if p in ("f", "v", "ʋ"):
        return "fv"
    if p in ("w", "u", "ʊ", "ɹ", "r", "ɚ", "ɝ", "ʊɹ", "y", "ʏ", "ø", "œ", "ɶ", "ʉ", "o̞"):
        return "oo"
    if p in ("l", "θ", "ð", "ɫ", "ʎ"):
        return "l"
    if p in ("j", "i", "ɯ", "ɯᵝ", "ɨ"):
        return "ee"
    if p == "h":
        return "h"
    if p[0] in VOWELS:
        return "open"
    return "mid"


def _pcm(wav_bytes):
    """Mono float samples and the rate, from WAV bytes. Streamed WAVs carry a bogus length,
    so the samples are read from what is actually there."""
    with wave.open(io.BytesIO(wav_bytes)) as handle:
        rate, width, channels = handle.getframerate(), handle.getsampwidth(), handle.getnchannels()
        handle.rewind()
        raw = handle.readframes(handle.getnframes())
    if width != 2:
        raise ValueError("only 16 bit audio")
    samples = np.frombuffer(raw[: len(raw) // (2 * channels) * 2 * channels], dtype="<i2").astype(np.float32) / 32768
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(1)
    return samples, rate


def pcm_of(wav_bytes):
    """Mono 16 bit samples as bytes and the rate, from WAV bytes."""
    samples, rate = _pcm(wav_bytes)
    return np.clip(np.rint(samples * 32768), -32768, 32767).astype("<i2").tobytes(), rate


def at_rate(pcm, rate, wanted):
    """16 bit samples at another rate, in between the ones there are."""
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    places = np.arange(0, len(samples), rate / wanted)
    return np.interp(places, np.arange(len(samples)), samples).astype("<i2").tobytes()


def seconds(wav_bytes):
    """The clip's length from its header, bounded by the bytes present (streamed WAVs claim a
    day of audio), without decoding the samples."""
    try:
        with wave.open(io.BytesIO(wav_bytes)) as handle:
            rate = handle.getframerate()
            frame = handle.getnchannels() * handle.getsampwidth()
            return min(handle.getnframes() / rate, len(wav_bytes) / (rate * frame))
    except (wave.Error, EOFError, ValueError, ZeroDivisionError):
        return 0.0


def by_loudness(wav_bytes):
    """Mouth from loudness alone: rest, mid or open every 40 ms. Always in sync, few shapes."""
    try:
        samples, rate = _pcm(wav_bytes)
    except (wave.Error, EOFError, ValueError):
        return []
    step = int(rate * FRAME)
    if step <= 0 or len(samples) < step:
        return []
    frames = samples[: len(samples) // step * step].reshape(-1, step)
    rms = np.sqrt((frames ** 2).mean(1))
    peak = np.percentile(rms, 95) or 1.0
    level = rms / peak
    track, last = [], None
    for i, v in enumerate(level):
        s = "open" if v > 0.55 else "mid" if v > 0.18 else "rest"
        if s != last:
            track.append((round(i * FRAME, 3), s))
            last = s
    return track


def _pretrained(cls, **kwargs):
    """From the local cache without a network call; the hub only when the cache has no copy.
    Transformers otherwise asks the hub for a safetensors copy in a thread of its own, even
    for a cached model."""
    os.environ.setdefault("DISABLE_SAFETENSORS_CONVERSION", "1")
    try:
        return cls.from_pretrained(MODEL, local_files_only=True, **kwargs)
    except OSError:
        log.info("%s is not cached yet, fetching it", MODEL)
        return cls.from_pretrained(MODEL, **kwargs)


def _cuda_dtype(torch):
    if hasattr(torch.cuda, "is_bf16_supported") and torch.cuda.is_bf16_supported():
        return torch.bfloat16
    return torch.float16


class Aligner:
    """Finds where each sound of a known sentence starts in its audio. Loads the model once,
    on first use, on the GPU when there is one."""

    def __init__(self):
        self._lock = threading.Lock()
        self._ready = None   # None: not tried yet, False: unavailable until _retry_at
        self._retry_at = 0.0
        self._dtype = None

    def _load(self):
        """Call with the lock held. A failed load is tried again after RETRY seconds, so a
        busy GPU or an unreachable model hub at boot does not cost the mouth for good."""
        if self._ready or (self._ready is False and time.monotonic() < self._retry_at):
            return self._ready
        try:
            import torch
            from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

            started = time.monotonic()
            self._torch = torch
            self._proc = _pretrained(Wav2Vec2Processor)
            if not torch.cuda.is_available():
                # on the CPU a sentence takes most of a second, which a reply would wait for
                raise RuntimeError("no GPU for the mouth aligner")
            self._device = "cuda"
            self._dtype = _cuda_dtype(torch)
            self._model = _pretrained(Wav2Vec2ForCTC, torch_dtype=self._dtype).eval().to(self._device)
            self._vocab = self._proc.tokenizer.get_vocab()
            self._blank = self._proc.tokenizer.pad_token_id
            with torch.inference_mode():  # the first pass on a GPU pays its warm-up, here and not in a reply
                self._model(torch.zeros(1, 16000, device=self._device, dtype=self._dtype))
            morae.warm()
            self._ready = True
            log.info("mouth aligner ready on %s (%s) in %.1f s", self._device, self._dtype, time.monotonic() - started)
        except Exception:
            log.exception("mouth aligner unavailable, mouths follow loudness")
            self._ready = False
            self._retry_at = time.monotonic() + RETRY
        return self._ready

    def _phone(self, phone):
        """espeak's spelling of a sound as the model's vocabulary has it, or None. Danish
        writes the stød as a mark in front of the vowel and uses a Greek epsilon."""
        phone = phone.replace("ε", "ɛ")
        if phone not in self._vocab and phone[:1] in ("?", "ʔ"):
            phone = phone[1:]
        return phone if phone in self._vocab else None

    def _phonemes(self, word, espeak):
        """espeak's sounds for a word. The tokenizer never notes which language its reader was last
        switched to, so without this one Danish line left every English one after it read as Danish."""
        tokenizer = self._proc.tokenizer
        if tokenizer.phonemizer_lang != espeak:
            tokenizer.init_backend(espeak)
            tokenizer.phonemizer_lang = espeak
        return tokenizer.phonemize(word, phonemizer_lang=espeak).split()

    def _targets(self, text, lang="en"):
        """The sounds to find, for each the index of its word in morae.cut(text), and for each the mora
        sound it is (morae.Sound), or None for one that is not Japanese."""
        ids, words, beats = [], [], []
        shown, pieces = text.split(), morae.cut(text)
        first = {token: i for i, (_, token) in reversed(list(enumerate(pieces)))}
        espeak = LANGS.get(lang, "en-us")

        def add(index, phone, beat=None):
            phone = self._phone(phone)
            if phone:
                ids.append(self._vocab[phone])
                words.append(index)
                beats.append(beat)

        for token, word in enumerate(as_said(text, lang)):
            index = first[token]
            counted = lang == "ja" and morae.number(word)
            if not morae.japanese(word) and not counted:
                word = word.strip(_PUNCTUATION)
                for phone in self._phonemes(word, espeak) if word else []:
                    add(index, phone)
                continue
            said = [(is_japanese, morae.read(part) if is_japanese else part)
                    for is_japanese, part in ([(True, word)] if counted else morae.runs(word))]
            whose, at = morae.whose(shown[token], "".join(part for _, part in said)), 0
            for is_japanese, part in said:
                if is_japanese:
                    begins = morae.begins(part)
                    for beat in morae.sounds(part):
                        add(index + whose[at + begins[beat.mora]], beat.phone, beat)
                elif any(c.isalnum() for c in part):
                    for phone in self._phonemes(part.strip(_PUNCTUATION), espeak):
                        add(index + whose[at + next(i for i, c in enumerate(part) if c.isalnum())], phone)
                at += len(part)
        return ids, words, beats

    def _viterbi(self, logp, ids):
        """CTC forced alignment over the blank-interleaved targets: the frame each target first wins."""
        ext = [self._blank]
        for i in ids:
            ext += [i, self._blank]
        frames, states = logp.shape[0], len(ext)
        if frames < len(ids):
            return None
        neg = -1e30
        skip = np.array([s >= 2 and ext[s] != self._blank and ext[s] != ext[s - 2] for s in range(states)])
        score = np.full(states, neg)
        score[0], score[1] = logp[0, ext[0]], logp[0, ext[1]]
        back = np.zeros((frames, states), dtype=np.int8)
        emit = logp[:, ext]
        for t in range(1, frames):
            stay = score
            step = np.concatenate([[neg], score[:-1]])
            jump = np.where(skip, np.concatenate([[neg, neg], score[:-2]]), neg)
            options = np.stack([stay, step, jump])
            choice = options.argmax(0)
            score = options[choice, np.arange(states)] + emit[t]
            back[t] = choice
        if max(score[states - 1], score[states - 2]) < neg / 2:
            return None  # no path fits: too few frames for these sounds
        s = states - 1 if score[states - 1] > score[states - 2] else states - 2
        starts = {}
        for t in range(frames - 1, -1, -1):
            if s % 2 == 1:
                starts[s // 2] = t
            s -= int(back[t, s])
        return [starts.get(i) for i in range(len(ids))]

    def warm(self):
        with self._lock:
            return self._load()

    def measure(self, text, wav_bytes, lang="en", load=True):
        """(mouth cues, start of each word in text.split() or None, the same for morae.cut(text)), or None
        when the clip cannot be measured. `lang` is one of LANGS. With load False a model that is not ready
        is never waited for: it loads in the background and this clip follows the loudness, so
        a reply never stalls on a load or a retry."""
        if not load and self._ready is not True:
            if text:
                warm()
            return None
        with self._lock:
            if not text or not self._load():
                return None
            try:
                samples, rate = _pcm(wav_bytes)
                at16 = np.interp(np.arange(0, len(samples), rate / 16000), np.arange(len(samples)), samples).astype(np.float32)
                ids, word_of, beats = self._targets(text, lang)
                if not ids or len(at16) < 1600:
                    return None
                torch = self._torch
                with torch.inference_mode():
                    x = self._proc(at16, sampling_rate=16000, return_tensors="pt").input_values.to(
                        self._device, dtype=self._dtype or torch.float32)
                    logp = torch.log_softmax(self._model(x).logits[0].float(), -1).cpu().numpy()
                starts = self._viterbi(logp, ids)
                if starts is None:
                    return None
                per = len(at16) / 16000 / logp.shape[0]
                tokens = self._proc.tokenizer.convert_ids_to_tokens(ids)
                timed = [(f * per, shape(tok), beat) for f, tok, beat in zip(starts, tokens, beats) if f is not None]
                piece_starts = [None] * len(morae.cut(text))
                for f, w in zip(starts, word_of):
                    if f is not None and piece_starts[w] is None:
                        piece_starts[w] = round(f * per, 3)
                return closed(mixed(timed)), morae.by_token(text, piece_starts), piece_starts
            except Exception:
                log.exception("aligning a clip failed, this one follows loudness")
                return None


def mixed(timed):
    """[(start, shape)] from the sounds of a line, [(start, shape, morae.Sound or None), ...]: each stretch
    of Japanese at the pace of its morae, every other sound as it is."""
    out = []
    for is_japanese, group in itertools.groupby(enumerate(timed), key=lambda item: item[1][2] is not None):
        group = list(group)
        if not is_japanese:
            out += [(at, s) for _, (at, s, _) in group]
            continue
        after = group[-1][0] + 1
        until = timed[after][0] if after < len(timed) else None
        out += morae.paced([(at, beat.shape, beat.weight, beat.long) for _, (at, _, beat) in group], until)
    return out


def closed(timed):
    """Mouth cues from the sounds, [(start, shape), ...]: one wherever the shape changes, and a rest after
    every sound with no next one soon. That rest has a third value, when her voice is gone, which is
    before the mouth closes: the mouth drawn on the face shows from there (presence/headface.js). A rest without
    it is an m, b or p, which closes the lips while it is heard."""
    cues, last = [], None
    for i, (at, s) in enumerate(timed):
        if s != last:
            cues.append((round(at, 3), s))
            last = s
        if i + 1 == len(timed) or timed[i + 1][0] - at > LONGEST_SOUND:
            cues.append((round(at + LONGEST_SOUND, 3), "rest", round(at + VOICE_GONE.get(s, CONSONANT_GONE), 3)))
            last = None
    return cues


class WorkerAligner:
    """Runs the CUDA mouth aligner in a child process that exits after IDLE seconds of silence,
    so the ears hold zero VRAM and none of PyTorch/transformers while waiting between turns."""

    def __init__(self, idle=None, spawn=None):
        self._lock = threading.Lock()
        self._ready = None
        self._retry_at = 0.0
        self._proc = None
        self._idle = IDLE if idle is None else idle
        self._spawn = spawn

    def _alive(self):
        return self._proc is not None and self._proc.poll() is None

    def _drop(self):
        proc, self._proc = self._proc, None
        self._ready = None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        except OSError:
            pass

    def _request(self, payload):
        line = (json.dumps(payload) + "\n").encode("utf-8")
        self._proc.stdin.write(line)
        self._proc.stdin.flush()
        raw = self._proc.stdout.readline()
        if not raw:
            raise EOFError("mouth worker closed")
        return json.loads(raw)

    def _load(self):
        """Call with the lock held."""
        if self._ready and self._alive():
            return True
        if self._ready and not self._alive():
            self._drop()
        if self._ready is False and time.monotonic() < self._retry_at:
            return False
        try:
            if self._spawn is not None:
                self._proc = self._spawn()
            else:
                env = {**os.environ, "DIABLO_MOUTH_IDLE": str(self._idle)}
                self._proc = subprocess.Popen(
                    vstate.own_scope([sys.executable, "-m", "voice.mouth", "--worker"], "diablo-mouth", WORKER_MEMORY),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                )
            reply = self._request({"op": "warm"})
            if not reply.get("ok"):
                raise RuntimeError(reply.get("error") or "mouth worker unavailable")
            self._ready = True
            return True
        except Exception:
            log.exception("mouth worker unavailable, mouths follow loudness")
            self._drop()
            self._ready = False
            self._retry_at = time.monotonic() + RETRY
            return False

    def warm(self):
        with self._lock:
            return self._load()

    def close(self):
        with self._lock:
            self._drop()

    def measure(self, text, wav_bytes, lang="en", load=True):
        if not load and (self._ready is not True or not self._alive()):
            if text:
                warm()
            return None
        with self._lock:
            if not text:
                return None
            for attempt in range(2):
                if not self._load():
                    return None
                try:
                    reply = self._request({
                        "op": "measure", "text": text, "lang": lang,
                        "wav": base64.b64encode(wav_bytes).decode("ascii"),
                    })
                    res = reply.get("result")
                    if res is None:
                        return None
                    cues, word_starts, piece_starts = res
                    return [tuple(c) for c in cues], word_starts, piece_starts
                except (EOFError, BrokenPipeError, OSError, ValueError):
                    self._drop()
                    if not load or attempt:
                        return None
                except Exception:
                    log.exception("aligning a clip failed, this one follows loudness")
                    return None
        return None


_aligner = Aligner() if os.environ.get("DIABLO_MOUTH_INPROC") == "1" else WorkerAligner()


def close():
    """Stops any running mouth aligner worker process."""
    if hasattr(_aligner, "close"):
        _aligner.close()


def as_said(text, lang="en"):
    """The words of text.split(), with Japanese as the voice was given it: an English reply's romaji and
    listed readings as kana (hub/pronunciation.py). Every other word stays as written. A reading of several
    words, or for several, sits on the first of them."""
    shown = text.split()
    if lang != "en":
        return shown
    try:
        said = pronunciation.whole(text).split()
    except ValueError:
        return shown
    out, calm = list(shown), saying.calm(text).split()
    if len(calm) != len(shown):
        calm = shown
    for tag, a, b, c, d in difflib.SequenceMatcher(a=calm, b=said, autojunk=False).get_opcodes():
        if tag != "replace" or not morae.japanese("".join(said[c:d])):
            continue
        if b - a == d - c:
            out[a:b] = [new if morae.japanese(new) else old for old, new in zip(shown[a:b], said[c:d])]
        else:
            out[a:b] = [" ".join(said[c:d])] + [""] * (b - a - 1)
    return out


def spaced(text, lang):
    """Japanese runs its words together; a space after each 、 and 。 gives the clauses and the
    aligner something to count as words."""
    if lang != "ja":
        return text
    return re.sub(r"([、。！？])\s*", r"\1 ", text).strip()


def face_for(text, wav_bytes, looks=None, lang="en", load=True):
    """The whole face track for a clip: {"mouth": cues, "eyes": cues, "starts": where each word of
    text.split() starts, or None when the clip was not measured, "pieces": the same for morae.cut(text), which
    cuts Japanese into words}. `looks` is one eye
    look per clause (voice/eyes.py); without them the eyes stay neutral. `lang` is one of
    LANGS; Japanese text should have gone through spaced() first. `load` as in measure()."""
    from . import eyes

    measured = _aligner.measure(text, wav_bytes, lang, load) if text else None
    mouth_cues, word_starts, pieces = measured if measured else (by_loudness(wav_bytes), None, None)
    duration = seconds(wav_bytes)
    looks = looks or [eyes.NEUTRAL] * len(eyes.clauses(text))
    return {"mouth": mouth_cues, "eyes": eyes.cues(text, looks, word_starts, duration) if text else [],
            "starts": word_starts, "pieces": pieces}


def rough(text, wav_bytes, duration):
    """The face track of a line still being made, from the sound so far, with the eyes laid over the length
    it is expected to have."""
    from . import eyes

    looks = [eyes.NEUTRAL] * len(eyes.clauses(text))
    return {"mouth": by_loudness(wav_bytes), "eyes": eyes.cues(text, looks, None, duration) if text else [],
            "starts": None, "pieces": None}


_warming = []


def warm():
    """Loads the model in the background so the first reply does not wait for it. Returns the
    thread, so a caller can wait for it to finish; one already loading is returned again."""
    if _warming and _warming[0].is_alive():
        return _warming[0]
    thread = threading.Thread(target=_aligner.warm, name="mouth-warm", daemon=True)
    _warming[:] = [thread]
    thread.start()
    return thread


def _write(payload):
    try:
        TRACK_FILE.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile("w", dir=TRACK_FILE.parent, delete=False, prefix=".mouth")
        handle.write(json.dumps(payload))
        handle.close()
        os.replace(handle.name, TRACK_FILE)
    except OSError:
        pass


def playing(track, duration, latency=0.0, at=None):
    """The faces play `track` from `at`, the wall clock time its first sample is heard, or from
    now plus the player's start delay when that is not known. `track` is a face track from
    face_for, or a bare list of mouth cues. "feelings" is what the face shows through it (hub/feelings.py)."""
    face = track if isinstance(track, dict) else {"mouth": track or [], "eyes": []}
    start = at if at is not None else time.time() + latency
    _write({"start": round(start, 3), "duration": round(duration, 3),
            "cues": face.get("mouth") or [], "eyes": face.get("eyes") or [],
            "feelings": face.get("feelings") or []})


def stopped():
    _write({"start": 0, "duration": 0, "cues": [], "eyes": [], "feelings": []})


def _worker_main(idle=None, stdin=None, stdout=None, aligner=None):
    """Line-delimited JSON RPC loop for WorkerAligner; exits cleanly after `idle` seconds quiet."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)
    idle = IDLE if idle is None else idle
    inp = sys.stdin.buffer if stdin is None else stdin
    out = sys.stdout.buffer if stdout is None else stdout
    engine = Aligner() if aligner is None else aligner
    fd = None
    try:
        fd = inp.fileno()
    except (OSError, AttributeError, io.UnsupportedOperation):
        fd = None
    while True:
        if idle > 0 and fd is not None:
            ready, _, _ = select.select([fd], [], [], idle)
            if not ready:
                log.info("mouth worker exiting after %.0f s idle", idle)
                return 0
        raw = inp.readline()
        if not raw:
            return 0
        try:
            req = json.loads(raw)
        except ValueError:
            out.write(b'{"ok": false, "error": "bad json"}\n')
            out.flush()
            continue
        op = req.get("op")
        if op == "warm":
            ok = bool(engine.warm())
            out.write((json.dumps({"ok": ok}) + "\n").encode("utf-8"))
            out.flush()
            if not ok:
                return 1
        elif op == "measure":
            try:
                wav = base64.b64decode(req.get("wav") or "")
                res = engine.measure(req.get("text") or "", wav, req.get("lang") or "en", load=True)
                payload = {"ok": True, "result": [list(res[0]), res[1], res[2]] if res is not None else None}
            except Exception as error:
                log.exception("mouth worker measure failed")
                payload = {"ok": False, "error": type(error).__name__, "result": None}
            out.write((json.dumps(payload) + "\n").encode("utf-8"))
            out.flush()
        else:
            out.write(b'{"ok": false, "error": "unknown op"}\n')
            out.flush()


if __name__ == "__main__":
    if "--worker" in sys.argv[1:]:
        vstate.give_way()
        sys.exit(_worker_main())
