"""Locked mode: while the desktop's screen is locked, turns from it may only do harmless things.

Nobody is verified at the keyboard while the screen is locked, and the room microphone turns noise
and other voices into commands. So a turn spoken at his desk, or sent from the desktop app on
the desktop box, runs with a short allowlist of tools while the lock is up. A line said to a locked
phone or watch runs with the same one: the phone says so with the line (docs/api.md, "Where a line came
from"), and its origin carries it. Anything else from the phone, and Telegram, is never restricted here.
The desktop box is the lock.host setting, else the desktop in DIABLO_FLEET (hub/fleet.py); a hub with
neither has no desk to lock.

The lock state comes from the desktop box itself, two signals in one call:

    hyprctl -i 0 locked     the compositor's own answer, true while a session lock surface is up
    loginctl LockedHint     set by banditshell's lock screen once the lock is secure

Either one saying locked counts as locked. hyprctl saying false counts as unlocked. Anything else
(ssh down, Hyprland gone) is unknown, which counts as locked for spoken turns.

The box's ears make that call and send the answer with their reports (hear()); the hub asks over ssh
only when it has none it may trust. "unlocked" counts for CACHE_SECONDS, as an answer over ssh does,
and "locked" for LOCKED_SECONDS. A report may be long on its way, and the clocks of two boxes differ,
so the hub hands out a stamp with every answer to a report and the ears send back the one they had
before they looked: "unlocked" is as old as its stamp. What was said last stands in a small file per
box, where any process of the hub reads it.

The hub arms a small state file per conversation at the start of every turn. Three places read it
and refuse what is not allowed: the diablo MCP server, the api agent's tool loop, and a Claude
PreToolUse hook (`python -m hub.lockguard hook <conv>`) that sees every tool, Bash included.
"""

import hashlib
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import tools
from .doors import CARRIED, KINDS, PHONE, SPOKEN_ON, clean_host, locked_phone, spoken
from .part import READ

STATE = Path(os.environ.get("DIABLO_LOCK_STATE") or Path.home() / ".local" / "state" / "diablo")
LOG = STATE / "locked.log"
GUARD = "guard"
MARK = "--lockguard-hints--"
PROBE = (
    "hyprctl -i 0 locked 2>&1; echo " + MARK + "; "
    "loginctl show-session $(loginctl list-sessions --no-legend | awk -v u=\"$(id -un)\" '$3==u{print $1}') "
    "-p Active -p LockedHint 2>&1"
)
PROBE_SECONDS = 4
CACHE_SECONDS = 3
LOCKED_SECONDS = 20
RUN = os.urandom(8).hex()
RELAYED = "relayed"
"""The kind of a turn another assistant set off and not he: it may look things up, and changes nothing."""
RELAYED_REASON = ("refused: another assistant asked for this and not {called}, so {name} may not run on this turn. "
                  "Answer with what you know, or say what you would do so that he can ask you himself.")

ASKING = {"ask_user", "cancel_question"}
SAFE_BUILTINS = {"WebSearch", "WebFetch", "ToolSearch", "TodoWrite", "Skill"}
SAFE_T3 = {
    "t3_thread_list", "t3_thread_read", "t3_thread_search", "t3_project_list", "t3_project_read",
    "t3_worktree_list", "t3_worktree_status", "t3_environment_read", "t3_environment_links",
    "task_status", "list_scheduled_tasks", "orchestrator_capabilities",
}

_cache = {"at": 0.0, "screen": ""}
_elsewhere = {}
_cache_lock = threading.Lock()
_looks = {}
AHEAD_AFTER_S = 1.0
HELD_S = 22
DROPPED = "dropped"
HELD_POLL_S = 0.03
LOOKING_BUILTINS = {"Read", "Glob", "Grep", "WebSearch", "ToolSearch"}


@dataclass
class Guard:
    kind: str = ""
    screen: str = ""
    restricted: bool = False
    origin: str = ""
    host: str = ""

    @property
    def line(self):
        if not self.kind:
            return ""
        where = self.host or host() or "the desktop"
        if self.screen == "unknown" and self.restricted:
            return f"[{where} screen: unknown, treated as locked]"
        return f"[{where} screen: {self.screen}]"


