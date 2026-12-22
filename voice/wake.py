"""His name as a wake word: a small model trained on Marcus saying "Diablo".

openWakeWord turns 16 kHz audio into one 96 number embedding every 80 ms. The model here
reads the last 16 of those, about 1.3 s, and says how much they sound like Marcus calling
him. It runs on the raw audio, before any speech to text, so a word that merely transcribes
as "diablo" can never wake him.

Training data, all under DATA:
- samples/pos: Marcus saying the name, one short WAV each, recorded by `diablo-ears train`
- samples/speech: Marcus reading a passage full of near misses (diabolical, Pablo, viable)
- samples/room: the room with nobody talking, and the breaks between names in a setup
- samples/live-pos, samples/live-neg: wakes from everyday use, his real calls and misfires,
  labelled by what followed (voice/ears.py wake_label), and near misses he judged himself
  (voice/modules/nearmiss/nearmiss.py)
- samples/voices: near misses of the name said by many synthetic voices (synth_voices)
- acav_head.bin: about 850 hours of other speech, music and noise as ready features, the
  first 2.4M rows of openWakeWord's public ACAV100M set, used as negatives
- validation_set_features.npy: about 11 hours more of the same, never trained on. The
  threshold is the lowest one that fires zero times across it, plus a margin.

The speaker check is a second, separate gate: a resemblyzer voiceprint of the wake clip
against the average of Marcus's own wake recordings.

Each name is its own Word with its own takes and model: Diablo's live straight under DATA, as
they always have, and Milim's under DATA/milim. The ears run every trained one on the same
audio (Detector) and know which name fired. Each name's takes train the other as a near miss.
"""

import io
import itertools
import json
import logging
import random
import time
import wave
import zlib
from pathlib import Path

import numpy as np

from . import voiceid

log = logging.getLogger("diablo.wake")

RATE = 16000
CHUNK = 1280
CLIP_S = 2.0
FRAMES = 16
DATA = Path.home() / ".local/share/diablo/wake"
SAMPLES = DATA / "samples"
MODEL = DATA / "diablo.onnx"
META = DATA / "diablo.json"
ACAV = DATA / "acav_head.bin"
VALIDATION = DATA / "validation_set_features.npy"
ACAV_URL = (
    "https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main/"
    "openwakeword_features_ACAV100M_2000_hrs_16bit.npy"
)
VALIDATION_URL = (
    "https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main/"
    "validation_set_features.npy"
)
ACAV_ROWS = 2_400_000
# Two frames over the threshold in a row, 160 ms, before a wake counts.
PATIENCE = 2
# After a wake, 2 s of frames that cannot wake again.
REFRACTORY = 25
PATIENCES = (PATIENCE, 3, 4, 5)
# No model runs under THRESHOLD_MIN. It goes higher when the audio it is checked on needs that: by
# MARGIN_LOGIT over the highest moment there, on the raw score, which still tells 0.999 from 0.9999.
THRESHOLD_MIN, THRESHOLD_MAX = 0.97, 0.99999
MARGIN_LOGIT = 0.15
# Models averaged into one. What each gets wrong by chance differs, so the average keeps the name
# and loses most of the false wakes.
NETS = 3
# Rounds of hard negatives: train, find the windows it likes most, train again with those weighted in.
ROUNDS = 2
MINED_ACAV, MINED_TALK = 10_000, 600
# His dictations train as negatives every 2nd window, 0.16 s apart.
TALK_STRIDE = 2
TALK_PRINT = DATA / "talk.npy"
TALK_FLOOR = 0.62

CONFUSABLES = [
    "diabolical", "the fable", "Pablo", "Diana", "viable", "dial up", "tableau",
    "the bubble", "diagram", "Diego", "the able one",
    "dia de los muertos", "deal though", "D A blow", "Fabio", "via blog",
]
MILIM_CONFUSABLES = [
    "Emily", "Millie", "milk", "Melissa", "my limb", "Milan", "Miriam", "the lime", "mellem",
    "Malin", "Selim", "Willem", "film", "mill him", "Mimi", "a limb", "Kim", "medium",
    "million", "a million", "millions", "William", "Williams", "Miller", "Merlin", "Marilyn", "Marlene",
    "Mulan", "melon", "Milo", "Mila", "Molly", "slim", "Liam", "helium", "minimum", "minimal",
    "mini", "milliseconds", "millimeters", "military", "millennium", "middle", "meaning",
    "mealtime", "my limit", "the limit", "mainly", "mean him", "meet him", "beat him", "kill him",
    "feel him", "feel them", "fill him in", "tell him", "tell them", "with him", "need him", "meal", "meals",
    "mail", "mailing list", "mail him", "mail them", "smile", "family", "females", "Salim",
    "Karim", "malware", "mellow", "Millicent", "my lame", "animal", "animals", "Melanie", "emblem",
    "problem", "ceiling", "feeling", "healing", "dealing", "mining", "morning", "milling", "building",
    "willing", "Berlin", "Dublin", "Kremlin", "gremlin", "dream", "cream", "team", "me and him",
    "really him", "millet", "skillet", "vellum", "asylum", "Colin", "Melvin", "Malcolm", "Malik",
]


class Word:
    """One wake word: where its takes, model and voiceprint live. Paths are read from the module
    each time, so Diablo's follow DATA, SAMPLES, MODEL and META wherever they point."""

    def __init__(self, name, confusables):
        self.name = name
        self.confusables = confusables

    def _root(self):
        return DATA / self.name

    @property
    def samples(self):
        return SAMPLES if self.name == "diablo" else self._root() / "samples"

    @property
    def model(self):
        return MODEL if self.name == "diablo" else self._root() / f"{self.name}.onnx"

    @property
    def meta_path(self):
        return META if self.name == "diablo" else self._root() / f"{self.name}.json"

    @property
    def speaker_print(self):
        return (DATA if self.name == "diablo" else self._root()) / "speaker.npy"

    def __repr__(self):
        return f"Word({self.name})"


WORDS = {"diablo": Word("diablo", CONFUSABLES), "milim": Word("milim", MILIM_CONFUSABLES)}


def word_of(word=None):
    """The Word for a name or a Word, Diablo when None. Raises KeyError for an unknown name."""
    if isinstance(word, Word):
        return word
    return WORDS[str(word or "diablo").strip().lower()]


# ---------------------------------------------------------------- audio helpers

def read_wav(path):
    with wave.open(str(path)) as handle:
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
        width = handle.getsampwidth()
        channels = handle.getnchannels()
    if width != 2:
        raise ValueError(f"{path}: only 16 bit WAV")
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != RATE:
        audio = resample(audio, rate / RATE)
    return audio


def wav_bytes(audio, rate=RATE):
    held = io.BytesIO()
    _wave_into(held, audio, rate)
    return held.getvalue()


def write_wav(path, audio, rate=RATE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _wave_into(str(path), audio, rate)


def _wave_into(target, audio, rate):
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(target, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def resample(audio, factor):
    """Stretch by factor (>1 shortens). Linear, which is plenty for augmentation."""
    n = max(int(len(audio) / factor), 1)
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)


def trim(audio, pad_s=0.08):
    """The spoken part of a recording, found from a 20 ms energy envelope."""
    hop = RATE // 50
    frames = len(audio) // hop
    if frames == 0:
        return audio
    env = np.sqrt(np.mean(audio[: frames * hop].reshape(frames, hop) ** 2, axis=1))
    loud = np.where(env > max(env.max() * 0.12, 0.003))[0]
    if len(loud) == 0:
        return audio[:0]
    pad = int(pad_s * RATE)
    start = max(loud[0] * hop - pad, 0)
    end = min((loud[-1] + 1) * hop + pad, len(audio))
    return audio[start:end]


HOP = RATE // 50  # 20 ms


def envelope_db(audio):
    """Loudness in dB per 20 ms."""
    frames = len(audio) // HOP
    if frames == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(audio[: frames * HOP].reshape(frames, HOP) ** 2, axis=1))
    return 20 * np.log10(rms + 1e-9)


