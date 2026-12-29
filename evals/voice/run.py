"""The spoken-reply eval: how his lines said aloud at the desk sound, scored scenario by scenario.

    .venv-voice/bin/python -m evals.voice            every scenario once, real model calls
    .venv-voice/bin/python -m evals.voice --dry      the scenario file, the checker and the router, no model
    --only id,id   --repeat N   --jobs N   --label name

A real run costs one claude CLI session per scenario on the subscription login, so it never runs in
CI; the dry run does, through tests/test_voice_eval.py.

It drives the hub's own spoken path: the per-turn bracket of a line said aloud at his desk
(devices.KINDS voice, brains.prefix, the lock line, the recap of earlier turns from the messages
table), the router's pick for spoken lines (brains.pick_tier), and brains.run_claude with a
ClaudeSession, so the charter, the claude flags and the sentence splitter that feeds the voice are
the real ones. What it changes, all in a temp dir: the database, the brain home (with the shipped
skills), the state files, and the diablo MCP server, which offers the real tool list but answers
from fixtures (fake_tools.py). The CLI runs with this box's settings and CLAUDE.md files left out,
only its web and tool search tools, and no T3 servers, so nothing live is touched. Jev is off, so no
turn brings a pack (hub/packs.py): what passes here works when his pick is empty.
"""

import argparse
import asyncio
import contextvars
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from . import check
from .scenarios import scenarios as SCENARIOS

ROOT = Path(__file__).resolve().parents[2]
RUNS = Path(__file__).resolve().parent / "runs"
HOST = "hubbox"
ISOLATION = (
    "--strict-mcp-config",
    "--setting-sources", "project",
    "--tools", "WebSearch,WebFetch,ToolSearch,Skill",
    "--no-session-persistence",
)
REQUIRED = ("id", "title", "say", "good")
CURRENT = contextvars.ContextVar("conv", default="")
KNOWN = set(REQUIRED) | {"history", "fixture", "screen", "maxWords", "expect", "reject", "tools", "notTools"}


def validate(scenarios=SCENARIOS):
    """Problems with the scenario file, as sentences; empty when it is sound."""
    problems = []
    seen = set()
    for index, scenario in enumerate(scenarios):
        name = scenario.get("id") or f"#{index}"
        for key in REQUIRED:
            if not isinstance(scenario.get(key), str) or not scenario[key].strip():
                problems.append(f"{name}: {key} is missing")
        for key in set(scenario) - KNOWN:
            problems.append(f"{name}: unknown key {key}")
        if name in seen:
            problems.append(f"{name}: duplicate id")
        seen.add(name)
        if not re.fullmatch(r"[a-z0-9-]+", name):
            problems.append(f"{name}: ids are lower case words joined by hyphens")
        if "maxWords" in scenario and (not isinstance(scenario["maxWords"], int) or scenario["maxWords"] < 1):
            problems.append(f"{name}: maxWords must be a positive whole number")
        if scenario.get("screen", "unlocked") not in ("locked", "unlocked"):
            problems.append(f"{name}: screen is locked or unlocked")
        rule_names = [rule.get("name") for key in ("expect", "reject") for rule in scenario.get(key) or [] if isinstance(rule, dict)]
        for duplicate in sorted({n for n in rule_names if n and rule_names.count(n) > 1}):
            problems.append(f"{name}: two rules are named {duplicate}")
        for key in ("expect", "reject"):
            for rule in scenario.get(key) or []:
                if not isinstance(rule, dict) or not rule.get("name") or not rule.get("pattern"):
                    problems.append(f"{name}: each {key} rule has a name and a pattern")
                    continue
                if rule["name"] in check.TEXT_CHECKS:
                    problems.append(f"{name}: {rule['name']} is already a built-in check")
                try:
                    re.compile(rule["pattern"])
                except re.error as error:
                    problems.append(f"{name}: {rule['name']} does not compile ({error})")
        for key in ("tools", "notTools"):
            for pattern in scenario.get(key) or []:
                try:
                    re.compile(pattern)
                except (re.error, TypeError) as error:
                    problems.append(f"{name}: {key} {pattern!r} does not compile ({error})")
        for turn in scenario.get("history") or []:
            if turn.get("role") not in ("user", "assistant") or not str(turn.get("text") or "").strip():
                problems.append(f"{name}: each history turn has a role (user or assistant) and text")
            if not isinstance(turn.get("hoursAgo"), (int, float)) or turn["hoursAgo"] < 0:
                problems.append(f"{name}: each history turn says how many hours ago it was")
        if not isinstance(scenario.get("fixture") or {}, dict):
            problems.append(f"{name}: fixture maps tool names to answers")
        good = scenario.get("good")
        compiled = not any("does not compile" in p and p.startswith(f"{name}:") for p in problems)
        if isinstance(good, str) and compiled:
            failed = [k for k, ok in check.text_checks(scenario, good).items() if not ok]
            if failed:
                problems.append(f"{name}: the good reply fails {', '.join(failed)}")
    return problems