def parse(output):
    """locked, unlocked or unknown from the probe's output."""
    text = str(output or "")
    hypr, _, hints = text.partition(MARK)
    lines = [line.strip().lower() for line in hypr.strip().splitlines() if line.strip()]
    word = lines[-1] if lines else ""
    hinted = any(
        "Active=yes" in block and "LockedHint=yes" in block
        for block in re.split(r"\n\s*\n", hints)
    )
    if word == "true" or hinted:
        return "locked"
    if word == "false" and MARK in text:
        return "unlocked"
    return "unknown"


def enabled():
    from . import settings

    return str(settings.get("lock.enabled") or "on").strip().lower() not in ("0", "off", "false", "no")


def host():
    """The box whose lock is read: the lock.host setting, else the desktop in DIABLO_FLEET, else none."""
    try:
        from . import settings

        return settings.lock_host()
    except Exception:
        from . import fleet

        return fleet.by_role("desktop")


def probe(run=subprocess.run, target=None):
    """Ask the box now, the lock host unless another is named. Never raises; a failure is unknown."""
    from . import deskshell

    target = target or host()
    if not target:
        return "unknown"
    try:
        done = deskshell.shell(PROBE, PROBE_SECONDS, target, connect=2, run=run)
    except deskshell.Unreachable:
        return "unknown"
    if getattr(done, "returncode", 1) == 255:
        return "unknown"
    return parse(done.stdout)


def stamp():
    """A mark of this moment, for the ears to send back with the next lock state they read."""
    return f"{RUN}:{time.monotonic():.3f}"


def stamped(value):
    """When this process handed out a stamp, or None for one it did not."""
    run, _, at = str(value or "").partition(":")
    try:
        return float(at) if run == RUN else None
    except ValueError:
        return None


@lru_cache(maxsize=1)
def boot():
    """Which start of this machine it is, since the monotonic clock begins anew with each; empty when unknown."""
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def report_path(where):
    return STATE / GUARD / f"screen-{clean_host(where)}.json"


def hear(where, said, stamp=None):
    """Keeps what a box's ears said of its screen. Anything but "locked", or an "unlocked" with a fresh
    stamp, takes away what was kept, so the box is asked again."""
    if not clean_host(where):
        return
    now = time.monotonic()
    at = now if said == "locked" else stamped(stamp) if said == "unlocked" else None
    path = report_path(where)
    try:
        if at is None or not 0 <= now - at <= CACHE_SECONDS:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"screen": said, "at": at, "boot": boot()}))
        tmp.replace(path)
    except OSError as error:
        print(f"diablo.lockguard could not keep the lock state of {where}: {error}", file=sys.stderr, flush=True)


def reported(where, now=None):
    """(screen, when) from the box's own ears while it may be trusted, else None. This machine is never
    taken at its report: asking it needs no ssh."""
    now = time.monotonic() if now is None else now
    if not clean_host(where) or clean_host(where) == clean_host(socket.gethostname()):
        return None
    try:
        kept = json.loads(report_path(where).read_text())
        found, at = kept["screen"], float(kept["at"])
        fresh = 0 <= now - at <= {"locked": LOCKED_SECONDS, "unlocked": CACHE_SECONDS}[found]
        return (found, at) if fresh and boot() and kept["boot"] == boot() else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def screen(now=None, run=subprocess.run, target=None):
    now = time.monotonic() if now is None else now
    target = str(target or "").strip().lower().split(".")[0]
    told = reported(target or host(), now)
    with _cache_lock:
        if target and target != host() and target not in _elsewhere and len(_elsewhere) >= 16:
            _elsewhere.clear()
        cache = _cache if not target or target == host() else _elsewhere.setdefault(target, {"at": 0.0, "screen": ""})
        if cache["screen"] and now - cache["at"] <= CACHE_SECONDS and not (told and told[1] > cache["at"]):
            return cache["screen"]
    if told:
        return told[0]
    return _look(target or host(), cache, now, run)


