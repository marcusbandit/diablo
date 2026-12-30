"""How well a real model reads what a reminder is for and plans it on a day that slips, on invented days.

    python -m evals.replan [--only WORDS] [--repeat N] [--dry]

Each day costs one judgement, and each different reminder one reading of its purpose, with the model and the prompts the hub uses
(hub/parts/reminders/planner.py). It needs a logged-in claude CLI and no hub. --dry checks the days without asking anybody.
"""

import argparse
import datetime as dt
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hub import db
from hub.parts.reminders import day, ledger, planner

from .days import DAYS

DATE = dt.date(2026, 11, 10)
NOON = dt.datetime.combine(DATE, dt.time(12), day.ZONE).timestamp()
AT_ONCE = 6


def at(text):
    return day.on_its_day(text, NOON)


def row(each):
    own = at(each["own"])
    return {"id": 7, "text": each["text"], "repeats": each["repeats"], "status": "active", "kind": "remind", "next": f"today {each['own']}",
            "next_due": own, "conditions": {"awake": True}, "purpose": {"why": each["goal"], "by": "asked"}, "created_at": 0}


def seen(each, rows):
    now, logged = at(each["now"]), [{"at": at(when), "what": what} for when, what in each.get("records", ())]
    return {"now": now, "start": at("04:00"), "bed": at(each["bed"]), "asleep": False, "where": each.get("where", "home"), "rows": rows, "line": 0,
            "records": logged, "lately": logged,
            "calendar": [{"at": at(when), "end": at(end), "what": what} for when, end, what in each.get("calendar", ()) if at(end) >= now],
            "words": [{"what": what, "until": at("23:59")} for what in each.get("words", ())],
            "talk": [{"id": number, "ts": at(when), "role": "user", "text": text} for number, (when, text) in enumerate(each.get("talk", ()), 1)]}


def read(each):
    found = planner.read_purposes([row(each)], [row(each)], at("04:30"), at(each["bed"]))[7]
    return {**found, "why": each["goal"]}


def run(each, purpose):
    """(what is wrong with it, or "", what became of it) for one day."""
    mine = {**row(each), "purpose": purpose}
    state = each.get("state", planner.AHEAD)
    item = planner.item(mine, at(each.get("at", each["own"])), at(each["own"]), state, since=at(each["since"]) if each.get("since") else None)
    look = seen(each, [mine])
    end = planner.settle(planner.judge([item], look).get(0), item, look)
    told = f"{end['do']} {day.clock_text(end['at']) if end['at'] else ''} {end['text']!r} because {end['why']}"
    return wrong(each, end, purpose), told


def wrong(each, end, purpose):
    if purpose["place"] not in each["place"] or each.get("critical", False) not in (None, purpose["critical"]):
        return f"it is done {purpose['place']}, critical {purpose['critical']}"
    if each["room"] is not None and bool(purpose["room_min"]) != each["room"]:
        return f"room to move is {purpose['room_min']} min"
    if end["do"] not in each["want"]:
        return f"{end['do']} instead of {' or '.join(sorted(each['want']))}"
    if end["do"] == planner.MOVE and not at(each["between"][0]) <= end["at"] <= at(each["between"][1]):
        return f"at {day.clock_text(end['at'])}, outside {' to '.join(each['between'])}"
    if each.get("says") and each["says"] not in end["text"]:
        return f"the line does not say {each['says']}"
    if each.get("unsaid") and each["unsaid"] in (end["text"] or each["text"]):
        return f"the line says {each['unsaid']}"
    if each.get("reworded") and not end["text"]:
        return "the line still says it as certain"
    return ""


def checked():
    """What is wrong with the days themselves."""
    out = [f"{each['name']}: a move with no times" for each in DAYS if "move" in each["want"] and "between" not in each]
    return out + [f"{each['name']}: more than one like it" for each in DAYS if sum(other["name"] == each["name"] for other in DAYS) > 1]


def main():
    parser = argparse.ArgumentParser(prog="python -m evals.replan")
    parser.add_argument("--only", default="")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--dry", action="store_true")
    options = parser.parse_args()
    if options.dry:
        for each in DAYS:
            planner.prompt([planner.item({**row(each), "purpose": {"room_min": 60, "by": "read"}}, at(each["own"]), at(each["own"]), planner.AHEAD)], seen(each, [row(each)]))
        print("\n".join(checked()) or f"{len(DAYS)} days are in order")
        return 1 if checked() else 0
    days = [each for each in DAYS if options.only in each["name"]]
    with tempfile.TemporaryDirectory(prefix="diablo-replan-") as folder, ThreadPoolExecutor(AT_ONCE) as pool:
        db.init(str(Path(folder) / "eval.db"))
        ledger.STATE = Path(folder) / "due.json"
        goals = {each["goal"]: each for each in days}
        purposes = dict(zip(goals, pool.map(read, goals.values())))
        for goal, purpose in purposes.items():
            print(f"{goals[goal]['text']}\n    room {purpose['room_min']} min, from {purpose['not_before'] or 'any'} to {purpose['not_after'] or 'any'}, "
                  f"apart {purpose['apart_min']} {purpose['apart_of']}, place {purpose['place']}{', critical' if purpose['critical'] else ''}\n    {purpose['timing']}")
        tries = [each for each in days for _ in range(options.repeat)]
        results = list(pool.map(lambda each: run(each, purposes[each["goal"]]), tries))
    print()
    for each, (fault, told) in zip(tries, results):
        print(f"{'WRONG' if fault else 'ok   '} {each['name']}: {told}{f'  [{fault}]' if fault else ''}")
    right = sum(not fault for fault, _ in results)
    print(f"\n{right}/{len(results)} days planned well")
    return 0 if right == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