def segments(db, floor):
    """Runs of sound well over the room, joined across gaps under 160 ms, blips dropped."""
    loud = db > max(floor + 12, -52)
    runs, start = [], None
    for i, on in enumerate(loud):
        if on and start is None:
            start = i
        elif not on and start is not None:
            runs.append([start, i])
            start = None
    if start is not None:
        runs.append([start, len(loud)])
    joined = []
    for run in runs:
        if joined and run[0] - joined[-1][1] <= 8:
            joined[-1][1] = run[1]
        else:
            joined.append(run)
    return [r for r in joined if r[1] - r[0] >= 3]


def judge(audio, typical=None):
    """What one take of the name sounds like, and what is wrong with it if anything.

    Returns a dict: ok, code, why (one short spoken line), detail (the full story for the
    page), seconds (the name itself), start and end (seconds into the take), db (its
    loudest 20 ms), floor (the room), envelope (64 values 0..1 for drawing) and word (the
    name cut out with 80 ms either side, for training). typical is his usual length.
    """
    db = envelope_db(audio)
    total = len(audio) / RATE
    out = {"ok": False, "code": "", "why": "", "detail": "", "seconds": 0.0, "start": 0.0,
           "end": 0.0, "db": float(db.max()) if len(db) else -90.0, "floor": 0.0,
           "envelope": [], "word": audio[:0]}
    if len(db) == 0:
        out.update(code="nothing", why="I didn't hear anything.", detail="The take was empty.")
        return out
    floor = float(np.percentile(db, 20))
    out["floor"] = round(floor, 1)
    picks = np.array_split(db, 64)
    out["envelope"] = [round(float(np.clip((p.max() + 60) / 60, 0, 1)), 3) if len(p) else 0.0 for p in picks]
    segs = segments(db, floor)
    if not segs:
        out.update(code="nothing", why="I didn't hear anything. Check that the microphone bar moves when you talk.",
                   detail=f"Nothing rose more than 12 dB over the room ({floor:.0f} dB). The loudest moment was {db.max():.0f} dB.")
        return out
    energy = [float(np.sum(10 ** (db[a:b] / 10))) for a, b in segs]
    main = segs[int(np.argmax(energy))]
    a, b = main
    seconds = (b - a) * HOP / RATE
    out.update(seconds=round(seconds, 2), start=round(a * HOP / RATE, 2), end=round(b * HOP / RATE, 2),
               db=round(float(db[a:b].max()), 1))
    pad = int(0.08 * RATE)
    out["word"] = audio[max(a * HOP - pad, 0): min(b * HOP + pad, len(audio))]
    others = [s for s in segs if s is not main and (s[1] - s[0]) * HOP / RATE >= 0.25]
    usual = typical or 0.6
    if a <= 1:
        out.update(code="early", why="You started before I was listening, so I missed the start of my name. Wait for the tick.",
                   detail="The name was already going when the take began, so its start is missing. Say it just after the tick.")
    elif b >= len(db) - 1:
        out.update(code="late", why="You were still talking when the take ended. Say my name right after the tick.",
                   detail=f"The sound was still going at the end of the {total:.1f} s take, so its end is missing.")
    elif seconds < 0.2:
        out.update(code="short", why="That was too short to be my name. More like a click or a cough.",
                   detail=f"The only sound lasted {seconds:.2f} s. Your name usually takes you about {usual:.1f} s.")
    elif others:
        gap = abs(others[0][0] - b if others[0][0] > b else a - others[0][1]) * HOP / RATE
        out.update(code="two", why="I heard two separate sounds. Just my name, once.",
                   detail=f"Two sounds {gap:.1f} s apart, {seconds:.1f} s and {(others[0][1] - others[0][0]) * HOP / RATE:.1f} s long. "
                          "If something else made a noise, say it again.")
    elif seconds > max(1.4, usual * 2.2):
        out.update(code="long", why=f"That one sound lasted {seconds:.1f} seconds, and my name takes you about {usual:.1f}. Was something else making noise?",
                   detail=f"One unbroken sound of {seconds:.1f} s. Your takes so far average {usual:.1f} s.")
    else:
        detail = f"The name took {seconds:.2f} s, at {out['db']:.0f} dB over a room at {floor:.0f} dB."
        if out["db"] - floor < 20:
            detail += " Faint, which is fine for a far take."
        out.update(ok=True, code="ok", detail=detail)
    return out


# A sound this long can be the name said once; shorter is a click, longer is not one word and
# would not fit a training clip.
NAME_MIN_S, NAME_MAX_S = 0.2, CLIP_S
# A sound shorter than this is a tap or a click and is not counted as a take at all.
SOUND_MIN_S = 0.1
# Room kept on each side of a name cut out of a long recording, never more than half the break.
NAME_CONTEXT_S = 0.3
# Why a sound in the setup's recording was not kept as a take of the name.
TAKE_SHORT, TAKE_LONG, TAKE_CUT_START, TAKE_CUT_END = "short", "long", "cut_start", "cut_end"


def name_takes(db, live=False):
    """Every sound in the loudness curve of the name said again and again, as a take.

    A list of dicts in order: a and b in 20 ms frames, ok, and why when it is not kept. The
    rule is the audio alone: a sound of plausible length for one word is kept, whatever the
    model or anything else makes of it. Only a click, a sound far too long for one word, and
    a sound cut off by the recording's own start or end are left out. With live, a sound
    still going at the end is left out of the list, since he may still be saying it.
    """
    if len(db) == 0:
        return []
    out = []
    for a, b in sounds(db):
        seconds = (b - a) * HOP / RATE
        if seconds < SOUND_MIN_S:
            continue
        why = ""
        if b >= len(db) - 1:
            if live:
                continue
            why = TAKE_CUT_END
        elif a <= 1:
            why = TAKE_CUT_START
        elif seconds < NAME_MIN_S:
            why = TAKE_SHORT
        elif seconds > NAME_MAX_S:
            why = TAKE_LONG
        out.append({"a": a, "b": b, "ok": not why, "why": why})
    return out


def name_spans(db):
    """(start, end) in 20 ms frames of each take name_takes keeps."""
    return [(t["a"], t["b"]) for t in name_takes(db) if t["ok"]]


def take_word(audio):
    """The spoken part of a saved take, for training, or an empty array when there is none.

    Everything from the first sound to the last with 80 ms either side, so a take is used as
    it was said: two sounds or a breath inside it stay in. The setup already decided it was
    a take; training only drops one with no sound in it at all."""
    db = envelope_db(audio)
    segs = segments(db, float(np.percentile(db, 20))) if len(db) else []
    if segs:
        pad = int(0.08 * RATE)
        word = audio[max(segs[0][0] * HOP - pad, 0): min(segs[-1][1] * HOP + pad, len(audio))]
    elif len(db) and db.max() - np.median(db) >= 12:
        word = trim(audio)
    else:
        word = audio[:0]
    return word if len(word) >= int(SOUND_MIN_S * RATE) else audio[:0]


def quiet_s(db):
    """Seconds since the last sound well over the room, the same bar name_spans uses."""
    if len(db) == 0:
        return 0.0
    loud = np.where(db > max(float(np.percentile(db, 20)) + 12, -52))[0]
    last = loud[-1] + 1 if len(loud) else 0
    return (len(db) - last) * HOP / RATE


def sounds(db):
    """Every run of sound in the loudness curve, the names and everything left out, in frames."""
    if len(db) == 0:
        return []
    return segments(db, float(np.percentile(db, 20)))