class Hub:
    """The hub's modules, pointed at a temp dir before anything reads its paths."""

    def __init__(self, workdir):
        self.workdir = Path(workdir)
        self.saved = []
        self.env = {key: os.environ.get(key) for key in ("DIABLO_HOME", "DIABLO_HUB_DB", "DIABLO_AUTOSHIP", "DIABLO_LOCK_STATE")}
        os.environ["DIABLO_HOME"] = str(self.workdir / "home")
        os.environ["DIABLO_LOCK_STATE"] = str(self.workdir / "lockguard")
        os.environ["DIABLO_HUB_DB"] = str(self.workdir / "hub.db")
        os.environ["DIABLO_AUTOSHIP"] = "0"
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from hub import brains, context, db, devices, lockguard, route, settings

        self.brains, self.context, self.db, self.lockguard, self.route = brains, context, db, lockguard, route
        self.real_collect = brains.collect_object
        self.patch(db, "_conn", db._conn)
        self.patch(db, "_path", db._path)
        db.init(os.environ["DIABLO_HUB_DB"])
        settings.set_setting("jev.enabled", "off")
        settings.set_setting("threads.enabled", "off")
        self.patch(route, "LOG", self.workdir / "route.jsonl")
        self.patch(brains, "STATE", self.workdir / "state")
        self.patch(lockguard, "STATE", self.workdir / "lockguard")
        self.patch(lockguard, "LOG", self.workdir / "lockguard" / "locked.log")
        self.patch(brains, "host_line", lambda: f"[running on {HOST}]")
        self.patch(brains, "collect_object", self.collect)
        self.patch(brains, "mcp_config", self.mcp_config)
        self.origin = devices.KINDS["voice"]
        self.servers = {}
        self.calls = {}

    def patch(self, owner, name, value):
        self.saved.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)

    def close(self):
        """Puts back every module value and env var it changed, so a test process carries on as before."""
        for owner, name, value in reversed(self.saved):
            setattr(owner, name, value)
        self.saved.clear()
        for key, value in self.env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def collect(self, turn, name, arguments):
        self.calls.setdefault(CURRENT.get(), []).append(short_name(name))
        return self.real_collect(turn, name, arguments)

    def mcp_config(self, conv, turn_key="main", persona=None, asks=None, key=""):
        fixture, log, screen = self.servers[conv]
        env = {key: value for key, value in os.environ.items() if key.startswith("DIABLO_")}
        env.update({
            "DIABLO_CONVERSATION": conv,
            "DIABLO_EVAL_FIXTURE": str(fixture),
            "DIABLO_EVAL_CALLS": str(log),
            "DIABLO_EVAL_SCREEN": screen,
            "PYTHONPATH": str(ROOT),
        })
        return {"mcpServers": {"diablo": {"type": "stdio", "command": sys.executable,
                                          "args": ["-m", "evals.voice.fake_tools"], "env": env}}}

    def decide(self, conv, say):
        return self.brains.pick_tier(conv, say, None, self.origin)

    def history(self, scenario):
        now = time.time()
        with self.db._lock:
            self.db._conn.execute("DELETE FROM messages")
            self.db._conn.commit()
        pair = 0
        for turn in scenario.get("history") or []:
            if turn["role"] == "user":
                pair += 1
            message_id = self.db.add_message("voice", turn["role"], turn["text"], {"client_id": f"eval-{pair}"})
            with self.db._lock:
                self.db._conn.execute("UPDATE messages SET ts = ? WHERE id = ?", (now - turn["hoursAgo"] * 3600, message_id))
                self.db._conn.commit()

    def prepare(self, scenario, conv):
        """The message the brain gets for this line, in brains._ask's order: the recap, the lock line,
        a handoff note. No guests are over and the temp database holds no facts, so the guest line
        and the remembered facts that _ask may add are empty here too."""
        say = scenario["say"]
        self.history(scenario)
        recap = self.context.recap(skip=say)
        screen = scenario.get("screen", "unlocked")
        guard = self.lockguard.for_turn(self.origin, look=lambda: screen)
        decision = self.decide(conv, say)
        if decision is None:
            raise RuntimeError("the router is off, so there is no spoken model to test")
        notes = [self.brains.handoff_note(decision.handoff)] if decision.handoff else []
        if guard.line:
            notes = [guard.line] + notes
        notes = ([recap] if recap else []) + notes
        self.lockguard.arm(conv, guard)
        folder = self.workdir / conv
        folder.mkdir(parents=True, exist_ok=True)
        fixture = folder / "fixture.json"
        fixture.write_text(json.dumps(scenario.get("fixture") or {}))
        self.servers[conv] = (fixture, folder / "calls.jsonl", screen)
        return self.brains.prefix(self.origin, notes) + "\n" + say, decision

    async def turn(self, conv, message, decision):
        brains = self.brains

        class Session(brains.ClaudeSession):
            extra_args = ISOLATION

        session = Session(conv)
        CURRENT.set(conv)
        try:
            turn = await brains.run_claude(conv, message, None, None, decision, session=session)
        finally:
            await session.close()
        return turn, self.calls.pop(conv, [])