def _look(target, cache, now, run=subprocess.run):
    """Asks the box now, or waits for a look at it that began a moment ago. An answer is as old as its look's start."""
    with _cache_lock:
        going = _looks.get(target)
        mine = going is None or now - going["at"] > CACHE_SECONDS
        if mine:
            going = _looks[target] = {"at": now, "over": threading.Event(), "screen": ""}
    if not mine:
        going["over"].wait(2 * PROBE_SECONDS)
        return going["screen"] or "unknown"
    try:
        going["screen"] = probe(run, target)
    finally:
        with _cache_lock:
            if going["screen"] and now >= cache["at"]:
                cache.update(at=now, screen=going["screen"])
            if _looks.get(target) is going:
                _looks.pop(target)
        going["over"].set()
    return going["screen"]


def ahead(target=None):
    """He is talking at the box, so its lock is asked in a moment: a look goes out now, unless one is on its way or
    the last is hardly older than it. The turn's own look then finds the answer or waits for this one, and counts it only
    while it is as fresh as any other. True when a look went out."""
    where = str(target or "").strip().lower().split(".")[0] or host()
    if not enabled() or not where:
        return False
    now = time.monotonic()
    told = reported(where, now)
    with _cache_lock:
        cache = _cache if where == host() else _elsewhere.get(where) or {}
        newest = max(float(cache.get("at") or 0) if cache.get("screen") else 0.0, told[1] if told else 0.0)
        going = _looks.get(where)
        if going is not None and now - going["at"] <= CACHE_SECONDS or newest and now - newest < AHEAD_AFTER_S:
            return False
    threading.Thread(target=_ahead, args=(where,), daemon=True, name="lock-ahead").start()
    return True


def _ahead(target):
    try:
        with _cache_lock:
            cache = _cache if target == host() else _elsewhere.setdefault(target, {"at": 0.0, "screen": ""})
        _look(target, cache, time.monotonic())
    except Exception as error:
        print(f"diablo.lockguard could not look ahead at {target}: {type(error).__name__}", file=sys.stderr, flush=True)


@lru_cache(maxsize=1)
def spoken_on():
    """What a spoken origin looks like."""
    head, _, tail = SPOKEN_ON.partition("{host}")
    return re.compile(re.escape(head) + r"([\w-]+)" + re.escape(tail))


def host_of(origin):
    """The box a spoken turn came from, read off its origin; the lock host when it names none."""
    found = spoken_on().match(" ".join(str(origin or "").split()))
    return found.group(1) if found else host()


def kind_of(origin):
    """voice or desktop when the turn came from the locked box, else empty.

    The desktop app and the launcher are doors on the lock host, so an unnamed one counts; a named
    one counts when its device name carries the host's name, as "<host> desktop" does.
    """
    text = " ".join(str(origin or "").split())
    if text.startswith(KINDS["voice"].split(",")[0]) or spoken_on().match(text):
        return "voice"
    for desktop in (KINDS["desktop"], KINDS["launcher"]):
        if text.startswith(desktop):
            named = text.startswith(desktop + " on ")
            return "desktop" if not named or (host() and host().lower() in text.lower()) else ""
    return ""


def last_seen(origin, since):
    """The lock state the guard read for this origin's box at or after `since` (monotonic), or what the box
    reported itself, without asking it again; empty for an origin the guard does not cover or when nothing was
    read."""
    try:
        kind = kind_of(origin)
    except Exception:
        return ""
    if not kind or not enabled():
        return ""
    where = host_of(origin) if kind == "voice" else host()
    where = str(where or "").strip().lower().split(".")[0]
    told = reported(where or host())
    with _cache_lock:
        cache = _cache if not where or where == host() else _elsewhere.get(where) or {}
        found, at = str(cache.get("screen") or ""), float(cache.get("at") or 0.0)
    if told and told[1] > at:
        return told[0]
    return found if found and at >= since else ""


