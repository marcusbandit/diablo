"""How talking over him without his name does: how often it is caught, how soon, what of the first words is lost, and how
often he stops, or takes a line just after a reply, for something else (docs/ears.md, Talking over him).

    nice .venv-voice/bin/python -m evals.talkover [--minutes 20] [--sounds FOLDER] [--kept] [--seed 0] [--out results.json]

Everybody is a computer voice (voices.py) and the reply plays through the ears' own output, an invented room, the echo
canceller and the noise filter, into the same watch the ears use. Every reply is met off its guard, as after a quiet minute,
which is when a wrong stop is likeliest. A stop later than run.LATE_S is told as late and counts as missed. --sounds takes a folder with a folder of recordings per kind of sound (coughing, typing,
music, ...), which are played in the room and through the speakers in turn. --kept lets the owner's kept dictations do the
talking, those the print is never made from, against the owner's own print. A word alone is told without the takes of how
the owner says it, which may come from the very same recordings; over the other sounds --kept judges with those too, as the ears do. The ears keep only those that sounded like the
owner at the time. No bare stop is among them, so every word that stands alone in them is taken for one: whose voice it is
is what a short word makes hard, and that it reads as "stop" is given. A clip nobody can read a word in is left out. It runs
on the box that keeps them, and only numbers come out. The computer voices are few and say few things, so ten hours of them are the same few minutes over and over:
a number to act on takes --sounds with hours of recordings. It needs deploy/talkover-install.sh, libspeexdsp and the speech to text the ears
use. --minutes is how long the other sounds play in all; about a third of it is computing time on one idle core."""

import argparse
import collections
import json
import sys
from pathlib import Path

import numpy as np

from . import room, run, voices

RATE = room.RATE
STRETCH_S = 60.0
READ_S, PASSED_S, SLOWER = 0.45, 0.08, 0.35
LEVEL_DB = (-44.0, -22.0)
WORD_S, WORD_ALONE_S = (0.25, 0.8), 0.16
MISSED = {"caught": False, "at_once": False, "stopped_early": False, "stopped": False, "quiet_s": None, "stop_s": None}


def walls(rng):
    """Another room, for what is said or done in it away from the mic."""
    from scipy.signal import fftconvolve

    ir = room.response(int(rng.integers(1 << 30)), rt60=rng.uniform(0.2, 0.5), direct=rng.uniform(0.4, 0.9))
    return lambda clip: fftconvolve(clip, ir)[:len(clip)].astype(np.float32)


def stretch(rng, clips, level, gap, seconds=STRETCH_S):
    """The clips one after the other in a room of their own, with pauses, at some level each."""
    out, at, through = np.zeros(int(seconds * RATE), dtype=np.float32), rng.uniform(3.0, 5.0), walls(rng)
    while at < seconds - 1.0:
        clip = room.at_level(through(clips(rng)), rng.uniform(*level))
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
    for at in np.cumsum(rng.uniform(0.08, 0.17, 5)):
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
    """Clips of the owner to talk over him with, of the kept dictations those no print is made from."""
    from voice import dictation, wake
    from voice.modules.talkover import words

    index = dictation.load_index()["clips"]
    names = sorted(name for name, entry in index.items() if dictation.usable(entry) and dictation.held(name) and 3.0 <= entry.get("seconds", 0) <= 30.0)
    names = [names[at] for at in rng.permutation(len(names))[:count * 4]]
    plain = lambda name: words.kind(str(index[name].get("text") or ""))
    return [wake.read_wav(dictation.CLIPS / name)[:8 * RATE] for name in names if plain(name) != words.BACK][:count]