def short_name(name):
    return name.split("__", 2)[2] if name.startswith("mcp__diablo__") else name


def dry(scenarios=SCENARIOS):
    """The checks a dry run makes: the scenario file, then the router's own direct paths (boot) for
    every line. Jev, which can also send a plain light change down the direct path, is a model call
    and stays off here, so the light scenarios score what the brain says when Jev hands a line over
    or the direct change fails."""
    problems = validate(scenarios)
    with tempfile.TemporaryDirectory(prefix="diablo-voice-eval-") as workdir:
        hub = Hub(workdir)
        try:
            routed = [(s, hub.decide(f"dry-{s['id']}", s["say"])) for s in scenarios]
        finally:
            hub.close()
        for scenario, decision in routed:
            if decision is None:
                problems.append(f"{scenario['id']}: the router is off")
            elif decision.direct:
                problems.append(f"{scenario['id']}: the router's tree answers this line without the brain "
                                f"({decision.direct.get('kind')}), so it tests nothing here")
    return problems


async def run(scenarios, repeat, jobs, label):
    workdir = tempfile.mkdtemp(prefix="diablo-voice-eval-")
    hub = Hub(workdir)
    try:
        return await scored(hub, scenarios, repeat, jobs, label)
    finally:
        hub.close()
        shutil.rmtree(workdir, ignore_errors=True)