def decide(kind, found):
    return bool(kind) and (found == "locked" or (found == "unknown" and kind == "voice"))


def for_turn(origin, look=None):
    """The guard for one turn. Never raises: a failure counts as unknown."""
    try:
        if not enabled():
            return Guard(origin=origin)
        carried = locked_phone(origin)
        if carried:
            return Guard(kind=PHONE, screen="locked", restricted=True, origin=origin, host=carried)
        kind = kind_of(origin)
        if not kind:
            return Guard(origin=origin)
        where = host_of(origin) if kind == "voice" else host()
        if not where:
            return Guard(kind=kind, screen="unknown", restricted=True, origin=origin) if kind == "voice" else Guard(origin=origin)
        try:
            found = look() if look else screen(target=where)
        except Exception:
            found = "unknown"
        return Guard(kind=kind, screen=found, restricted=decide(kind, found), origin=origin, host=where)
    except Exception:
        kind = ""
        try:
            kind = kind_of(origin)
        except Exception:
            pass
        carried = locked_phone(origin)
        return Guard(kind=PHONE if carried else kind, screen="unknown", restricted=bool(carried) or kind == "voice", origin=origin, host=carried)


def settle():
    """Brings what the hub kept beside this folder before it had one into it, so a mode he set outlasts the update."""
    for name in ("guests.json", "streamer.json"):
        old, new = STATE / name, STATE / GUARD / name
        if old.exists() and not new.exists():
            new.parent.mkdir(parents=True, exist_ok=True)
            old.replace(new)


def state_path(conv):
    """In the one folder of the hub's state that a session shut in can read (hub/sandbox.py), since its hooks go by it."""
    conv = str(conv or "main")
    safe = re.sub(r"[^\w.-]", "_", conv)[:60]
    return STATE / GUARD / f"locked-{safe}-{hashlib.sha1(conv.encode()).hexdigest()[:10]}.json"


def arm(conv, guard, start=""):
    """Leave this turn's guard where the tool layers can read it. A restricted turn that cannot be armed fails. start: the
    head start this turn goes on with, so its tools that waited run now (hold)."""
    _write(state_path(conv), guard, {"restricted": guard.restricted, **({"start": start} if start else {})})


def hold(conv, guard, start):
    """The turn runs before he is known to be done (hub/headstart.py): a tool that only looks something up runs under the
    guard's own limits, any other waits until arm() names this start. Whoever does not know of the wait reads a restricted turn.
    What stood there before, for put_back()."""
    path = state_path(conv)
    try:
        before = path.read_text()
    except OSError:
        before = None
    _write(path, guard, {"restricted": True, "limited": guard.restricted, "held": start}, needed=True)
    return before


def put_back(conv, before, start):
    """That start came to nothing: the state of the turn before it stands again, and no tool of the start runs. False when
    another turn has armed its own since."""
    path = state_path(conv)
    if armed(conv).get("held") != start:
        return False
    if before is None:
        path.unlink(missing_ok=True)
        return True
    tmp = path.with_suffix(".tmp")
    tmp.write_text(before)
    tmp.replace(path)
    return True


def waited(conv, name, arguments=None):
    """The limits this call runs under. In a head start it waits here until his line is settled, unless it only looks
    something up. When the start was dropped, or nobody settled it, nothing may run any more."""
    state = armed(conv)
    start = state.get("held")
    if not start:
        return state
    if looks(name):
        return {**state, "restricted": bool(state.get("limited", True))}
    until = time.monotonic() + HELD_S
    while state.get("held") == start and time.monotonic() < until:
        time.sleep(HELD_POLL_S)
        state = armed(conv)
    return state if state.get("start") == start else {"restricted": True, "screen": DROPPED}


def dropped(conv, name, arguments=None):
    """For the checks beside this one, which may ask him something: waits like waited(), and says why when the start came
    to nothing."""
    state = waited(conv, name, arguments)
    return reason(name, DROPPED) if state.get("screen") == DROPPED else ""


