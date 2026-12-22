"""How talking over him without his name does: how often it is caught, how soon, what of the first words is lost, and how
often he stops for something else (docs/ears.md, Talking over him).

    nice .venv-voice/bin/python -m evals.talkover [--minutes 20] [--sounds FOLDER] [--kept] [--seed 0] [--out results.json]

Everybody is a computer voice (voices.py) and the reply plays through the ears' own output, an invented room, the echo
canceller and the noise filter, into the same watch the ears use. --sounds takes a folder with a folder of recordings per kind of
sound (coughing, typing, music, ...), which are played in the room and through the speakers in turn. --kept lets the owner's
kept dictations do the talking, against the owner's own print; it runs on the box that keeps them, and only numbers come out.
It needs deploy/talkover-install.sh, libspeexdsp and the speech to text the ears use. --minutes is how long the other sounds
play in all; about a third of it is computing time on one idle core."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import room, run, voices

RATE = room.RATE
STRETCH_S = 60.0
READ_S, PASSED_S = 0.45, 0.08


def stretch(rng, clips, level, gap, seconds=STRETCH_S):
    """The clips one after the other in a room of their own, with pauses, at some level each."""
    from scipy.signal import fftconvolve

    out, at = np.zeros(int(seconds * RATE), dtype=np.float32), rng.uniform(3.0, 5.0)
    walls = room.response(int(rng.integers(1 << 30)), rt60=rng.uniform(0.2, 0.5), direct=rng.uniform(0.4, 0.9))
    while at < seconds - 1.0:
        clip = clips(rng)
        clip = room.at_level(fftconvolve(clip, walls)[:len(clip)], rng.uniform(*level))
        start = int(at * RATE)
        piece = clip[:len(out) - start]
        out[start:start + len(piece)] += piece
        at += len(clip) / RATE + rng.uniform(*gap)
    return out


def bursts(rng):
    """Something like a cough: noise that comes at once and dies away."""
    t = np.arange(int(rng.uniform(0.15, 0.45) * RATE)) / RATE
    wide = np.convolve(rng.standard_normal(len(t)), np.ones(int(rng.integers(3, 12))), mode="same")
    return (wide * np.exp(-t / rng.uniform(0.05, 0.15))).astype(np.float32)


def clicks(rng):
    out = np.zeros(int(0.9 * RATE), dtype=np.float32)
    for at in np.cumsum(rng.uniform(0.08, 0.25, 5)):
        t = np.arange(int(0.012 * RATE)) / RATE
        piece = rng.standard_normal(len(t)) * np.exp(-t / 0.002)
        out[int(at * RATE):][:len(piece)] += piece[:len(out) - int(at * RATE)]
    return out


def spoken_by(names, lines):
    return lambda rng: voices.say(lines[int(rng.integers(len(lines)))], names[int(rng.integers(len(names)))])["audio"]


def recordings(folder):
    import soundfile
    from scipy.signal import resample_poly

    files = sorted(path for path in Path(folder).rglob("*") if path.suffix.lower() in (".wav", ".flac", ".ogg", ".opus", ".mp3"))

    def clip(rng):
        path = files[int(rng.integers(len(files)))]
        info = soundfile.info(str(path))
        begin = int(rng.uniform(0.0, max(0.0, info.duration - 20.0)) * info.samplerate)
        audio, rate = soundfile.read(str(path), start=begin, frames=int(20 * info.samplerate), dtype="float32", always_2d=True)
        audio = audio.mean(axis=1)
        return (audio if rate == RATE else resample_poly(audio, RATE // 100, rate // 100)).astype(np.float32)

    return clip if files else None


def kinds(sounds):
    """(name, clips, how loud, the pauses between them, whether the speakers play it)."""
    some = [("a cough", bursts, (-40, -18), (0.5, 5), False), ("typing", clicks, (-52, -30), (0, 2), False),
            ("another person", spoken_by(voices.STRANGERS, voices.LEARNED + voices.SAYS), (-46, -24), (0.2, 3), False),
            ("another person's stop", spoken_by(voices.STRANGERS, voices.STOPS), (-42, -22), (1.5, 6), False),
            ("a video with speech", spoken_by(voices.STRANGERS, voices.LEARNED), (-40, -18), (0.2, 2), True), ("nothing but his own voice", None, None, None, False)]
    for folder in sorted(Path(sounds).iterdir()) if sounds else ():
        clips = recordings(folder) if folder.is_dir() else None
        if clips:
            some += [(folder.name, clips, (-48, -22), (0, 3), False), (f"{folder.name}, from the speakers", clips, (-40, -18), (0, 3), True)]
    return some


def onset(vad, audio):
    """When the first word starts in it, or None."""
    vad.reset()
    speech = [vad.prob(audio[at:at + 512]) >= 0.5 for at in range(0, len(audio) - 511, 512)]
    return next((at * 512 / RATE for at in range(len(speech) - 3) if sum(speech[at:at + 4]) >= 3), None)


def his_clips(rng, count):
    """(the clips of the owner that talk over him, the bare stops, the sounds of listening), from the kept dictations."""
    from voice import dictation, wake
    from voice.modules.talkover import words

    index = dictation.load_index()["clips"]
    names = sorted(name for name, entry in index.items() if dictation.usable(entry) and not dictation.held(name) and 3.0 <= entry.get("seconds", 0) <= 30.0)
    names = [names[at] for at in rng.permutation(len(names))[:count * 4]]
    plain = lambda name: words.kind(str(index[name].get("text") or ""))
    return [wake.read_wav(dictation.CLIPS / name)[:8 * RATE] for name in names if plain(name) != words.BACK][:count], [], []


def row(name, rows):
    caught = [each for each in rows if each["caught"]]
    first = [each["first"] for each in caught if each.get("first")]
    middle = lambda key: round(float(np.median([each[key] for each in rows if each[key] is not None] or [np.nan])), 2)
    return {"kind": name, "of": len(rows), "stopped": len(caught), "quiet_s": middle("quiet_s"), "stop_s": middle("stop_s"),
            "first_words_kept": f"{sum(kept for kept, _ in first)}/{sum(of for _, of in first)}"}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m evals.talkover", description=__doc__.split("\n\n")[0])
    parser.add_argument("--minutes", type=float, default=20.0)
    parser.add_argument("--sounds")
    parser.add_argument("--kept", action="store_true")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    from voice import ears, stt
    from voice.config import load_config
    from voice.modules.talkover import talkover, voice
    from voice.vad import SileroVAD

    cfg, rng = load_config(), np.random.default_rng(args.seed)
    vad, listen = SileroVAD(cfg["silero_path"]), SileroVAD(cfg["silero_path"])
    if not voice.MODEL.exists():
        sys.exit("the voice model is missing: run deploy/talkover-install.sh")
    if args.kept:
        mine = voice.his()
        talks, stops, backs = his_clips(rng, 40)
    else:
        mine = voice.mean([voice.embed(voices.say(line, voices.OWNER)["audio"]) for line in voices.LEARNED])
        talks, stops, backs = ([voices.say(line, voices.OWNER)["audio"] for line in lines] for lines in (voices.SAYS, voices.STOPS, voices.BACKS))
    if mine is None:
        sys.exit("there is no print of the owner's voice yet: run deploy/talkover-install.sh")

    def score(clip):
        found = voice.embed(clip)
        return None if found is None else float(mine @ found)

    def read(clip):
        text = ears.transcribe(clip, cfg)
        return "" if stt.is_noise(text) else text

    tools = (vad, score, read, lambda answer: PASSED_S if answer.voice == talkover.OTHER else READ_S)
    results = []
    for name, clips, wary in (("he talks over him", talks, False), ("the same after somebody else", talks, True), ("a bare stop", stops, False),
                              ("mm and yeah", backs, False)):
        rows = []
        for clip in clips:
            clip = room.at_level(clip, rng.uniform(-36.0, -22.0))
            begin = onset(listen, clip)
            if begin is None:
                continue
            found = run.cut_in(rng, voices.replies(rng, (voices.HIM, voices.HER)[len(rows) % 2]), clip, begin, *tools, wary=wary)
            if found["caught"]:
                found["first"] = run.first_kept(read(found.pop("said")), read(found.pop("lead")))
            rows.append(found)
        if rows:
            results.append(row(name, rows))
            print(json.dumps(results[-1]), flush=True)
    among = kinds(args.sounds)
    total = {}
    for at in range(max(len(among), round(args.minutes * 60 / STRETCH_S))):
        name, clips, level, gap, speakers = among[at % len(among)]
        sound = np.zeros(int(STRETCH_S * RATE), dtype=np.float32) if clips is None else stretch(rng, clips, level, gap)
        found = run.others(rng, voices.replies(rng, (voices.HIM, voices.HER)[at % 2], STRETCH_S + 10), np.zeros_like(sound) if speakers else sound, *tools,
                           media=sound if speakers else None)
        for each in (total.setdefault(name, {"hours": 0.0, "stops": 0, "dips": 0}), total.setdefault("in all", {"hours": 0.0, "stops": 0, "dips": 0})):
            each["hours"] += found["seconds"] / 3600.0
            each["stops"] += found["cuts"]
            each["dips"] += found["hushes"]
    for name, each in total.items():
        results.append({"kind": name, "hours": round(each["hours"], 2), "stops": each["stops"], "stops_per_hour": round(each["stops"] / each["hours"], 2),
                        "dips_per_hour": round(each["dips"] / each["hours"], 1)})
        print(json.dumps(results[-1]), flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
