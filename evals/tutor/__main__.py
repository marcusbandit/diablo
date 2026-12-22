"""How well a model teaches (hub/parts/practice/tutor.py), on invented lines, with real calls.

    python -m evals.tutor [--repeat N] [--model "<provider>|<model>|<effort>"] [--quiet]

It needs the key of the model's provider in the hub's settings, so run it on the Pi. A line is right when the
model calls it what it is and credits the word he used. A question counts as bad when practice could not ask it and
would fall back to a scene of its own (tutor.opens). Replies are printed, since how they read is for a person to judge.
"""

import argparse
import asyncio
import os
import statistics
import time
from unittest import mock

from hub import answers, db, personas
from hub.parts.practice import practice_words, teaching, tutor
from hub.mcp_server import DB_PATH

from .lines import LINES


def item(word, kind):
    found = word if isinstance(word, dict) else practice_words.BY_LINE[word]
    return dict(found, kind=kind, target=found["words"][0]["word"],
                accept=found["accept"] if kind == answers.MEAN else [found["line"], found["reading"]])


def following(entry):
    return item("猫" if entry["word"] != "猫" else "水", answers.SAY if entry["kind"] == answers.MEAN else answers.MEAN)


def told(entry):
    open_one = item(entry["word"], entry["kind"])
    near = entry["kind"] == answers.SAY and any(answers.near(one, open_one["accept"]) for one in entry["heard"]) \
        and not answers.clearly_other(entry["heard"], open_one["accept"])
    return tutor.prompt(open_one, entry["asked"], entry["heard"], following(entry), [*entry["before"], ("You", entry["asked"])], entry["standing"],
                        known=[{"word": one["line"], "meaning": one["meaning"]} for one in practice_words.BANK[:12]], aid=teaching.of(open_one["target"]), close=open_one["line"] if near else "", scene=teaching.scene(open_one),
                        small=entry["small"])


def problems(entry, found):
    """What is wrong with the model's answer to a line, in words."""
    if found is None:
        return ["no answer"]
    out = [] if found["answer"] in entry["answer"] else [f"called {found['answer']}, is {' or '.join(entry['answer'])}"]
    if entry["used"] and answers.sound(entry["used"]) not in map(answers.sound, found["used"]):
        out.append(f"no credit for {entry['used']}")
    word = item(entry["word"], entry["kind"])["reading"]
    if entry["missed"] is not None and entry["missed"] != (answers.sound(word) in map(answers.sound, found["missed"])):
        out.append("the word is not among the missed" if entry["missed"] else "the word is among the missed")
    if entry["explains"] and entry["explains"] not in found["explained"]:
        out.append(f"{entry['explains']} is not explained")
    if entry["corrected"] is not None and entry["corrected"] != found["corrected"]:
        out.append("he was given the word, and it does not say so" if entry["corrected"] else "he was not given the word")
    if entry["stays"] and found["next"]:
        out.append("it moves on")
    return out


async def score(repeat, quiet):
    took, right, bad_questions = [], 0, 0
    for at, entry in enumerate([LINES[0], *LINES * repeat]):
        begun = time.monotonic()
        found = await tutor.turn(personas.MILIM, told(entry))
        if not at:
            continue
        took.append(time.monotonic() - begun)
        wrong = problems(entry, found)
        right += not wrong
        asks = found and found["ask"]
        bad_questions += bool(asks) and not tutor.opens(asks, following(entry) if found["next"] else item(entry["word"], entry["kind"]))
        if wrong or not quiet:
            print(f"{entry['title']}: {'; '.join(wrong) or 'right'} ({took[-1]:.2f} s)")
            if found:
                print(f"    {found['say']} {found['ask']}")
    took.sort()
    print(f"\n{right}/{len(took)} lines right, {bad_questions} questions not fit to ask, median {statistics.median(took):.2f} s, "
          f"nine in ten within {took[int(len(took) * 0.9)]:.2f} s")


def main():
    parser = argparse.ArgumentParser(prog="python -m evals.tutor")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--model", default="")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    db.init(os.environ.get("DIABLO_HUB_DB") or DB_PATH)
    picked = tutor.chosen((lambda key: args.model) if args.model else tutor.settings.get)
    print("|".join(picked) + "\n")
    with mock.patch.object(tutor, "chosen", return_value=picked):
        asyncio.run(score(max(1, args.repeat), args.quiet))


if __name__ == "__main__":
    main()