def looks(name):
    """Whether a tool only looks something up: it changes, shows and tells nobody anything (hub/part.py Tool.looks)."""
    name = str(name or "")
    if name.startswith("mcp__") and name.split("__")[1] != "diablo":
        return False
    tool = tools.BY_NAME.get(tools.plain(name))
    return tool.looks if tool is not None else name in LOOKING_BUILTINS


def _write(path, guard, limits, needed=False):
    body = json.dumps({**limits, "screen": guard.screen, "kind": guard.kind,
                       "origin": guard.origin[:160], "host": guard.host, "spoken": spoken(guard.origin),
                       "ts": time.time()})
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(body)
        tmp.replace(path)
    except OSError:
        if guard.restricted or needed:
            raise
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def guard_key(conv, key="main"):
    """Whose armed state a claude session reads: the conversation's own, or that of one turn beside it, so a
    turn from an unlocked place never frees the tools of a locked one it runs beside."""
    conv = str(conv or "main")
    return conv if key == "main" else f"{conv}|{key}"


def is_side(key):
    return "|" in str(key or "")


def arm_like(conv, other):
    """Gives a turn started from inside another one the same limits as that one."""
    state = armed(other)
    arm(conv, Guard(kind=str(state.get("kind") or ""), screen=str(state.get("screen") or ""), restricted=bool(state.get("restricted")),
                    origin=str(state.get("origin") or ""), host=str(state.get("host") or "")))


def turn_path(conv, key="main"):
    """Where one claude session's current turn is described for its own MCP server. The main session
    of a conversation has key main; a side session running beside it has a key of its own, so a turn
    beside never rewrites the origin of the turn it runs beside."""
    conv = str(conv or "main")
    safe = re.sub(r"[^\w.-]", "_", f"{conv}-{key}")[:80]
    return STATE / "turns" / f"{safe}-{hashlib.sha1(f'{conv}|{key}'.encode()).hexdigest()[:10]}.json"


def note_turn(path, origin, message=None, order="", turn="", persona=""):
    """Write the origin of the turn a session is about to run, and the message it answers, where its
    MCP server reads them. order is what the turn is asked to do when that is his word (hub/outside.py), turn the one
    whose reply carries its questions, for a turn beside another, and persona who runs it."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"origin": str(origin or "")[:160], "message": message, "order": str(order or "")[:2000], "turn": turn, "persona": persona,
                                   "ts": time.time()}))
        tmp.replace(path)
    except OSError:
        pass


def turn_origin(path):
    """The origin a session's MCP server reads for its current turn, empty when unknown."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError, TypeError):
        return ""
    return str(data.get("origin") or "") if isinstance(data, dict) else ""


