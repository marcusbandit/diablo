"""The quick-line eval: invented conversations through the real fast model (hub/intro.py).

    python -m evals.intro                 every scenario once
    python -m evals.intro order lookup    only these
    python -m evals.intro --times 3       each one three times
    python -m evals.intro --dry           no model: the checker against each scenario's good and bad reply

It costs one Haiku call per run, so it is run on demand after a change to the quick line's rules or to
the conversation it is given. The dry run is part of the tests.
"""

import argparse
import asyncio
import re
import statistics
import time

from hub import answerwindow, intro, personas

from .scenarios import scenarios

GAP_S = 20
TOGETHER = 4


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


def prompt(scenario, now=None):
    now = time.time() if now is None else now
    talk = intro.conversation(scenario["persona"], now=now, rows=rows(scenario, now))
    return intro.prompt(scenario["say"], scenario["persona"], sir=False, nihongo="(No Japanese in this line.)",
                        asked=question(scenario), talk=talk)


def said(scenario, reply):
    """What he would hear for a model reply: a line, SILENT, or "" when the line is dropped."""
    asked = question(scenario)
    return intro.read(reply, answering=asked is not None and asked.quiet)


def problems(scenario, line):
    """What is wrong with a line said for this scenario, [] when it is fine."""
    wants = scenario["silent"]
    if line in ("", intro.SILENT):
        return ["nothing was said"] if wants is False else []
    found = ["it should have stayed silent"] if wants else []
    for name in ("expect", "reject"):
        pattern = scenario.get(name)
        if pattern and bool(re.search(pattern, line, re.I)) != (name == "expect"):
            found.append(f"{name} {pattern}")
    if len(line.split()) > 16:
        found.append("too long")
    return found


async def once(scenario, gate):
    async with gate:
        call = intro.threads.Quick(intro.VOICES[personas.of(scenario["persona"])] + intro.RULES, model=intro.MODEL,
                                   effort=intro.EFFORT)
        call.spare = asyncio.create_task(call._spawn())
        await asyncio.sleep(3)
        began = time.monotonic()
        reply = await call.ask(prompt(scenario))
        took = time.monotonic() - began
    line = said(scenario, reply)
    return scenario, reply, line, problems(scenario, line), took


async def live(chosen, times):
    gate = asyncio.Semaphore(TOGETHER)
    results = await asyncio.gather(*[once(s, gate) for s in chosen for _ in range(times)])
    for scenario, reply, _, wrong, took in results:
        print(f"{'FAIL' if wrong else 'ok  '} {scenario['id']:28} {took:4.1f} s  {reply!r} {'; '.join(wrong)}")
    passed = sum(1 for r in results if not r[3])
    print(f"{passed} of {len(results)} passed, median {statistics.median(r[4] for r in results):.2f} s")
    return 0 if passed == len(results) else 1


def dry(chosen):
    """The checker against each scenario's own replies: good passes and bad never reaches him unnoticed."""
    failed = []
    for scenario in chosen:
        if problems(scenario, said(scenario, scenario["good"])):
            failed.append(f"{scenario['id']}: the good reply fails")
        heard = said(scenario, scenario["bad"])
        if not problems(scenario, heard) and heard not in ("", intro.SILENT):
            failed.append(f"{scenario['id']}: the bad reply passes")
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
    return asyncio.run(live(chosen, args.times))
