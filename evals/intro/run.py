"""The intro line eval: invented conversations through Jev and the prepared lines (hub/intro.py).

    python -m evals.intro                 every scenario once
    python -m evals.intro order lookup    only these
    python -m evals.intro --times 3       each one three times
    python -m evals.intro --dry           no call: the checker against each scenario's good and bad reading

It needs the OpenRouter key in the hub's settings, so run it on the Pi after a change to the questions
in hub/intro.py or to the lines. The dry run is part of the tests.
"""

import argparse
import os
import random
import statistics
import time

from hub import answerwindow, db, intro, jev
from hub.mcp_server import DB_PATH

from .scenarios import scenarios

GAP_S = 20
WORDS = 16


def rows(scenario, now):
    out = []
    for i, (who, words) in enumerate(scenario["talk"]):
        his = who == "he"
        persona = scenario["persona"] if his else who
        out.append({"id": i + 1, "ts": now - GAP_S * (len(scenario["talk"]) - i), "role": "user" if his else "assistant",
                    "text": words, "meta": {"persona": persona}})
    return out


def question(scenario):
    if not scenario.get("asked"):
        return None
    last = scenario["talk"][-1][1]
    return answerwindow.parse({"question": last.split(". ")[-1], "said": last, "persona": scenario["persona"], "age_s": 5},
                              scenario["say"], limit=answerwindow.WINDOW_S)


def state(scenario, now=None):
    now = time.time() if now is None else now
    told = intro.before_line(scenario["persona"], question(scenario), now=now, rows=rows(scenario, now))
    return intro.state(scenario["say"], scenario["persona"], told)


def reading(kind, topic, sure=1.0):
    return {intro.KIND: kind, f"{intro.KIND}_confidence": sure, intro.TOPIC: topic, f"{intro.TOPIC}_confidence": sure}


def said(scenario, answer):
    """What he would hear for a reading: a line, SILENT, or "" when there is none."""
    return intro.compose(scenario["say"], scenario["persona"], answer, question(scenario), random.Random(1))


def about(scenario, answer):
    """The subject the line named, or other when it named none."""
    sure = float((answer or {}).get(f"{intro.TOPIC}_confidence") or 0) >= intro.TOPIC_SURE
    return answer[intro.TOPIC] if sure and answer[intro.KIND] != intro.PICK and len(scenario["say"].split()) >= intro.TOPIC_WORDS else intro.OTHER


def problems(scenario, answer, line):
    """What is wrong with what he heard in this scenario, [] when it is fine."""
    if line in ("", intro.SILENT):
        return [] if scenario["silent"] else ["nothing was said"]
    found = ["it should have stayed silent"] if scenario["silent"] else []
    topic = about(scenario, answer)
    if topic != intro.OTHER and topic not in scenario.get("topics", []):
        found.append(f"it is about {topic}")
    if len(line.split()) > WORDS:
        found.append("too long")
    return found


def live(chosen, times):
    db.init(os.environ.get("DIABLO_HUB_DB") or DB_PATH)
    passed, took = 0, []
    for scenario in [s for s in chosen for _ in range(times)]:
        answer = jev.choose(state(scenario), intro.questions(), origin="jev eval")
        line = said(scenario, answer)
        wrong = problems(scenario, answer, line) if answer else ["no answer"]
        passed += not wrong
        took += [answer["ms"]] if answer else []
        print(f"{'FAIL' if wrong else 'ok  '} {scenario['id']:28} {(answer or {}).get('ms', 0):5.0f} ms  {line!r} {'; '.join(wrong)}")
    print(f"{passed} of {len(chosen) * times} passed" + (f", median {statistics.median(took):.0f} ms" if took else ""))
    return 0 if passed == len(chosen) * times else 1


def dry(chosen):
    """The checker against each scenario's own readings: good passes and bad is caught."""
    failed = []
    for scenario in chosen:
        good, bad = reading(*scenario["good"]), reading(*scenario["bad"])
        if problems(scenario, good, said(scenario, good)):
            failed.append(f"{scenario['id']}: the good reading fails")
        if not problems(scenario, bad, said(scenario, bad)):
            failed.append(f"{scenario['id']}: the bad reading passes")
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(prog="evals.intro")
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--dry", action="store_true")
    args = parser.parse_args(argv)
    chosen = [s for s in scenarios if not args.ids or s["id"] in args.ids]
    unknown = sorted(set(args.ids) - {s["id"] for s in scenarios})
    if unknown:
        parser.error("no scenario called " + ", ".join(unknown))
    if args.dry:
        failed = dry(chosen)
        print("\n".join(failed) or f"{len(chosen)} scenarios are sound")
        return 1 if failed else 0
    return live(chosen, args.times)