def turn_message(path):
    """The id of the message a session's current turn answers, or None."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError, TypeError):
        return None
    message = data.get("message") if isinstance(data, dict) else None
    return message if isinstance(message, int) and not isinstance(message, bool) else None


def armed(conv):
    """The armed state for a conversation or a turn beside it. A missing file is unrestricted for a
    conversation and restricted for a turn beside one, whose file lives exactly as long as it runs; a
    broken file is restricted."""
    path = state_path(conv)
    try:
        text = path.read_text()
    except FileNotFoundError:
        return {"restricted": True, "screen": "unknown"} if is_side(conv) else {"restricted": False}
    except OSError:
        return {"restricted": True, "screen": "unknown"}
    try:
        data = json.loads(text)
    except ValueError:
        return {"restricted": True, "screen": "unknown"}
    if not isinstance(data, dict):
        return {"restricted": True, "screen": "unknown"}
    return data


def allowed(name, arguments=None):
    """Whether a tool may run while locked. Takes bare house names and Claude's mcp__server__tool names.

    One of the hub's own says so itself (hub/tools.py); one nobody declared never runs.
    """
    name = str(name or "")
    short = name
    if name.startswith("mcp__"):
        parts = name.split("__")
        server = parts[1] if len(parts) >= 3 else ""
        short = parts[-1]
        if server.startswith("t3-"):
            return short in SAFE_T3
        if server != "diablo":
            return False
    elif name in SAFE_BUILTINS:
        return True
    return tools.marked("locked", short, arguments)


def may(state, name, arguments=None):
    """Whether a turn under these limits may run the tool. One that another assistant set off puts nothing in front of him and takes nothing away."""
    if state.get("screen") == DROPPED:
        return False
    if not allowed(name, arguments) or state.get("kind") == RELAYED and tools.plain(name) in ASKING:
        return False
    tool = tools.BY_NAME.get(tools.plain(name)) if state.get("kind") == RELAYED else None
    return tool is None or not tool.asks and (tool.does(arguments or {}) if callable(tool.does) else tool.does) == READ


def reason(name, screen="locked", where="", kind=""):
    from . import owner

    if screen == DROPPED:
        return "refused: he had not finished his line, so nothing is done for it."
    if kind == RELAYED:
        return RELAYED_REASON.format(called=owner.called(), name=name)
    if kind == PHONE:
        carried = where if where in CARRIED.values() else PHONE
        return (f"refused: his {carried} is locked, and a line said to it may not use {name} until {owner.called()} unlocks it. "
                f"Tell him in a line that he needs to unlock his {carried} first and ask again, or to ask from Telegram.")
    shown = "locked" if screen != "unknown" else "of unknown state, so it counts as locked"
    return (f"refused: {where or host() or 'the desktop'}'s screen is {shown}, and turns from it may not use {name} until {owner.called()} unlocks it. "
            "Tell him in a line that he needs to unlock first, or to ask from his phone or Telegram.")


def log(name, state, where):
    line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')} refused {name} via {where}, screen {state.get('screen') or 'locked'}, "
            f"from {str(state.get('origin') or '?')[:60]}\n")
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as handle:
            handle.write(line)
    except OSError:
        pass
    print("diablo.lockguard " + line.strip(), file=sys.stderr, flush=True)


def refusal(name, conv, where="hub", arguments=None):
    """The refusal text when this conversation's turn is locked and the tool is not allowed, else None."""
    return refused(waited(conv, name, arguments), name, where, arguments)


def refused(state, name, where="hub", arguments=None):
    if not state.get("restricted") or may(state, name, arguments):
        return None
    log(name, state, where)
    return reason(name, state.get("screen") or "locked", state.get("host") or "", state.get("kind") or "")


def hook_command(conv, root=None, python=None):
    """The hook's shell line. An unrestricted turn only costs a grep; anything else asks Python."""
    root = root or str(Path(__file__).resolve().parent.parent)
    python = python or sys.executable
    path = shlex.quote(str(state_path(conv)))
    full = f"env PYTHONPATH={shlex.quote(root)} {shlex.quote(python)} -S -m hub.lockguard hook {shlex.quote(str(conv))}"
    free = f"grep -qs '\"restricted\": false' {path}" if is_side(conv) else f"[ ! -e {path} ] || grep -q '\"restricted\": false' {path}"
    return (f"if {free}; then cat >/dev/null; exit 0; fi; {full} || exit 2")


def hook(conv, stdin=sys.stdin, stderr=sys.stderr):
    """PreToolUse: exit 2 blocks the tool and shows stderr to the model. Any failure blocks a restricted turn."""
    try:
        raw = stdin.read()
        try:
            event = json.loads(raw or "{}")
        except ValueError:
            event = {}
        name = str(event.get("tool_name") or "")
        arguments = event.get("tool_input")
        state = waited(conv, name, arguments)
        if not state.get("restricted"):
            return 0
        if name and may(state, name, arguments):
            return 0
        text = refused(state, name or "this tool", "claude hook", arguments) or reason(name or "this tool", kind=state.get("kind") or "")
    except Exception as error:
        text = f"refused: the lock guard failed ({error}), so nothing runs from a possibly locked desktop"
    print(text, file=stderr, flush=True)
    return 2


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "hook":
        sys.exit(hook(sys.argv[2] if len(sys.argv) > 2 else "main"))
    print(screen())
