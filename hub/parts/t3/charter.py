"""What the charter says while this part is on, by its place in hub/charter.py, and its pack.
Both name the machines T3 runs on, from what DIABLO_FLEET says each one is."""

from ...part import Passage
from .packs import ALWAYS

ROLE_LINES = {
    "desktop": "his desktop and his main setup, where almost all his projects live. Only up while he uses it",
    "hub": "the hub's box, for small things that belong next to you",
    "standby": "an always-on server",
    "build": "a build server",
    "laptop": "his laptop, often offline",
    "other": "another of his machines",
}
WORK = 'New projects, "No project" work, small changes and app updates run here'


def t3_boxes():
    from ... import fleet, settings

    try:
        raw = str(settings.get("t3.environments") or "")
    except Exception:
        raw = ""
    return [name.strip() for name in raw.split(",") if name.strip()] or fleet.t3_hosts()


def work_host():
    from ... import fleet

    boxes = t3_boxes()
    found = fleet.work_host()
    return found if found in boxes else next((box for box in boxes if not {"desktop", "laptop"} & set(fleet.roles(box))), "")


def machine_lines(on):
    """One line per T3 machine, from what its roles in DIABLO_FLEET say it is."""
    from ... import fleet

    work, lines = work_host(), []
    for host in t3_boxes():
        roles = fleet.roles(host) or ("other",)
        text = next((ROLE_LINES[role] for role in roles if role in ROLE_LINES), ROLE_LINES["other"])
        if "desktop" in roles and on("wake"):
            text += "; wake_desktop wakes it"
        if host == work and "desktop" not in roles:
            text += ". " + WORK
        lines.append(f"- t3-{host}: {text}.")
    return "\n".join(lines)


def where_rule(on):
    from ... import fleet

    desktop = fleet.by_role("desktop")
    if not desktop or desktop not in t3_boxes():
        return ""
    wake = f" If {desktop} is down, call wake_desktop with the whole order and end your turn; you get a turn back when it is up." if on("wake") else ""
    return f"- A project that only exists on {desktop}: run it there.{wake}"


def where_work_runs(on=None):
    """Where T3 work goes, in one sentence, for the router's note on a turn that hands work over."""
    from ... import components, fleet

    on = on or components.on
    desktop, work = fleet.by_role("desktop"), work_host() or "the always-on server"
    first = ""
    if desktop and desktop in t3_boxes():
        wake = f" (if {desktop} is down, call wake_desktop with the whole order and end your turn)" if on("wake") else ""
        first = f"a project that only exists on {desktop} runs there{wake}; "
    return (f"{first}a new project, a no-project task, a small change or an app update runs on {work}, cloning the "
            "project there with t3_project_clone if it is missing.")


WORK_WORDS = {
    "small_change": "a small change to an existing project", "app_update": "an app update",
    "big_work": "bigger work in an existing project", "new_project": "a new project",
    "no_project": "a task with no project",
}


def handoff_note(handoff):
    """Tell claude to orchestrate: brief a T3 thread instead of doing the work."""
    return (
        f"(Orchestrate this, do not do the work yourself. The router reads it as {WORK_WORDS.get(handoff['work'], 'project work')}. "
        f"Call t3_where, then decide where it runs: {where_work_runs()} "
        f"Launch with modelSelection {{instanceId: claudeAgent, model: {handoff['model']}, options: [{{id: effort, value: {handoff['effort']}}}]}} "
        "unless he named a model, then call watch_t3_thread and reply in a line.)"
    )


def fill(text, on):
    lines = []
    for line in text.split("\n"):
        if line == "@t3machines":
            line = machine_lines(on)
        elif line == "@where":
            line = where_rule(on)
            if not line:
                continue
        lines.append(line)
    return "\n".join(lines).replace("@work", work_host() or "the always-on server").replace("@always", ", ".join(ALWAYS))


def kinds(on):
    return fill(KINDS, on)


def pack(on):
    return fill(PACK, on)


KINDS = """# Three kinds of request

1. Quick questions and small errands: answer directly. Search or fetch the web when the facts could be stale. Use your own tools for the house and the fleet.
2. Anything about code or a project, meaning building, fixing, reviewing, a new app, digging through a repo: you do not write that code yourself. You hand it to T3 Code, his coding environment, and you orchestrate it there. Code smarter than him handling code is the point of you.
3. Questions about work in T3, like what is running, what finished, what waits on him: read T3 and answer from what it says now, never from memory.

# T3 Code

You orchestrate, you do not code. Each T3 Code environment is an MCP server named t3-<machine>:
@t3machines
Their tools are deferred. These are always there on every one of them, loaded in one tool search by exact name, mcp__t3-<machine>__<tool>: @always. You are an outside client, so pass projectId explicitly. Before you launch, steer or answer for a thread, have the t3 pack. Leave a thread's pull request to the thread to merge, and never tell a thread he approved something he did not."""
PACK = """Where work runs, decided by you each time, never by habit: call t3_where first, it lists which machines are up and every project on each.
@where
- A new project: create it with t3_project_create under ~/Projects/<name> on @work (written out as the absolute path), then launch into it.
- "No project" work (a one-off script, an experiment, research): launch on @work with scratch:true, which lands in its No project.
- A small change or an app update: run on the always-on server. If the project is not there yet, clone it from GitHub with t3_project_clone into ~/Projects/<name> (the absolute path), register it with t3_project_create, then launch into it. If it has no GitHub remote, it stays on his desktop.
- A note at the top of a turn starting "(Orchestrate this" is the router's read of the work and the model to give the thread. Follow it unless he named a model or the facts from t3_where say otherwise. Without one, real work goes to Opus at effort high, never low or max, and never to Sonnet.
When you launch, give the thread a clear title and a complete, self-contained brief in message: the goal, the constraints, what done looks like, and start it with "Full send." so the thread uses the full-send skill: it works on a branch, opens a pull request, reviews it and merges it itself once its checks pass, then says so at the end. The hub puts "Full send." in front of any brief without it. Every brief that may open a pull request says the thread owns it until it is merged: it waits for checks with gh in a background command, not only with T3's watch; a red check means read the log, fix the cause, push and wait again; a conflict means update from main and resolve; it never ends on CI failed or waiting for CI, never weakens or skips a test, and stops only for a decision that is truly his. Pass modelSelection with instanceId claudeAgent for Claude models, and runtimeMode full-access.
The hub watches every thread you launch or message. Call watch_t3_thread only to give its card another title, or kind self_improvement when the work is on yourself. Reply in one short line, like "On it", with the machine it runs on. Never sit waiting on a thread inside your own turn.
You own a thread you launched until its pull request is merged and the thread is settled. The hub carries a watched thread to that end: it messages a thread that stopped, or sits waiting, while its pull request has failed checks, conflicts or is green and unmerged, settles it when the work is done, and when only he can decide, its card asks him one question, and a tap there reaches the thread. When he answers you instead, in words, pass his answer on with t3_thread_send, or settle it with t3_thread_organize when he lets it go.
A turn that starts with [t3 event] means a watched thread needs you: it waits on him, it failed, or partner work finished. Follow the event's instruction and answer in one short line. If it waits on an approval or a question, say what it asks and wait for his answer before you respond to it with t3_pending_request, action respond; the hub may already have answered it from his spoken pick, so check it is still pending first.
To steer, t3_thread_send adds a message to an existing thread and t3_thread_interrupt stops one. To pair a device with T3, load the skill t3-pairing."""
CHARTER = (Passage("kinds-of-work", kinds),)
