import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import services
from . import steps
from .context import Context, Paths
from .state import DONE, ELSEWHERE, FAILED, OPEN, PARTIAL, SKIPPED
from .strings import t
from .system import ROOT, DryRun, System
from .ui import Console


@dataclass
class Step:
    name: str
    run: object
    roles: tuple = ()
    core: bool = False


STEPS = [
    Step("welcome", steps.welcome, (), True),
    Step("network", steps.network, (), True),
    Step("hub", steps.hub, ("hub", "standby"), True),
    Step("brain", steps.brain, (), True),
    Step("talk", steps.talk, (), True),
    Step("voice", steps.voice, ("desktop",), True),
    Step("phone", steps.phone),
    Step("orb", steps.orb, ("desktop",)),
    Step("hue", steps.hue),
    Step("mail", steps.mail, ("hub",)),
    Step("reminders", steps.reminders),
    Step("camera", steps.camera),
    Step("t3", steps.t3),
    Step("standby", steps.standby),
    Step("values", steps.values),
]
BY_NAME = {step.name: step for step in STEPS}
COMMANDS = ("status", "steps", "components")


def parser():
    made = argparse.ArgumentParser(prog="diablo setup", description=t("cli.description"))
    made.add_argument("steps", nargs="*", metavar="step", help=t("cli.steps"))
    made.add_argument("--answers", metavar="FILE", help=t("cli.answers"))
    made.add_argument("--yes", action="store_true", help=t("cli.yes"))
    made.add_argument("--dry-run", action="store_true", help=t("cli.dry_run"))
    made.add_argument("--home", metavar="DIR", help=t("cli.home"))
    return made


def applies(ctx, step):
    return not step.roles or ctx.plays(*step.roles)


def run_step(ctx, step, number, total, forced):
    ui, state = ctx.ui, ctx.state
    title = t(f"{step.name}.title")
    if not applies(ctx, step):
        if forced:
            ui.warn(t("step.elsewhere", title=title, roles=" or ".join(step.roles)))
        if state.status(step.name) is None:
            state.mark(step.name, ELSEWHERE)
        return
    ui.title(t("step.title", number=number, total=total, title=title))
    ui.para(t(f"{step.name}.payoff"))
    status = state.status(step.name)
    if status == DONE:
        go = ui.confirm(f"{step.name}.go", t("step.again"), forced)
    else:
        go = ui.confirm(f"{step.name}.go", t("step.go"), step.core or forced)
    if not go:
        if status != DONE:
            state.mark(step.name, SKIPPED)
            ui.note(t("step.later", name=step.name))
        return
    outcome = step.run(ctx)
    ctx.save_env()
    state.mark(step.name, outcome.status, outcome.note)
    if outcome.status == DONE:
        ui.ok(t("step.done", title=title))
    elif outcome.status == PARTIAL:
        ui.warn(t("step.partial", title=title, note=outcome.note, name=step.name))
    else:
        ui.fail(t("step.failed", title=title, note=outcome.note, name=step.name))


def summary(ctx):
    ui, state = ctx.ui, ctx.state
    ui.title(t("summary.title"))
    later = []
    for step in STEPS:
        status = state.status(step.name)
        if not applies(ctx, step):
            continue
        title = t(f"{step.name}.title")
        note = state.note(step.name)
        if status == DONE:
            ui.ok(title + (f": {note}" if note else ""))
        elif status == PARTIAL:
            ui.warn(f"{title}: {note}" if note else title)
            later.append(step.name)
        elif status == FAILED:
            ui.fail(f"{title}: {note}" if note else title)
            later.append(step.name)
        else:
            later.append(step.name)
    if later:
        ui.note(t("summary.later", names=", ".join(later), first=later[0]))
    else:
        ui.ok(t("summary.all_done"))
    return later


