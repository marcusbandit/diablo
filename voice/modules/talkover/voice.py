"""Whose voice it is, from half a second of it on.

The voiceprint the ears wake by (resemblyzer) needs over a second to be worth anything, and a "stop" is over by
then. This one is CAM++ (3D-Speaker, trained on VoxCeleb, Apache 2.0) on onnxruntime, one thread, about 50 ms for
1.6 s of speech and 30 MB on disk. On 0.8 s of the owner and of 40 strangers it is wrong 1.8% of the time where
resemblyzer is 5.5% (docs/ears.md, Talking over him).

A single word is too short even for that, so it is judged by both of MODELS (takes.py): this one and ERes2NetV2, of
3D-Speaker too and trained on 200,000 other voices, about 40 ms for a word. They are wrong about different words.

The owner's print of each is the mean over his dictations and is made once, by enrol(). It never leaves the box.
"""

import functools
import logging
import os
import threading
from pathlib import Path

import numpy as np

log = logging.getLogger("diablo.talkover")

RATE = 16000
FOLDER = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "diablo" / "talkover"
MODELS = "voice", "words"
CLIPS = 60
CLIP_S = 4.0
FEWEST = 10
WINDOW, HOP, SIZE, MELS = 400, 160, 512, 80
_lock = threading.Lock()


@functools.cache
def _filters():
    def mel(hz):
        return 1127.0 * np.log(1.0 + hz / 700.0)

    edges = np.linspace(mel(20.0), mel(RATE / 2), MELS + 2)
    bins = mel(np.arange(SIZE // 2) * RATE / SIZE)
    weights = np.zeros((MELS, SIZE // 2 + 1), dtype=np.float32)
    for row in range(MELS):
        low, middle, high = edges[row:row + 3]
        weights[row, :SIZE // 2] = np.maximum(0.0, np.minimum((bins - low) / (middle - low), (high - bins) / (high - middle)))
    return weights.T, (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(WINDOW) / (WINDOW - 1))) ** 0.85


def features(audio):
    """Kaldi's log mel filterbank of it, each band about its own mean, which is what the model was trained on."""
    weights, taper = _filters()
    audio = np.asarray(audio, dtype=np.float64) * 32768.0
    frames = np.lib.stride_tricks.sliding_window_view(audio, WINDOW)[::HOP]
    frames = frames - frames.mean(axis=1, keepdims=True)
    frames = np.concatenate([frames[:, :1] * 0.03, frames[:, 1:] - 0.97 * frames[:, :-1]], axis=1) * taper
    power = np.abs(np.fft.rfft(frames, SIZE)) ** 2
    mels = np.log(np.maximum(power @ weights, 1.19e-7)).astype(np.float32)
    return mels - mels.mean(axis=0)


@functools.cache
def _session(path):
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    return onnxruntime.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def model(name=MODELS[0]):
    return FOLDER / f"{name}.onnx"


def print_file(name=MODELS[0]):
    return FOLDER / ("his.npy" if name == MODELS[0] else f"his-{name}.npy")


def embed(audio, name=MODELS[0]):
    """The unit voiceprint of the audio, or None for less than a fifth of a second."""
    if len(audio) < RATE // 5:
        return None
    with _lock:
        session = _session(model(name))
        found = session.run(None, {session.get_inputs()[0].name: features(audio)[None]})[0][0]
    return found / (float(np.linalg.norm(found)) + 1e-9)


def his(name=MODELS[0]):
    """The owner's print, or None before enrol()."""
    try:
        return np.load(print_file(name))
    except (OSError, ValueError):
        return None


def mean(prints):
    middle = np.mean(np.stack(prints), axis=0)
    return middle / (float(np.linalg.norm(middle)) + 1e-9)


def missing():
    """The models that are here and the owner has no print of yet."""
    return [name for name in MODELS if model(name).exists() and not print_file(name).exists()]


def ready():
    """Whether a word alone can be told by all of the models."""
    return all(model(name).exists() and print_file(name).exists() for name in MODELS)


def rest():
    """Lets go of the models, which are read again when they are next asked."""
    with _lock:
        _session.cache_clear()


def enrol(clips=None, names=MODELS):
    """Makes the owner's print of each model from his dictations, cleaned as the mic is. The number of clips they are made
    of, 0 when there are too few to go by."""
    clips = [clip for clip in (dictated() if clips is None else clips) if len(clip) >= RATE // 5]
    if len(clips) < FEWEST:
        return 0
    for name in names:
        _keep([embed(clip, name) for clip in clips], print_file(name))
    return len(clips)


def _keep(prints, path):
    middle = mean(prints)
    near = np.stack(prints) @ middle
    middle = mean([each for each, score in zip(prints, near) if score >= np.percentile(near, 20)])
    FOLDER.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new.npy")
    np.save(fresh, middle.astype(np.float32))
    os.replace(fresh, path)


def enrol_soon():
    try:
        made = enrol(names=missing())
        log.info("the owner's voice learned from %d dictations" if made else "too few dictations to learn the owner's voice from", *([made] if made else []))
    except Exception:
        log.exception("the owner's voice could not be learned from his dictations")


def dictated():
    """The first seconds of the owner's clearest dictations of late, one after the other."""
    from ... import dictation, wake
    from ...denoise import clean

    index = dictation.load_index()["clips"]
    good = [name for name, entry in index.items() if dictation.usable(entry) and entry.get("seconds", 0) >= CLIP_S and not dictation.held(name)]
    good = sorted(good)[-10 * CLIPS:]
    for name in sorted(good, key=lambda name: index[name].get("voice", 0), reverse=True)[:CLIPS]:
        try:
            yield clean(wake.read_wav(dictation.CLIPS / name)[int(0.3 * RATE):int((CLIP_S + 0.3) * RATE)])
        except (OSError, ValueError, EOFError) as error:
            log.info("a dictation could not be read for the print: %s", error)
