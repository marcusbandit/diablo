"""How well Jev picks packs (hub/packs.py), on invented lines, with real calls.

    python -m evals.packs [--repeat N]

It needs the OpenRouter key in the hub's settings, so run it on the Pi. Each line is asked twice,
with and without the pack questions, so the delay they add is measured on the same lines. A pick is
right when every pack the line needs is there and nothing is that it neither needs nor may have.
A miss costs him one load_pack call, an extra one a few hundred tokens.
"""

import argparse
import os
import statistics

from hub import db, jev, packs
from hub.mcp_server import DB_PATH

from .lines import HELD_OUT, LINES


def main():
    parser = argparse.ArgumentParser(prog="python -m evals.packs")
    parser.add_argument("--repeat", type=int, default=1)
    repeat = parser.parse_args().repeat
    db.init(os.environ.get("DIABLO_HUB_DB") or DB_PATH)
    for title, lines in (("Lines the wording was settled on", LINES), ("Held out", HELD_OUT)):
        print(f"{title}\n")
        score(lines * repeat)
        print()


def score(lines):
    right = needed = found = extra = silent = asked = 0
    with_packs, without = [], []
    for entry in lines:
        answer = jev.decide(entry["say"], entry["card"], extra=packs.questions())
        plain = jev.decide(entry["say"], entry["card"])
        if answer is None:
            silent += 1
            continue
        asked += 1
        with_packs.append(answer["ms"])
        if plain:
            without.append(plain["ms"])
        got = set(packs.picked(answer))
        missed, more = entry["needs"] - got, got - entry["needs"] - entry["may"]
        needed, found, extra = needed + len(entry["needs"]), found + len(entry["needs"] & got), extra + len(more)
        right += not missed and not more
        if missed or more:
            print(f"{entry['say'][:62]:64} missed {sorted(missed) or '-'}  extra {sorted(more) or '-'}")
    print(f"\n{right}/{asked} lines exactly right, {found}/{needed} needed packs picked, {extra} picked for nothing, {silent} without an answer")
    if with_packs and without:
        print(f"Jev median {statistics.median(with_packs):.0f} ms with the packs, {statistics.median(without):.0f} ms without")


if __name__ == "__main__":
    main()