def components(ctx):
    """What the hub runs, and what this desk does: each part on, switched off, or what it still needs."""
    if not ctx.plays("desktop"):
        return hub_components(ctx)
    found = hub_components(ctx)
    ctx.ui.title(t("components.desk_title"))
    from voice import modules
    from voice.config import DEFAULTS

    for row in modules.states({**DEFAULTS, **ctx.voice_settings()}).values():
        component_line(ctx.ui, row)
        for unit in () if row["enabled"] else running(ctx, modules.units(row["id"])):
            ctx.ui.warn(t("components.still_runs", unit=unit))
    return found


def running(ctx, names):
    """Those services, or their timers, that this box still runs."""
    keeper = services.manager()
    return [unit for name in names for unit in (name, f"{name}.timer") if keeper.active(ctx.sys.run, unit)]


def component_line(ui, row):
    needs = "; ".join(need["needs"] for need in row.get("needs") or [] if not need.get("met"))
    if row.get("on"):
        ui.ok(t("components.on", title=row["title"]))
    elif not row.get("enabled"):
        ui.note(t("components.off", title=row["title"]))
    else:
        ui.warn(t("components.needs", title=row["title"], needs=needs))


def hub_components(ctx):
    """GET /v1/components."""
    ui = ctx.ui
    ui.title(t("components.title"))
    reply = ctx.api("GET", "/v1/components")
    if not reply or not reply.ok:
        ui.warn(t("components.unreachable"))
        return 1
    data = reply.data if isinstance(reply.data, dict) else {}
    for row in data.get("components") or []:
        component_line(ui, row)
    return 0


def load_answers(path):
    text = Path(path).read_text()
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("the answers file must be a JSON object of question id to answer")
    return data


def main(argv=None, system=None, console=None, paths=None):
    args = parser().parse_args(argv)
    names = [name for name in args.steps if name not in COMMANDS]
    commands = [name for name in args.steps if name in COMMANDS]
    unknown = [name for name in names if name not in BY_NAME]
    if unknown or len(commands) > 1 or (commands and names):
        print(t("cli.unknown", names=" ".join(unknown or args.steps), steps=" ".join(BY_NAME)), file=sys.stderr)
        return 2
    if commands == ["steps"]:
        for step in STEPS:
            print(f"{step.name:<10} {t(step.name + '.title')}")
        return 0
    answers = load_answers(args.answers) if args.answers else {}
    ui = console or Console(answers=answers, assume_yes=args.yes)
    if paths is None:
        if args.dry_run:
            home = Path(args.home or tempfile.mkdtemp(prefix="diablo-setup-"))
        else:
            home = Path(args.home) if args.home else Path.home()
        local_env = os.environ.get("DIABLO_LOCAL_ENV") if not (args.dry_run or args.home) else None
        paths = Paths(home, ROOT, local_env=local_env)
    if system is None:
        system = DryRun(say=ui.note) if args.dry_run else System(say=ui.note)
    if args.dry_run:
        ui.note(t("dry.home", path=paths.home))
    ctx = Context(ui, system, paths)
    if commands == ["status"]:
        summary(ctx)
        return 0
    if commands == ["components"]:
        return components(ctx)
    if not ctx.sections:
        ui.warn(t("example.missing", path=paths.example))
    if ctx.state.first_run and not names:
        ui.title(t("intro.title"))
        ui.para(t("intro.body"))
    chosen = [BY_NAME[name] for name in names] if names else STEPS
    if not ctx.roles:
        steps.ask_roles(ctx)
    try:
        number = 0
        for step in chosen:
            total = sum(1 for item in chosen if applies(ctx, item))
            if applies(ctx, step):
                number += 1
            run_step(ctx, step, number, total, forced=bool(names))
    except KeyboardInterrupt:
        ui.line()
        ui.warn(t("stopped"))
        ctx.save_env()
        summary(ctx)
        return 130
    if not names:
        ctx.state.finish()
    later = summary(ctx)
    failed = [name for name in later if ctx.state.status(name) == FAILED and BY_NAME[name] in chosen]
    return 1 if failed else 0


__all__ = ["STEPS", "BY_NAME", "main", "summary", "OPEN", "SKIPPED"]