async def scored(hub, scenarios, repeat, jobs, label):
    hub.brains.install_skills()
    gate = asyncio.Semaphore(jobs)
    runs = []
    for scenario in scenarios:
        for round_ in range(repeat):
            conv = f"eval-{scenario['id']}-{round_ + 1}"
            message, decision = hub.prepare(scenario, conv)
            runs.append((scenario, conv, message, decision))

    async def one(scenario, conv, message, decision):
        async with gate:
            started = time.time()
            try:
                turn, called = await hub.turn(conv, message, decision)
                error = turn.error
            except Exception as failure:
                turn, called, error = None, [], f"{type(failure).__name__}: {failure}"
            reply = check.spoken_text(turn.said, turn.text) if turn else ""
            sent = (turn.marks.get("sent") if turn else None) or started
            row = {
                "scenario": scenario["id"], "title": scenario["title"], "say": scenario["say"], "conv": conv,
                "model": decision.model, "effort": decision.effort, "tier": decision.tier,
                "reply": reply, "tools": called, "error": error,
                "first_said_s": round(turn.first_said_at - sent, 2) if turn and turn.first_said_at else None,
                "seconds": round(time.time() - started, 1), "cost_usd": round(turn.cost, 5) if turn else None,
                "checks": check.score(scenario, reply, called),
            }
            failed = [k for k, ok in row["checks"].items() if not ok]
            print(f"{scenario['id']:24} {check.words(reply):3}w {row['seconds']:5}s  "
                  f"{'FAIL ' + ','.join(failed) if failed else 'ok'}{'  ERROR ' + error if error else ''}", flush=True)
            return row

    rows = await asyncio.gather(*(one(*entry) for entry in runs))
    suite = check.suite_checks([row["reply"] for row in rows])
    passed = sum(1 for row in rows if all(row["checks"].values()) and not row["error"])
    checks_total = sum(len(row["checks"]) for row in rows)
    checks_passed = sum(sum(row["checks"].values()) for row in rows)
    models = sorted({f"{row['model']} {row['effort']}" for row in rows})
    summary = {
        "label": label, "at": datetime.datetime.now().isoformat(timespec="seconds"), "models": models,
        "scenarios_passed": passed, "scenarios": len(rows), "checks_passed": checks_passed, "checks": checks_total,
        "suite": suite, "sir_share": round(check.sir_share([row["reply"] for row in rows]), 2),
        "cost_usd": round(sum(row["cost_usd"] or 0 for row in rows), 4),
    }
    RUNS.mkdir(parents=True, exist_ok=True)
    report = RUNS / f"{label}.json"
    report.write_text(json.dumps({"summary": summary, "runs": rows}, indent=2, ensure_ascii=False))
    print(f"\n{passed}/{len(rows)} scenarios passed, {checks_passed}/{checks_total} checks, "
          f"sir in {summary['sir_share']:.0%} of replies ({'ok' if suite['sirSparingly'] else 'too often'}), "
          f"{', '.join(models)}. Report: {report}")
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m evals.voice", description="Score how his spoken replies sound.")
    parser.add_argument("--dry", action="store_true", help="check the scenarios, the checker and the router, no model calls")
    parser.add_argument("--only", help="comma separated scenario ids")
    parser.add_argument("--repeat", type=int, default=1, help="runs per scenario, 1 to 10")
    parser.add_argument("--jobs", type=int, default=3, help="sessions at once, 1 to 6")
    parser.add_argument("--label", default=datetime.datetime.now().strftime("%Y-%m-%d-%H%M"), help="name of the report file")
    parser.add_argument("--list", action="store_true", help="print the scenario ids")
    args = parser.parse_args(argv)
    chosen = SCENARIOS
    if args.only:
        wanted = [part.strip() for part in args.only.split(",") if part.strip()]
        unknown = [name for name in wanted if name not in {s["id"] for s in SCENARIOS}]
        if unknown:
            parser.error(f"no scenario named {', '.join(unknown)}")
        chosen = [s for s in SCENARIOS if s["id"] in wanted]
    if args.list:
        print("\n".join(f"{s['id']:24} {s['title']}" for s in chosen))
        return 0
    if args.dry:
        problems = dry(chosen)
        print("\n".join(problems) if problems else f"{len(chosen)} scenarios sound, none on the router's own direct path.")
        return 1 if problems else 0
    if not 1 <= args.repeat <= 10 or not 1 <= args.jobs <= 6:
        parser.error("--repeat is 1 to 10 and --jobs 1 to 6")
    problems = validate(chosen)
    if problems:
        print("\n".join(problems))
        return 1
    rows = asyncio.run(run(chosen, args.repeat, args.jobs, re.sub(r"[^\w.-]", "-", args.label)))
    return 1 if any(row["error"] for row in rows) else 0
