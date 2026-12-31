import asyncio
import logging

from . import tools

logger = logging.getLogger(__name__)

subscribers: set = set()
# The event streams that also want every reply word by word (hub/liveturns.py), each one in subscribers too.
readers: set = set()
# The boxes whose orb reads the stream now, a name for each open one (presence/busy.py names itself).
orbs: list = []
_loop = None


def bind(loop):
    global _loop
    _loop = loop


def orb_on(host):
    """Whether the orb on that box is connected to this hub."""
    return bool(host) and host in orbs


def on_loop(work):
    """Starts a coroutine function on the hub's loop, from any thread and without waiting. False when there is none."""
    if _loop is None or _loop.is_closed():
        return False
    asyncio.run_coroutine_threadsafe(work(), _loop)
    return True


def _deliver(event):
    for queue in list(subscribers):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass


def publish_text(event):
    """Words of a reply as they are written, only for the streams that asked. Call it on the loop."""
    for queue in list(readers):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass


def publish(event):
    if isinstance(event, dict) and event.get("kind") == "screen":
        from . import parts

        for observe in parts.hooks("screen event"):
            event = observe(event)
    try:
        asyncio.get_running_loop()
        on_loop = True
    except RuntimeError:
        on_loop = False
    if on_loop or _loop is None:
        _deliver(event)
    else:
        _loop.call_soon_threadsafe(_deliver, event)


def message_added(message_id, source, meta, main_sources):
    section = (meta or {}).get("section") if isinstance(meta, dict) else None
    if section is None and source in main_sources:
        section = "diablo"
    if section:
        publish({"kind": "message", "section": section, "id": message_id})


PLAIN = {
    "WebSearch": "the web", "WebFetch": "the web", "Read": "files", "Write": "files", "Edit": "files",
    "Glob": "files", "Grep": "files", "Task": "a helper", "Agent": "a helper", "ToolSearch": "his tools", "Bash": "the shell",
}


SSH_ARGS = {"-o", "-i", "-p", "-l", "-F", "-J", "-L", "-R", "-D", "-E", "-b", "-c", "-m", "-S", "-W", "-w"}


def plain_step(label):
    """A tool step's label in a word or two the owner would use: lights, mail, T3, ssh deskbox."""
    name, _, detail = str(label or "").partition(": ")
    name, _, host = name.partition(" on ")
    name = name.strip()
    if name.startswith("t3_"):
        return f"T3 on {host}" if host else "T3"
    step = tools.step(name)
    if step:
        return step.label
    if name in ("Bash", "run_shell"):
        words = detail.split()
        if words and words[0] == "ssh":
            target, skip = "", False
            for word in words[1:]:
                if skip:
                    skip = False
                elif word.startswith("-"):
                    skip = word in SSH_ARGS
                else:
                    target = word
                    break
            return f"ssh {target.split('@')[-1]}".strip()
    tool = tools.BY_NAME.get(name)
    return (tool.label if tool else PLAIN.get(name)) or name.replace("_", " ") or "a tool"