def cut_names(audio, spans, around=None):
    """The audio of each span with a little of the room around it, never reaching another sound.

    around is every sound in the recording (sounds()), so a pad stops short of a click or a
    name that was left out as well as of the next name kept."""
    pad = int(NAME_CONTEXT_S * RATE)
    edges = sorted((a * HOP, b * HOP) for a, b in (around if around is not None else spans))
    out = []
    for a, b in ((a * HOP, b * HOP) for a, b in spans):
        before = a - max((e for _, e in edges if e <= a), default=0)
        after = min((s for s, _ in edges if s >= b), default=len(audio)) - b
        out.append(audio[max(a - min(pad, before // 2), 0): b + min(pad, after // 2)])
    return out


def between_names(audio, db):
    """Everything in the recording that is not a sound: his room and the mic itself.

    Every sound is cut out, not only the names kept: two names run together or one cut off
    at the end is still his name, and the room is trained as not the name."""
    keep = np.ones(len(audio), dtype=bool)
    for a, b in sounds(db):
        keep[max(a * HOP - HOP * 4, 0): b * HOP + HOP * 4] = False
    return audio[keep]


# Wakes from everyday use, kept to learn from: the name he really said, and misfires.
LIVE_KINDS = {"pos": "live-pos", "neg": "live-neg"}
# Per name and label: 2000 two second clips are about 130 MB, so the four folders stay near 500 MB.
LIVE_KEEP = 2000


def _reviewed(wav):
    """Whether Marcus himself judged this clip (voice/modules/nearmiss/nearmiss.py): those are never pruned."""
    try:
        return bool(json.loads(wav.with_suffix(".json").read_text()).get("reviewed"))
    except (OSError, ValueError, AttributeError):
        return False


def keep_live(audio, label, at=None, word=None, info=None):
    """Saves the 2 s the detector fired on as "pos" or "neg", with what is known about the wake
    (its score, the voice check, how the turn ended) beside it. Returns the path or None."""
    name = word_of(word).name
    folder = word_of(word).samples / LIVE_KINDS[label]
    at = at or time.time()
    path = folder / f"{int(at * 1000)}.wav"
    try:
        # Written aside and moved in whole: a learning may be reading the folder right now.
        part = path.with_suffix(".part")
        write_wav(part, audio)
        part.replace(path)
    except (OSError, ValueError) as error:
        log.warning("live wake not kept: %s", error)
        return None
    about = {k: round(v, 3) if isinstance(v, float) else v for k, v in (info or {}).items() if v is not None}
    about.update(at=round(at, 3), word=name, label=label, seconds=round(len(audio) / RATE, 2))
    try:
        path.with_suffix(".json").write_text(json.dumps(about))
    except OSError as error:
        log.warning("live wake kept without its notes: %s", error)
    try:
        old = sorted(folder.glob("*.wav"))
        for stale in list(itertools.islice((p for p in old if not _reviewed(p)), max(len(old) - LIVE_KEEP, 0))):
            stale.unlink(missing_ok=True)
            stale.with_suffix(".json").unlink(missing_ok=True)
    except OSError as error:
        log.warning("old live wakes not pruned: %s", error)
    return path


def newest_live(word=None):
    """The stamp of the newest real call kept for a name, 0 when none, so a page can tell a new
    one arrived even when pruning holds the count still."""
    folder = word_of(word).samples / LIVE_KINDS["pos"]
    return max((int(p.stem) for p in folder.glob("*.wav") if p.stem.isdigit()), default=0)


def live_counts(since=0.0, word=None):
    """How many live wakes of each label are saved, only those after since (epoch seconds)."""
    counts = {}
    samples = word_of(word).samples
    for label, kind in LIVE_KINDS.items():
        stamps = [int(p.stem) for p in (samples / kind).glob("*.wav") if p.stem.isdigit()]
        counts[label] = sum(1 for s in stamps if s / 1000 > since)
    return counts


def vary(clip, rng, noise=None):
    """A copy of a 2 s clip at another level with some room or pink noise under it."""
    total = int(CLIP_S * RATE)
    clip = np.pad(clip, (max(total - len(clip), 0), 0))[-total:].astype(np.float32)
    peak = np.max(np.abs(clip)) + 1e-9
    clip = clip * min(rng.uniform(0.5, 1.5), 0.95 / peak)
    if noise is not None and len(noise) > total and rng.random() < 0.6:
        start = rng.integers(0, len(noise) - total)
        bed = noise[start: start + total]
        bed = bed / (np.std(bed) + 1e-9)
    else:
        bed = _pink(total, rng)
    rms = np.sqrt(np.mean(clip ** 2)) + 1e-9
    return (clip + bed * rms / (10 ** (rng.uniform(15, 35) / 20))).astype(np.float32)


def to_int16(audio):
    return (np.clip(audio, -1, 1) * 32767).astype(np.int16)


# ---------------------------------------------------------------- augmentation

def _pink(n, rng):
    white = rng.standard_normal(n)
    spectrum = np.fft.rfft(white)
    spectrum /= np.sqrt(np.arange(len(spectrum)) + 1.0)
    pink = np.fft.irfft(spectrum, n)
    return (pink / (np.std(pink) + 1e-9)).astype(np.float32)


def _reverb(audio, rng):
    rt = rng.uniform(0.05, 0.35)
    t = np.arange(int(rt * RATE)) / RATE
    ir = rng.standard_normal(len(t)) * np.exp(-t * 6.9 / rt)
    ir[0] = 1.0
    wet = np.convolve(audio, ir)[: len(audio)]
    wet /= np.max(np.abs(wet)) + 1e-9
    mix = rng.uniform(0.1, 0.45)
    return ((1 - mix) * audio + mix * wet * np.max(np.abs(audio))).astype(np.float32)


def place(word, rng, noise=None, lead=None, end_gap=None, quiet=False, tail=False):
    """One 2 s training clip with word ending end_gap seconds before the clip ends.

    With tail, half the clips carry his talk straight after the word, the way "Diablo,
    can you" sounds: takes alone all end in silence, and a model that only knows those
    misses the name when he runs on into the request."""
    total = int(CLIP_S * RATE)
    word = resample(word, rng.uniform(0.9, 1.1))
    if rng.random() < 0.5:
        word = _reverb(word, rng)
    word = word * (rng.uniform(0.08, 0.9) / (np.max(np.abs(word)) + 1e-9))
    gap = int((end_gap if end_gap is not None else rng.uniform(0.04, 0.35)) * RATE)
    clip = np.zeros(total, dtype=np.float32)
    word = word[-(total - gap):]
    end = total - gap
    clip[end - len(word): end] = word
    if lead is not None and len(lead) > 0 and rng.random() < 0.35:
        room = end - len(word)
        if room > RATE // 5:
            start = rng.integers(0, max(len(lead) - room, 1))
            piece = lead[start: start + room]
            piece = piece * (np.max(np.abs(word)) / (np.max(np.abs(piece)) + 1e-9)) * rng.uniform(0.4, 1.0)
            clip[room - len(piece): room] += piece
    if tail and lead is not None and len(lead) > gap and gap > 0 and rng.random() < 0.5:
        # Starts 0 to 60 ms after the word, as fast as a person goes on talking.
        pause = int(rng.uniform(0.0, 0.06) * RATE)
        start = rng.integers(0, max(len(lead) - gap, 1))
        piece = lead[start: start + max(gap - pause, 0)]
        if len(piece):
            piece = piece * (np.max(np.abs(word)) / (np.max(np.abs(piece)) + 1e-9)) * rng.uniform(0.5, 1.0)
            clip[end + pause: end + pause + len(piece)] += piece
    if not quiet and rng.random() < 0.85:
        if noise is not None and len(noise) > total and rng.random() < 0.6:
            start = rng.integers(0, len(noise) - total)
            bed = noise[start: start + total]
            bed = bed / (np.std(bed) + 1e-9)
        else:
            bed = _pink(total, rng)
        snr = rng.uniform(5, 35)
        speech_rms = np.sqrt(np.mean(word ** 2)) + 1e-9
        clip += bed * speech_rms / (10 ** (snr / 20))
    return clip


def windows(audio, step_s=0.25):
    """2 s windows across a longer recording, for negatives."""
    total = int(CLIP_S * RATE)
    if len(audio) < total:
        audio = np.pad(audio, (total - len(audio), 0))
    step = int(step_s * RATE)
    return [audio[i: i + total] for i in range(0, len(audio) - total + 1, step)]


# ---------------------------------------------------------------- features

_features = None


def features():
    global _features
    if _features is None:
        from openwakeword.utils import AudioFeatures, download_models

        download_models(model_names=["__none__"])
        _features = AudioFeatures(inference_framework="onnx")
    return _features


def embed(clips):
    """(N, 2 s) float clips to (N, 16, 96) features."""
    if not clips:
        return np.zeros((0, FRAMES, 96), dtype=np.float32)
    batch = np.stack([to_int16(c) for c in clips])
    out = features().embed_clips(batch, batch_size=256)
    return out[:, -FRAMES:, :].astype(np.float32)


def acav_negatives(rows=ACAV_ROWS):
    with open(ACAV, "rb") as handle:
        np.lib.format.read_magic(handle)
        np.lib.format.read_array_header_1_0(handle)
        offset = handle.tell()
    have = (ACAV.stat().st_size - offset) // (FRAMES * 96 * 2)
    return np.memmap(ACAV, dtype=np.float16, mode="r", offset=offset, shape=(min(rows, have), FRAMES, 96))


def download(progress=print):
    """Fetches the negative feature sets once. Ranged, so only the rows we use come down, and a set
    that grew only fetches the rows it is short of."""
    import httpx

    DATA.mkdir(parents=True, exist_ok=True)
    jobs = [
        (VALIDATION, VALIDATION_URL, None),
        (ACAV, ACAV_URL, 128 + ACAV_ROWS * FRAMES * 96 * 2),
    ]
    for target, url, size in jobs:
        have = target.stat().st_size if target.exists() else 0
        if have and (size is None or have >= size):
            continue
        progress(f"fetching {target.name}")
        try:
            _fetch(url, target, have, size)
        except (httpx.HTTPError, OSError, RuntimeError) as error:
            if not have:
                raise
            # Every reader goes by whole rows, so a set cut off half way is used as it is and
            # picked up from there next time.
            progress(f"training on the part of {target.name} already here: {error}")


def _fetch(url, target, have, size):
    """One file up to size, or all of it, written after the first have bytes it already holds."""
    import httpx

    headers = {"Range": f"bytes={have}-{size - 1}"} if size else {}
    out = target if have else target.with_suffix(".part")
    with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        if have and response.status_code != 206:
            raise RuntimeError("the server sent the whole file instead of the missing part")
        with open(out, "ab" if have else "wb") as handle:
            for block in response.iter_bytes(1 << 20):
                handle.write(block)
    if not have:
        out.replace(target)


# ---------------------------------------------------------------- the model

def _net():
    """The wake word brain: dilated convolutions over the 16 frames, then attention.

    The old model was two dense layers over all frames flattened, so it could only match a
    fixed picture of the name at a fixed spot. This one follows the sound across time:
    each layer looks a little further back (1, 2 and 4 frames apart, about 0.6 s of
    context), and the attention picks the frames where the name is. About 150k numbers,
    still under a millisecond per 80 ms on the CPU.
    """
    import torch
    from torch import nn

    class WakeNet(nn.Module):
        def __init__(self, width=128):
            super().__init__()
            self.norm = nn.LayerNorm(96)
            self.convs = nn.ModuleList([
                nn.Conv1d(96 if i == 0 else width, width, 3, padding=d, dilation=d) for i, d in enumerate((1, 2, 4))
            ])
            self.mix = nn.ModuleList([nn.GroupNorm(1, width) for _ in range(3)])
            self.drop = nn.Dropout(0.2)
            self.attend = nn.Conv1d(width, 1, 1)
            self.head = nn.Sequential(nn.Linear(width * 2, 64), nn.GELU(), nn.Linear(64, 1))

        def forward(self, x):
            return torch.sigmoid(self.logit(x))

        def logit(self, x):
            x = self.norm(x).transpose(1, 2)
            for i, (conv, mix) in enumerate(zip(self.convs, self.mix)):
                y = nn.functional.gelu(mix(conv(x)))
                x = y if i == 0 else x + y
            x = self.drop(x)
            weights = torch.softmax(self.attend(x), dim=2)
            pooled = torch.cat([(x * weights).sum(dim=2), x.amax(dim=2)], dim=1)
            return self.head(pooled)

    return WakeNet()


class _Pool:
    """Many wake windows to draw training batches from: on the GPU when they fit there with room to
    spare, else left where they are (a memory map for the big public set) and sent over per batch."""

    SPARE = 3 << 30

    def __init__(self, rows, device, weights=None):
        import torch

        self.rows, self.device = rows, device
        if device == "cuda" and torch.cuda.mem_get_info()[0] > rows.nbytes + self.SPARE:
            held = torch.empty(rows.shape, dtype=torch.half if rows.dtype == np.float16 else torch.float32, device=device)
            for i in range(0, len(rows), 50_000):
                held[i: i + 50_000] = torch.tensor(np.asarray(rows[i: i + 50_000]), device=device)
            self.rows = held
        self.share = None if weights is None else torch.tensor(np.cumsum(weights) / np.sum(weights),
                                                               dtype=torch.float32, device=device)

    def __len__(self):
        return len(self.rows)

    def take(self, picks):
        import torch

        if torch.is_tensor(self.rows):
            return self.rows[picks].float()
        picks = np.sort(picks.cpu().numpy())
        return torch.tensor(np.asarray(self.rows[picks], dtype=np.float32), device=self.device)

    def draw(self, n):
        import torch

        if self.share is None:
            return self.take(torch.randint(len(self), (n,), device=self.device))
        return self.take(torch.searchsorted(self.share, torch.rand(n, device=self.device)).clamp(max=len(self) - 1))

    def hardest(self, net, n):
        """The n windows a model likes most, as float32 rows."""
        import torch

        scores = np.concatenate([_score(net, self.rows[i: i + 50_000])
                                 for i in range(0, len(self), 50_000)])
        top = np.argsort(scores)[-n:]
        return self.take(torch.tensor(top, device=self.device)).cpu().numpy()


BATCH_POS, BATCH_ACAV = 128, 512


def _fit(pos, hard, acav, steps=4000, seed=0, progress=print):
    """One net. pos and acav are pools, hard a list of (pool, windows of it in every batch)."""
    import torch

    torch.manual_seed(seed)
    device = pos.device
    net = _net().to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=1e-3, total_steps=steps)
    hard = [(pool, n) for pool, n in hard if len(pool)]
    for step in range(steps):
        x = torch.cat([pos.draw(BATCH_POS)] + [pool.draw(n) for pool, n in hard] + [acav.draw(BATCH_ACAV)])
        y = torch.zeros(len(x), device=device)
        y[:BATCH_POS] = 1
        # Negatives weigh more as training goes on: early it learns the word, late it learns
        # to keep quiet for everything else.
        neg_weight = 1.0 + 9.0 * min(step / (steps * 0.6), 1.0)
        weight = torch.where(y > 0, torch.ones_like(y), torch.full_like(y, neg_weight))
        net.train()
        # On the raw score, never a clamped probability: a clamp passes no gradient once the
        # model saturates, which froze an earlier run answering no to everything.
        loss = torch.nn.functional.binary_cross_entropy_with_logits(net.logit(x).squeeze(1), y, weight=weight)
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        sched.step()
        if step % 1000 == 0:
            progress(f"  step {step}/{steps}, loss {loss.item():.4f}")
    net.eval()
    return net


def _fit_mined(pos, hard, near, talk, acav, steps, seed, progress=print):
    """Trains, finds the negatives it likes most, and trains again with them weighted in, ROUNDS times.

    Random batches see a near miss in 850 hours only now and then; a later round sees every
    one it got wrong in every batch. His own talk is searched as well.
    """
    batch = [(hard, 96), (near, 64), (talk, 96)]
    net = _fit(pos, batch, acav, steps=steps, seed=seed, progress=progress)
    for turn in range(ROUNDS):
        progress(f"  learning the negatives it liked most, round {turn + 1} of {ROUNDS}")
        mined = np.concatenate([pool.hardest(net, n) for pool, n in ((acav, MINED_ACAV), (talk, MINED_TALK)) if len(pool)])
        net = _fit(pos, batch + [(_Pool(mined, pos.device), 128)], acav, steps=steps,
                   seed=seed + 100 * (turn + 1), progress=progress)
    return net


def _mean(nets):
    """Several nets as one: the average of their raw scores."""
    import torch
    from torch import nn

    class Mean(nn.Module):
        def __init__(self):
            super().__init__()
            self.nets = nn.ModuleList(nets)

        def forward(self, x):
            return torch.sigmoid(self.logit(x))

        def logit(self, x):
            return torch.stack([net.logit(x) for net in self.nets]).mean(0)

    return Mean().eval()


def _learn(built, talk, acav, steps, seed, progress=print):
    """The model for what _build made: NETS nets from different seeds, averaged. talk and acav are pools."""
    pos = _Pool(built["pos"], acav.device, built["weights"])
    hard, near = _Pool(built["hard"], acav.device), _Pool(built["near"], acav.device)
    nets = []
    for k in range(NETS):
        progress(f"model {k + 1} of {NETS}")
        nets.append(_fit_mined(pos, hard, near, talk, acav, steps, seed + 10 * k, progress=progress))
    return _mean(nets)


def _score(net, x, batch=8192):
    import torch

    device = next(net.parameters()).device
    out = []
    with torch.no_grad():
        for i in range(0, len(x), batch):
            rows = x[i: i + batch]
            rows = rows.float() if torch.is_tensor(rows) else torch.tensor(np.asarray(rows, dtype=np.float32), device=device)
            out.append(net(rows).squeeze(1).cpu().numpy())
    return np.concatenate(out) if out else np.zeros(0)


def stream_windows(frames):
    """(T, 96) continuous frames to (T-15, 16, 96) sliding windows, a view."""
    from numpy.lib.stride_tricks import sliding_window_view

    return sliding_window_view(frames, (FRAMES, 96))[:, 0]


def fire_frames(scores, threshold, patience=PATIENCE, refractory=REFRACTORY):
    """The frame of each wake in a score stream, the same rule the live detector uses."""
    fires, run, quiet = [], 0, 0
    for i, s in enumerate(scores):
        if quiet:
            quiet -= 1
            continue
        run = run + 1 if s >= threshold else 0
        if run >= patience:
            fires.append(i)
            run, quiet = 0, refractory
    return fires


def count_fires(scores, threshold, patience=PATIENCE, refractory=REFRACTORY):
    """Wakes in a score stream, the same rule the live detector uses."""
    return len(fire_frames(scores, threshold, patience, refractory))


def fire_end_s(frame):
    """Where in the clip a wake at this score frame ends, in seconds (the dictation check's rule)."""
    return round((frame + FRAMES + 8) * 0.08, 2)


def _peak_run(scores, patience=PATIENCE):
    """Highest threshold that still gives patience frames in a row: min over each run."""
    if len(scores) < patience:
        return 0.0
    from numpy.lib.stride_tricks import sliding_window_view

    return float(sliding_window_view(scores, patience).min(axis=1).max())


def quiet_threshold(streams, patience):
    """The lowest threshold that keeps these score streams from waking at this patience, with
    MARGIN_LOGIT to spare, never under THRESHOLD_MIN nor over THRESHOLD_MAX."""
    peak = max((_peak_run(s, patience) for s in streams), default=0.0)
    peak = min(max(peak, 1e-6), 1 - 1e-6)
    logit = np.log(peak / (1 - peak)) + MARGIN_LOGIT
    return float(min(max(1 / (1 + np.exp(-logit)), THRESHOLD_MIN), THRESHOLD_MAX))


def _export(net, path):
    import torch

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.onnx")
    net = net.cpu()
    torch.onnx.export(
        net, torch.zeros(1, FRAMES, 96), str(tmp), input_names=["x"], output_names=["score"],
        dynamic_axes={"x": {0: "batch"}, "score": {0: "batch"}}, opset_version=17, dynamo=False,
    )
    tmp.replace(path)


AMBIENT_USED = 1500
# Takes of the other names, newest first, trained as near misses of this one.
OTHER_USED = 60


def load_samples(word=None):
    """Takes of the name, and everything from this mic that is not the name.

    The second part is what keeps the model from learning "this microphone" instead of
    "Diablo": his speech, near words in his voice, noise he made on purpose, the quiet
    room, and everyday clips the service keeps while asleep (the newest AMBIENT_USED).
    """
    from .denoise import ensure_clean

    word = word_of(word)
    listed = {_phrase_id(phrase) for phrase in word.confusables}

    def wavs(kind, newest=None, samples=None):
        samples = samples or word.samples
        # Recordings from before the noise filter get cleaned once, so training hears what
        # the live mic hears. The synthetic near misses are clean already.
        if kind not in ("confusable", "voices"):
            ensure_clean(samples / kind, read_wav, write_wav)
        files = sorted((samples / kind).glob("*.wav"))
        if kind in ("confusable", "voices"):
            files = [path for path in files if path.stem.split("-")[0] in listed]
        out = []
        for path in files[-newest:] if newest else files:
            # The ears keep and prune live wakes while a learning runs: one gone is skipped.
            try:
                out.append(read_wav(path))
            except (OSError, EOFError, ValueError, wave.Error) as error:
                log.warning("skipped %s: %s", path.name, error)
        return out

    # The room, his talk and everyday sound are the same for every name: Diablo's are used.
    shared = WORDS["diablo"].samples
    mine = {
        "speech": wavs("speech", samples=shared), "room": wavs("room", samples=shared) + ([] if word.samples == shared else wavs("room")),
        "noise": wavs("noise", samples=shared),
        "notname": wavs("notname"), "ambient": wavs("ambient", AMBIENT_USED, samples=shared),
        "live-pos": wavs("live-pos"), "live-neg": wavs("live-neg"),
        "other": [clip for other in WORDS.values() if other is not word
                  for clip in wavs("pos", OTHER_USED, samples=other.samples)],
    }
    return wavs("pos"), mine, wavs("confusable") + wavs("voices")


def _phrase_id(phrase):
    """How a near miss is named on disk, so one taken off the list is no longer trained on."""
    return f"{zlib.crc32(phrase.encode()):08x}"


def synth_confusables(piper_dir, progress=print, word=None):
    """Near miss phrases in the local piper voice, written to samples/confusable once."""
    import subprocess

    word = word_of(word)
    piper_dir = Path(piper_dir)
    binary, model = piper_dir / "piper", piper_dir / "voice.onnx"
    target = word.samples / "confusable"
    missing = [(phrase, target / f"{_phrase_id(phrase)}.wav") for phrase in word.confusables]
    missing = [(phrase, out) for phrase, out in missing if not out.exists()]
    if not binary.exists() or not model.exists() or not missing:
        return
    target.mkdir(parents=True, exist_ok=True)
    progress("speaking near misses in the piper voice")
    for phrase, out in missing:
        subprocess.run([str(binary), "--model", str(model), "--output_file", str(out)],
                       input=phrase.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=60, check=False)


# Kokoro's English voices, and how many of them say each near miss.
VOICES = ("af_heart", "af_bella", "af_nicole", "af_sarah", "am_adam", "am_michael", "am_fenrir", "am_puck",
          "bf_emma", "bf_isabella", "bm_george", "bm_lewis", "bm_fable", "bm_daniel")
VOICES_EACH = 6


def synth_voices(progress=print, word=None, engine=None):
    """The near misses said by many Kokoro voices, at different speeds, into samples/voices.

    One voice saying "Emily" teaches the model that voice. Files are named by phrase and voice, so
    a list that grew only speaks the new ones. Without Kokoro here nothing is written."""
    word = word_of(word)
    folder = word.samples / "voices"
    jobs = []
    for phrase in word.confusables:
        rng = random.Random(f"{word.name} {phrase}")
        for voice in rng.sample(VOICES, VOICES_EACH):
            path = folder / f"{_phrase_id(phrase)}-{voice}.wav"
            speed = round(rng.uniform(0.85, 1.25), 2)
            if not path.exists():
                jobs.append((phrase, voice, speed, path))
    if not jobs:
        return 0
    from . import kokoro

    engine = engine or kokoro.Engine()
    progress(f"speaking {len(jobs)} near misses in {len(VOICES)} voices")
    done = 0
    for phrase, voice, speed, path in jobs:
        try:
            pcm, _ = engine.say(f"{phrase}.", voice, speed=speed)
        except kokoro.Unavailable as error:
            progress(f"no voices for the near misses: {error}")
            break
        except ValueError as error:
            log.warning("near miss %r not spoken by %s: %s", phrase, voice, error)
            continue
        except Exception as error:
            # The voices help, the learning does not need them.
            log.exception("the near misses stopped at %r", phrase)
            progress(f"no more voices for the near misses: {error}")
            break
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        part = path.with_suffix(".part")
        write_wav(part, resample(audio, kokoro.RATE / RATE))
        part.replace(path)
        done += 1
    return done


LIVE_COPIES = 8
# Live wakes beyond this many copies in all get fewer copies each, so a year of use stays quick.
LIVE_BUDGET = 8000


LIVE_CHUNK = 500


def _live_copies(clips, rng, noise):
    """Each live wake as the detector heard it, plus copies at other levels over other noise."""
    if not clips:
        return []
    copies = max(min(LIVE_COPIES, LIVE_BUDGET // len(clips)), 1)
    out = []
    for clip in clips:
        out.append(np.pad(clip, (max(int(CLIP_S * RATE) - len(clip), 0), 0))[-int(CLIP_S * RATE):])
        out += [vary(clip, rng, noise) for _ in range(copies - 1)]
    return out


def _embed_live(clips, rng, noise):
    """The features of _live_copies, made LIVE_CHUNK wakes at a time.

    Two full folders as 2 s float clips would be about 2 GB at once; as features they are
    under 100 MB, so only one chunk of audio is ever held."""
    parts = [embed(_live_copies(clips[i: i + LIVE_CHUNK], rng, noise)) for i in range(0, len(clips), LIVE_CHUNK)]
    return np.concatenate(parts) if parts else np.zeros((0, FRAMES, 96), dtype=np.float32)


def _build(pos_words, mine, confusable, rng, per_word=60, weights=None):
    """The windows to train on: pos with a weight for each, hard (this mic, not the name), near (near
    misses in other voices) and live_neg, how many rows at the start of hard are misfires."""
    beds = mine["room"] + mine["noise"] + mine["ambient"]
    noise = np.concatenate(beds) if beds else None
    lead = np.concatenate(mine["speech"]) if mine["speech"] else None
    weights = weights or [1] * len(pos_words)
    # Wakes he answered for real go in as they fired, the closest thing to how he calls.
    takes = embed([place(w, rng, noise, lead, tail=True) for w in pos_words for _ in range(per_word)])
    live = _embed_live(mine.get("live-pos", []), rng, noise)
    # Every recording counts the same however many copies it has. The live wakes never outweigh the
    # takes: each is a way of saying the name an older model already knew.
    total = float(sum(weights))
    share = min(len(mine.get("live-pos", [])), total) / len(live) if len(live) else 0.0
    pos_weights = np.concatenate([np.repeat(np.asarray(weights, dtype=np.float64) / per_word, per_word),
                                  np.full(len(live), share)])
    # Misfires go in the same way, as the most useful negatives there are. They come first in
    # hard, and the near miss numbers leave them out: a misfire is only ever a guess from what
    # followed it.
    live_hard = _embed_live(mine.get("live-neg", []), rng, noise)
    hard_clips = []
    for rec in mine["speech"] + mine["room"] + mine["noise"]:
        hard_clips += windows(rec)
    # Everyday clips are 2 s already: each is one window, as the mic heard it.
    hard_clips += [rec for rec in mine["ambient"] if len(rec) >= int(CLIP_S * RATE)]
    # Near words in his own voice weigh most: "Diplo" said by him is the closest miss.
    for rec in mine["notname"]:
        word = judge(rec)["word"]
        if len(word):
            hard_clips += [place(word, rng, noise, lead, tail=True) for _ in range(40)]
    # The other names in his own voice: "Milim" must never wake Diablo, nor the other way round.
    for rec in mine.get("other", []):
        word = judge(rec)["word"]
        if len(word):
            hard_clips += [place(word, rng, noise, lead, tail=True) for _ in range(8)]
    # The name cut off before its end, so half a word never counts.
    for w in pos_words:
        cut = w[: int(len(w) * rng.uniform(0.35, 0.6))]
        hard_clips += [place(cut, rng, noise, lead, tail=True) for _ in range(4)]
    near_clips = []
    for rec in confusable:
        word = trim(rec)
        if len(word):
            near_clips += [place(word, rng, noise, lead, tail=True) for _ in range(5)]
    return {"pos": np.concatenate([takes, live]), "weights": pos_weights,
            "hard": np.concatenate([live_hard, embed(hard_clips)]), "near": embed(near_clips),
            "live_neg": len(live_hard)}


# A take the installed model sleeps through is learned this many times as often as one it hears.
MISSED_WEIGHT = 2


def missed_by_model(words, word=None, progress=print):
    """Per take, True when the installed model would not wake on it, heard quiet and alone.

    These are the ways of saying the name the model does not know yet, so training weighs
    them more. No model yet, or one that cannot be read, marks none."""
    word = word_of(word)
    if not words or not trained(word):
        return [False] * len(words)
    try:
        import onnxruntime as ort

        session = ort.InferenceSession(str(word.model), providers=["CPUExecutionProvider"])
        name = session.get_inputs()[0].name
        info = meta(word)
        threshold, patience = float(info.get("threshold", 0.8)), int(info.get("patience", PATIENCE))
        rng = np.random.default_rng(0)
        out = []
        for w in words:
            clip = place(w, rng, end_gap=0.15, quiet=True)
            padded = np.concatenate([np.zeros(RATE, dtype=np.float32), clip, np.zeros(RATE // 2, dtype=np.float32)])
            emb = features().embed_clips(to_int16(padded)[None], batch_size=1)[0]
            scores = session.run(None, {name: np.ascontiguousarray(stream_windows(emb), dtype=np.float32)})[0]
            out.append(_peak_run(np.asarray(scores).reshape(-1), patience) < threshold)
        return out
    except Exception as error:
        progress(f"could not ask the last model which takes it misses: {error}")
        return [False] * len(words)


def train(progress=print, steps=6000, seed=0, word=None):
    """Trains, calibrates and writes the word's model and meta. Returns the metrics dict."""
    word = word_of(word)
    started = time.time()
    rng = np.random.default_rng(seed)
    random.seed(seed)
    samples_at = time.time()
    pos_raw, mine, confusable = load_samples(word)
    # Every saved take is used as it was said. Only one with no sound in it at all is left
    # out: the setup already kept it on the audio alone, and a take the last model would
    # have slept through is the one it most needs.
    left_out = {}
    pos_words = []
    for r in pos_raw:
        word_audio = take_word(r)
        if len(word_audio):
            pos_words.append(word_audio)
        else:
            left_out["nothing"] = left_out.get("nothing", 0) + 1
    if left_out:
        progress("left out: " + ", ".join(f"{n} {code}" for code, n in left_out.items()))
    if len(pos_words) < 10:
        raise RuntimeError(f"only {len(pos_words)} usable recordings of the name, 10 or more needed")
    missed = missed_by_model(pos_words, word, progress)
    weights = [MISSED_WEIGHT if m else 1 for m in missed]
    if any(missed):
        progress(f"{sum(missed)} takes the last model sleeps through, each learned {MISSED_WEIGHT} times over")
    download(progress)
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"
    # His own dictations: most of them train as "not the name", every fifth is kept back
    # to count false wakes on his talk, the case that matters most at this desk.
    from . import dictation

    talk_index = dictation.double_check(dictation.import_new(progress), progress, word=word)
    from hub import personas

    said = None if word.name == "diablo" else personas.SAID[word.name]
    talk_train, talk_held, held_names = dictation.wake_streams(talk_index, names=True, said=said)
    talk_windows = (np.concatenate([stream_windows(s)[::TALK_STRIDE].astype(np.float16)
                                    for s in talk_train if len(s) >= FRAMES])
                    if any(len(s) >= FRAMES for s in talk_train) else np.zeros((0, FRAMES, 96), dtype=np.float16))
    progress(f"{len(talk_train)} dictations to learn from, {len(talk_held)} kept back to check on")
    order = rng.permutation(len(pos_words))
    held = [pos_words[i] for i in order[: max(len(pos_words) // 5, 2)]]
    kept_at = order[max(len(pos_words) // 5, 2):]
    kept = [pos_words[i] for i in kept_at]

    progress(f"{len(pos_words)} takes of the name; from this mic: " + ", ".join(f"{len(v)} {k}" for k, v in mine.items()))
    progress("checking on recordings held out of training")
    acav, talk = _Pool(acav_negatives(), device), _Pool(talk_windows, device)
    trial = _learn(_build(kept, mine, confusable, rng, weights=[weights[i] for i in kept_at]),
                   talk, acav, steps=steps, seed=seed, progress=progress)
    beds = mine["room"] + mine["noise"] + mine["ambient"]
    noise = np.concatenate(beds) if beds else None
    held_clean = _held_peaks(trial, held, rng, None, quiet=True)
    held_noisy = _held_peaks(trial, held, rng, noise)

    progress("training on every recording")
    built = _build(pos_words, mine, confusable, rng, weights=weights)
    net = _learn(built, talk, acav, steps=steps, seed=seed + 1000, progress=progress)
    del acav, talk

    progress("calibrating on 11 hours it never heard")
    # A held out dictation it wakes on may really say the name, missed by the text and by the last
    # model's double check. Those are listened to again before they count against it.
    talk_index = dictation.double_check(talk_index, progress, word=word, clips=held_names, floor=THRESHOLD_MIN,
                                        score=lambda rows: np.maximum(_score(net, rows), _score(trial, rows)))
    _, talk_held, held_names = dictation.wake_streams(talk_index, names=True, said=said)
    val = stream_windows(np.asarray(np.load(VALIDATION, mmap_mode="r"), dtype=np.float32))
    long_enough = [(n, s) for n, s in zip(held_names, talk_held) if len(s) >= FRAMES]
    quiet = [val] + [stream_windows(s) for _, s in long_enough]
    trial_scores, (val_scores, *talk_scores) = [_score(trial, x) for x in quiet], [_score(net, x) for x in quiet]
    talk_hours = sum(len(s) for s in talk_held) * 0.08 / 3600
    near = np.concatenate([built["hard"][built["live_neg"]:], built["near"]])
    hard_peak = float(_score(net, near).max()) if len(near) else 0.0
    # How long a score has to hold is picked on the takes held out: each patience at the threshold
    # that keeps that model quiet, the one that hears most of them first. The installed model then
    # gets the lowest threshold that keeps it quiet at that patience. One that cannot be kept quiet
    # is marked not ready.
    heard = {p: _recall(held_clean, quiet_threshold(trial_scores, p), p)
             + _recall(held_noisy, quiet_threshold(trial_scores, p), p) for p in PATIENCES}
    for patience in sorted(PATIENCES, key=lambda p: (-heard[p], -p)):
        threshold = quiet_threshold([val_scores, *talk_scores], patience)
        if count_fires(val_scores, threshold, patience) == 0 and not _talk_fires(talk_scores, threshold, patience):
            break
    else:
        # None stays quiet: the one that woke least, so a first model is never the worst of them.
        def fires(p):
            at = quiet_threshold([val_scores, *talk_scores], p)
            return count_fires(val_scores, at, p) + _talk_fires(talk_scores, at, p)

        patience = min(PATIENCES, key=lambda p: (fires(p), -p))
        threshold = quiet_threshold([val_scores, *talk_scores], patience)
    hours = (len(val) + FRAMES - 1) * 0.08 / 3600
    metrics = {
        "word": word.name,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        # When the samples were read: wakes kept after this were not in this model.
        "samples_at": round(samples_at, 3),
        "threshold": threshold,
        "patience": patience,
        "recordings": len(pos_words),
        "left_out": left_out,
        "missed_before": sum(missed),
        "held_out": len(held),
        "held_out_recall_clean": _recall(held_clean, threshold, patience),
        "held_out_recall_noisy": _recall(held_noisy, threshold, patience),
        # The same takes at the threshold of the model that held them out, not the installed one's.
        "held_out_recall_own": heard[patience] / 2,
        "validation_hours": round(hours, 1),
        "validation_fires": count_fires(val_scores, threshold, patience),
        "validation_peak": float(_peak_run(val_scores, patience)),
        "hard_negative_peak": hard_peak,
        "talk_hours": round(talk_hours, 1),
        "talk_fires": _talk_fires(talk_scores, threshold, patience),
        # Where each of those wakes was, so the Voice page can play it back.
        "talk_fire_clips": [
            {"clip": name, "end_s": dictation.end_s(i)}
            for (name, _), t in zip(long_enough, talk_scores)
            for i in fire_frames(t, threshold, patience)
        ][:20],
        "talk_peak": float(max((_peak_run(t, patience) for t in talk_scores), default=0.0)),
        "dictation": dictation.summary(talk_index),
        "mine": {k: len(v) for k, v in mine.items()},
        "live": {"pos": len(mine.get("live-pos", [])), "neg": len(mine.get("live-neg", []))},
        "live_neg_quiet": _share_under(net, built["hard"][:built["live_neg"]], threshold),
        "seconds": round(time.time() - started, 1),
    }
    metrics["ready"] = (metrics["validation_fires"] == 0 and metrics["talk_fires"] == 0
                        and metrics["held_out_recall_clean"] >= 0.8)
    prints = {}
    metrics.update(speaker_profile(pos_words, dictation.voice_parts(talk_index),
                                   dictation.voice_parts(talk_index, held_out=True), prints=prints))
    old = meta(word) if trained(word) else {}
    better = (not old or metrics["ready"] or not old.get("ready", old.get("validation_fires", 1) == 0)
              and metrics["validation_fires"] <= old.get("validation_fires", 10 ** 9))
    if not better:
        # Kept beside the working model for a look, never loaded by the service.
        metrics["installed"] = False
        _export(net, word.model.with_name(f"{word.name}.candidate.onnx"))
        word.model.with_name(f"{word.name}.candidate.json").write_text(json.dumps(metrics, indent=1))
        return metrics
    metrics["installed"] = True
    # The prints go with the model they were measured with, never ahead of it.
    _save_prints(prints, word)
    tmp = word.meta_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(metrics, indent=1))
    tmp.replace(word.meta_path)
    _export(net, word.model)
    return metrics


def _share_under(net, rows, threshold):
    """Share of these windows the model keeps quiet on, or None for none."""
    if not len(rows):
        return None
    return round(float(np.mean(_score(net, rows) < threshold)), 3)


def _talk_fires(streams, threshold, patience):
    return sum(count_fires(t, threshold, patience) for t in streams)


def _held_peaks(net, words, rng, noise, quiet=False):
    """Per held out word, the score streams of three placements, as the live detector sees them."""
    streams = []
    for w in words:
        clips = [place(w, rng, noise, None, end_gap=g, quiet=quiet) for g in (0.05, 0.15, 0.3)]
        mine = []
        for clip in clips:
            padded = np.concatenate([np.zeros(RATE, dtype=np.float32), clip, np.zeros(RATE // 2, dtype=np.float32)])
            emb = features().embed_clips(to_int16(padded)[None], batch_size=1)[0]
            mine.append(_score(net, stream_windows(emb)))
        streams.append(mine)
    return streams


def _recall(streams, threshold, patience):
    """Share of held out words that wake at this threshold and patience."""
    if not streams:
        return 0.0
    return float(np.mean([max(_peak_run(s, patience) for s in word) >= threshold for word in streams]))


# ---------------------------------------------------------------- speaker check

def _voice_embed(audio, timeout=None, wav=None):
    encoder = voiceid._load_encoder()
    if encoder is None:
        return None
    wav = voiceid.speech(audio, RATE) if wav is None else wav
    if len(wav) < RATE // 4:
        return None
    try:
        return voiceid.embed(wav, timeout=timeout)
    except TimeoutError:
        log.warning("voiceprint thread busy, the check passes")
        return None


def speaker_profile(words, talk=None, talk_held=None, prints=None):
    """Two voiceprints: one for the wake word, one for the request after it.

    One word is too little for resemblyzer to know a voice by. Measured on 2026-11-09
    against 40 LibriSpeech strangers: a print from hours of his dictations scored his own
    "Diablo" at 0.59 and a stranger's half second at 0.49, too close to split. So the
    wake word is checked against his takes of the name, a print of how he says that
    word, and the request he speaks after the chime, seconds of him talking, is checked
    against the print from his dictations, where 1.6 s of him sits near 0.83 and 1.2 s
    of a stranger near 0.52.
    """
    embs = [e for e in (_voice_embed(w) for w in words) if e is not None]
    if len(embs) < 3:
        return {"speaker_min": None}
    embs = np.stack(embs)
    embs = embs / (np.linalg.norm(embs, axis=1, keepdims=True) + 1e-9)
    centroid = embs.mean(axis=0)
    centroid /= np.linalg.norm(centroid) + 1e-9
    # Leave one out, so each recording is judged against a profile that never saw it.
    sims = []
    for i in range(len(embs)):
        rest = np.delete(embs, i, axis=0).mean(axis=0)
        rest /= np.linalg.norm(rest) + 1e-9
        sims.append(float(embs[i] @ rest))
    # Into prints, not onto disk: train saves them only if the new model is installed.
    prints = {} if prints is None else prints
    prints["speaker"] = centroid.astype(np.float32)
    minimum = float(max(np.percentile(sims, 5) - 0.06, 0.55))
    out = {"speaker_min": minimum, "speaker_self_low": float(min(sims)), "speaker_self_mean": float(np.mean(sims))}
    if talk is not None and len(talk) >= 200 and talk_held is not None and len(talk_held) >= 50:
        from .dictation import _robust_centre

        voice = _robust_centre(np.asarray(talk, dtype=np.float32))
        held = np.asarray(talk_held, dtype=np.float32) @ voice
        # Pieces of held out dictations he never trained on: the bar lets 98% of them
        # through, less a margin. The floor of 0.62 let 4% of 1.2 s stranger crops by,
        # and a whole request is longer, which pulls strangers further down.
        talk_min = float(max(np.percentile(held, 2) - 0.05, TALK_FLOOR))
        prints["talk"] = voice.astype(np.float32)
        out.update({"talk_min": talk_min, "talk_self_mean": float(held.mean()),
                    "talk_pass": float(np.mean(held >= talk_min)), "talk_pieces": int(len(talk))})
    else:
        prints["talk"] = None
    return out


def _save_prints(prints, word=None):
    """Writes the voiceprints atomically: the service may be loading one mid write. The talk print
    is his voice, not a name, so only Diablo's learning writes it."""
    word = word_of(word)
    for name, path in (("speaker", word.speaker_print), ("talk", TALK_PRINT)):
        if name not in prints or (name == "talk" and word.name != "diablo"):
            continue
        if prints[name] is None:
            path.unlink(missing_ok=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp.npy")
        np.save(tmp, prints[name])
        tmp.replace(path)


TALK_MIN_S = 1.2


def talk_score(audio):
    """The request after the chime against the print from his dictations, or None.

    None for under 1.2 s of speech: the bar was set on 1.6 s pieces, and one word of
    his scores near 0.59, so "stop" alone would be refused. A short request passes.
    """
    emb = talk_embedding(audio)
    if emb is None:
        return None
    return float(np.load(TALK_PRINT) @ emb)


def talk_embedding(audio):
    """The unit voiceprint of audio for the talk check, or None: no talk print yet, under
    TALK_MIN_S of speech, or the voiceprint thread held up."""
    if not TALK_PRINT.exists():
        return None
    wav = voiceid.speech(audio, RATE)
    if len(wav) < TALK_MIN_S * RATE:
        return None
    emb = _voice_embed(audio, timeout=voiceid.LIVE_TIMEOUT_S, wav=wav)
    if emb is None:
        return None
    return emb / (np.linalg.norm(emb) + 1e-9)


def speaker_score(audio, word=None):
    path = word_of(word).speaker_print
    if not path.exists():
        return None
    emb = _voice_embed(audio, timeout=voiceid.LIVE_TIMEOUT_S)
    if emb is None:
        return None
    ref = np.load(path)
    return float(ref @ emb / (np.linalg.norm(emb) + 1e-9))


# ---------------------------------------------------------------- live detection

def trained(word=None):
    word = word_of(word)
    return word.model.exists() and word.meta_path.exists()


def trained_words():
    """The names with a model, Diablo first."""
    return [w for w in WORDS.values() if trained(w)]


def meta(word=None):
    try:
        return json.loads(word_of(word).meta_path.read_text())
    except (OSError, ValueError):
        return {}


def share(cfg=None, progress=print):
    """Hands the hub what the phone needs to hear his names the way these ears do: openWakeWord's
    two feature models and every trained name with its threshold (hub/parts/phone/wakepack.py). Returns the
    names sent. Raises httpx errors when the hub refuses or cannot be reached."""
    import httpx
    from openwakeword.utils import download_models

    if cfg is None:
        from .config import load_config

        cfg = load_config()
    download_models(model_names=["__none__"])
    import openwakeword

    base = Path(openwakeword.__file__).parent / "resources" / "models"
    files = [(name, base / name) for name in ("melspectrogram.onnx", "embedding_model.onnx")]
    names = []
    for w in trained_words():
        files += [(f"{w.name}.onnx", w.model), (f"{w.name}.json", w.meta_path)]
        names.append(w.name)
    hub = cfg["hub_url"].rstrip("/")
    headers = {"X-Diablo-Token": cfg.get("hub_token", ""), "Content-Type": "application/octet-stream"}
    for name, path in files:
        response = httpx.put(f"{hub}/v1/wake/{name}", content=path.read_bytes(), headers=headers, timeout=30)
        response.raise_for_status()
        progress(f"sent {name}")
    return names


class Detector:
    """Feed 80 ms of int16 audio at a time; feed() returns True on a wake, and word says which
    name it was. Every trained name runs on one openWakeWord model, so the features are made
    once. last and threshold are those of the name closest to waking, or of the one that just
    fired; level is that closeness as a share of its own threshold."""

    def __init__(self, threshold=None, patience=None, words=None):
        from openwakeword.model import Model

        from openwakeword.utils import download_models

        self.words = [word_of(w) for w in (words or trained_words() or [WORDS["diablo"]])]
        self.thresholds, self.patiences = {}, {}
        for w in self.words:
            info = meta(w)
            self.thresholds[w.name] = float(threshold if threshold is not None else info.get("threshold", 0.8))
            self.patiences[w.name] = int(patience or info.get("patience", PATIENCE))
        download_models(model_names=["__none__"])
        self.model = Model(wakeword_models=[str(w.model) for w in self.words], inference_framework="onnx")
        self.scores = {w.name: 0.0 for w in self.words}
        self.runs = {w.name: 0 for w in self.words}
        self.word = self.words[0].name
        self.mtimes = {w.name: w.model.stat().st_mtime for w in self.words}
        self.known = {w.name for w in self.words}

    @property
    def lead(self):
        return max(self.scores, key=lambda n: self.scores[n] / self.thresholds[n])

    @property
    def last(self):
        return self.scores[self.word]

    @property
    def threshold(self):
        return self.thresholds[self.word]

    @property
    def level(self):
        return self.scores[self.lead] / self.thresholds[self.lead]

    def feed(self, chunk):
        found = self.model.predict(chunk)
        fired = None
        for w in self.words:
            name = w.name
            self.scores[name] = float(found[w.model.stem])
            self.runs[name] = self.runs[name] + 1 if self.scores[name] >= self.thresholds[name] else 0
            if self.runs[name] >= self.patiences[name] and (fired is None or self.scores[name] / self.thresholds[name]
                                                            > self.scores[fired] / self.thresholds[fired]):
                fired = name
        if fired is not None:
            for name in self.runs:
                self.runs[name] = 0
            self.word = fired
            return True
        self.word = self.lead
        return False

    def reset(self):
        self.model.reset()
        for name in self.runs:
            self.runs[name] = 0

    def stale(self):
        """A model retrained, or a name trained for the first time, since this one loaded."""
        try:
            if any(w.model.stat().st_mtime != self.mtimes[w.name] for w in self.words):
                return True
        except OSError:
            return False
        return any(w.name not in self.known for w in trained_words())