def alone(vad, audio):
    """Every short word that stands between two pauses in it, with some of each pause."""
    vad.reset()
    speech = [vad.prob(audio[at:at + 512]) >= 0.5 for at in range(0, len(audio) - 511, 512)]
    runs, need = [], int(WORD_ALONE_S * RATE / 512)
    for at, said in enumerate(speech):
        if said and runs and at - runs[-1][1] < need:
            runs[-1][1] = at + 1
        elif said:
            runs.append([at, at + 1])
    fade = np.linspace(0.0, 1.0, int(0.02 * RATE), dtype=np.float32)
    for n, (begin, end) in enumerate(runs):
        before = begin - (runs[n - 1][1] if n else 0)
        after = (runs[n + 1][0] if n + 1 < len(runs) else len(speech)) - end
        if WORD_S[0] <= (end - begin) * 512 / RATE <= WORD_S[1] and min(before, after) >= need:
            word = audio[(begin - before // 2) * 512:(end + after // 2) * 512].astype(np.float32)
            word[:len(fade)] *= fade
            word[-len(fade):] *= fade[::-1]
            yield np.pad(word, int(0.2 * RATE))


def around(rng, at):
    """What else goes on while somebody talks over him, by turns: nothing, another person, typing, a video."""
    clips, level, gap, speakers = ((None, None, None, False), (spoken_by(voices.STRANGERS, voices.LEARNED), (-48, -38), (0.2, 3), False),
                                   (clicks, (-52, -36), (0, 2), False), (spoken_by(voices.STRANGERS, voices.LEARNED), (-36, -24), (0.2, 2), True))[at % 4]
    sound = None if clips is None else stretch(rng, clips, level, gap, seconds=30.0)
    return {"media" if speakers else "bed": sound}


def row(name, rows):
    caught = [each for each in rows if each["caught"]]
    first = [each["first"] for each in caught if each.get("first")]
    middle = lambda key: next((round(float(np.median(each)), 2) for each in [[row[key] for row in rows if row[key] is not None]] if each), None)
    return {"kind": name, "of": len(rows), "stopped": len(caught), "late": sum(each["stopped"] and not each["caught"] and not each["stopped_early"] for each in rows), "at_once": sum(each["at_once"] for each in rows), "quiet_s": middle("quiet_s"), "stop_s": middle("stop_s"),
            "first_words_kept": f"{sum(kept for kept, _ in first)}/{sum(of for _, of in first)}", "stopped_before_a_word": sum(each["stopped_early"] for each in rows)}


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
    from voice.modules.talkover import takes as said, voice
    from voice.vad import SileroVAD

    cfg, rng = load_config(), np.random.default_rng(args.seed)
    vad, listen = SileroVAD(cfg["silero_path"]), SileroVAD(cfg["silero_path"])
    if not all(voice.model(name).exists() for name in voice.MODELS):
        sys.exit("a voice model is missing: run deploy/talkover-install.sh")
    if args.kept:
        prints = [voice.his(name) for name in voice.MODELS]
        talks, backs = his_clips(rng, 40), []
        stops = [word for clip in talks for word in alone(listen, clip)]
    else:
        prints = [voice.mean([voice.embed(voices.say(line, voices.OWNER)["audio"], name) for line in voices.LEARNED]) for name in voice.MODELS]
        talks, stops, backs = ([voices.say(line, voices.OWNER)["audio"] for line in lines] for lines in (voices.SAYS, voices.STOPS, voices.BACKS))
    if any(each is None for each in prints):
        sys.exit("there is no print of the owner's voice yet: run deploy/talkover-install.sh")

    def score(clip):
        found = voice.embed(clip)
        return None if found is None else float(prints[0] @ found)

    def known(text, clip):
        found = said.print_of(clip)
        return None if found is None else said.is_his(found, against)

    against, score.known = said.against(np.concatenate(prints)), known

    def read(clip):
        text = ears.transcribe(clip, cfg)
        return "" if stt.is_noise(text) else text

    takes = lambda read: (READ_S if read else PASSED_S) * rng.lognormal(0.0, SLOWER)
    tools, given = (vad, score, read, takes), (vad, score, lambda clip: voices.STOPS[0], takes)
    results, wrong = [], 0
    talk_over = lambda wary: lambda *args, **around: run.cut_in(*args, wary=wary, **around)
    for name, clips, scene in (("he talks over him", talks, talk_over(False)), ("the same on his guard", talks, talk_over(True)), ("as a reply ends", talks, run.answer),
                               ("a bare stop", stops, talk_over(False)), ("mm and yeah", backs, talk_over(False))):
        rows = []
        for at, clip in enumerate(clips):
            clip = room.at_level(clip if args.kept else walls(rng)(clip), rng.uniform(*LEVEL_DB))
            begin = onset(listen, clip)
            if begin is None:
                if clips is stops or read(clip):
                    rows.append(dict(MISSED))
                continue
            found = scene(rng, voices.replies(rng, (voices.HIM, voices.HER)[at % 2]), clip, begin, *(given if args.kept and clips is stops else tools), **around(rng, at))
            wrong += found["stopped"] if clips is backs else found["stopped_early"]
            if found["caught"]:
                found["first"] = run.first_kept(read(found.pop("said")), read(found.pop("lead")))
            rows.append(found)
        if rows:
            results.append(row(name, rows))
            print(json.dumps(results[-1]), flush=True)
    theirs, lent = spoken_by(voices.STRANGERS, voices.LEARNED + voices.SAYS), []
    for at, clip in enumerate((backs or stops) * 8):
        his, other = (room.at_level(sound, rng.uniform(*LEVEL_DB)) for sound in (clip if args.kept else walls(rng)(clip), walls(rng)(theirs(rng))))
        lent.append(run.and_then(rng, voices.replies(rng, (voices.HIM, voices.HER)[at % 2]), his, other, *tools, wary=at % 4 > 1, theirs_first=at % 8 > 3))
    results.append({"kind": "a word of his, then somebody else", "tries": len(lent), "stops": sum(each["stops"] for each in lent)})
    wrong += results[-1]["stops"]
    print(json.dumps(results[-1]), flush=True)
    if args.kept:
        score.known = said.known
    among = kinds(args.sounds)
    total = {}
    for at in range(max(len(among), round(args.minutes * 60 / STRETCH_S))):
        name, clips, level, gap, speakers = among[at % len(among)]
        sound = np.zeros(int(STRETCH_S * RATE), dtype=np.float32) if clips is None else stretch(rng, clips, level, gap)
        found = run.others(rng, voices.replies(rng, (voices.HIM, voices.HER)[at % 2], STRETCH_S + 10), np.zeros_like(sound) if speakers else sound, *tools,
                           media=sound if speakers else None)
        for each in (total.setdefault(name, collections.Counter()), total.setdefault("in all", collections.Counter())):
            each.update({key: found[key] for key in ("seconds", "off_guard", "after", "cuts", "answers", "hushes")})
    for name, each in sorted(total.items(), key=lambda item: item[0] == "in all"):
        hours = each["seconds"] / 3600.0
        results.append({"kind": name, "hours": round(hours, 2), "hours_off_guard": round(each["off_guard"] / 3600.0, 2), "stops": each["cuts"],
                        "lines_taken_after": each["answers"], "dips_per_hour": round(each["hushes"] / hours, 1) if hours else None})
        print(json.dumps(results[-1]), flush=True)
    results.append({"kind": "wrong stops in all", "stops": wrong + total["in all"]["cuts"] + total["in all"]["answers"]})
    print(json.dumps(results[-1]), flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
