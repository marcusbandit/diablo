"""Work handed to Raphael, who runs worker agents on the desktop."""

import subprocess
import time

from ... import deskbox, fleet, owner

DESKTOP = fleet.by_role("desktop")

TOOLS = owner.fill_all([
    {
        "name": "start_task",
        "description": f"Hand real work to Raphael on {DESKTOP or 'the desktop'}: he coordinates worker agents with tools in the "
        "background and the report reaches this chat when it finishes. Use for programming, "
        "research and anything multi-step. Returns immediately.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short name in a few words."},
                "prompt": {"type": "string", "description": "Full instructions, file paths and context included."},
            },
            "required": ["name", "prompt"],
        },
    },
])


def start_task(arguments):
    name = str(arguments.get("name", "")).strip() or "task"
    prompt = str(arguments.get("prompt", "")).strip()
    if not prompt:
        return "no prompt given"
    name = " ".join(name.replace("|", " ").split())[:80]
    prompt = " ".join(prompt.replace("|", " ").split())
    task_id = f"task-{int(time.time())}"
    desktop = fleet.by_role("desktop")
    if not desktop:
        return "no desktop in DIABLO_FLEET for Raphael"
    try:
        setup = deskbox.shell(
            f"mkdir -p ~/.local/state/diablo/tasks && printf task > ~/.local/state/diablo/tasks/{task_id}.kind",
            timeout=15, host=desktop,
        )
        if setup.returncode != 0:
            return f"Raphael is not listening, {desktop} refused the setup"
        dispatch = deskbox.shell("timeout 5 cat > $HOME/.local/state/diablo/raphael.in", timeout=20, host=desktop,
                                 input=f"{task_id}|{name}|{prompt}\n")
    except deskbox.Unreachable as error:
        if isinstance(error.__cause__, subprocess.TimeoutExpired):
            return "Raphael is not listening, the dispatch timed out"
        return f"Raphael is not listening: {error.__cause__}"
    if dispatch.returncode != 0:
        return "Raphael is not listening, nothing was dispatched"
    return (f"Raphael has the task as {task_id}, it reports to this chat when finished")
