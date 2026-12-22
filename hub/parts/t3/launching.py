"""A T3 thread another part starts on its own, watched from its first turn."""

from ... import tasks
from . import newthread, t3link
from . import store


def start(project, title, message, model, envs=(), key="", kind="self_improvement"):
    """Starts a thread in the project of that name, on the first of envs that has it, or on any box: {"thread",
    "env"}, or None when no box with the project is up. key keeps a call made twice from starting two. kind
    is what its card is filed under: what he asked for is partner."""
    rows = [r for r in newthread.projects() if newthread.norm(r["title"]) == project]
    found = next((r for env in envs or [r["env"] for r in rows] for r in rows if r["env"] == env), None)
    if found is None:
        return None
    data = t3link.call_tool(found["env"], "t3_thread_launch", {
        "projectId": found["id"], "title": title, "message": message, "runtimeMode": "full-access",
        "modelSelection": model,
        "workspaceStrategy": {"type": "worktree", "baseRef": "origin/main", "startFromOrigin": True},
        "clientRequestId": key,
    }, 60)
    data = data if isinstance(data, dict) else {}
    thread = str(data.get("threadId") or (data.get("thread") or {}).get("id") or "")
    if not thread:
        raise RuntimeError(f"T3 gave no thread back: {str(data)[:160]}")
    store.add_watch(thread, found["env"], title, "main")
    tasks.save(thread, {"kind": kind, "kind_source": "arg", "machine": found["env"], "state": "working",
                        "step": "Starting", "source": f"t3:{thread}", "title": title})
    return {"thread": thread, "env": found["env"]}
