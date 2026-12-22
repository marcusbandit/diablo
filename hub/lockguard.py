"""Locked mode: while the desktop's screen is locked, turns from it may only do harmless things.

Nobody is verified at the keyboard while the screen is locked, and the room microphone turns noise
and other voices into commands. So a turn spoken at his desk, or sent from the desktop app on
the desktop box, runs with a short allowlist of tools while the lock is up. Phone and Telegram are
separate trusted channels and never restricted here. The desktop box is the lock.host setting, else
the desktop in DIABLO_FLEET (hub/fleet.py); a hub with neither has no desk to lock.

The lock state comes from the desktop box itself over ssh, two signals in one call:

    hyprctl -i 0 locked     the compositor's own answer, true while a session lock surface is up
    loginctl LockedHint     set by banditshell's lock screen once the lock is secure

Either one saying locked counts as locked. hyprctl saying false counts as unlocked. Anything else
(ssh down, Hyprland gone) is unknown, which counts as locked for spoken turns.

The hub arms a small state file per conversation at the start of every turn. Three places read it
and refuse what is not allowed: the diablo MCP server, the api agent's tool loop, and a Claude
PreToolUse hook (`python -m hub.lockguard hook <conv>`) that sees every tool, Bash included.
On the opencode backend a restricted turn runs on the api brain instead, since opencode's own
tools and its remote t3 servers pass none of these.
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

STATE = Path(os.environ.get("DIABLO_LOCK_STATE") or Path.home() / ".local" / "state" / "diablo")
LOG = STATE / "locked.log"
MARK = "--lockguard-hints--"
PROBE = (
    "hyprctl -i 0 locked 2>&1; echo " + MARK + "; "
    "loginctl show-session $(loginctl list-sessions --no-legend | awk -v u=\"$(id -un)\" '$3==u{print $1}') "
    "-p Active -p LockedHint 2>&1"
)
PROBE_SECONDS = 4
CACHE_SECONDS = 3

SAFE_BUILTINS = {"WebSearch", "WebFetch", "ToolSearch", "TodoWrite", "Skill"}
SAFE_HOUSE = {
    "hue_light", "phone_status", "fleet_where", "emit_object", "recall_facts",
    "t3_where", "list_devices", "watch_t3_thread", "workout_stats", "workout_exercises",
    "list_reminders", "add_reminder", "now", "update_task", "ask_user", "cancel_question",
    "show_on_screen", "open_settings", "keep_sound_up", "guests", "streamer_mode", "choose_voice", "japanese_level", "japanese_coach", "grocery_add", "grocery_list",
    "meal_log", "meal_status", "meal_kind", "food_delivery_options", "pizza_size", "taste_add", "taste_list", "purchase_search", "purchase_status", "health_status", "health_query", "on_screen", "phone_trip", "phone_hooks",
    "talk_to_milim", "talk_to_diablo", "load_pack",
}
LATER_TURNS = {"add_reminder"}
SAFE_T3 = {
    "t3_thread_list", "t3_thread_read", "t3_thread_search", "t3_project_list", "t3_project_read",
    "t3_worktree_list", "t3_worktree_status", "t3_environment_read", "t3_environment_links",
    "task_status", "list_scheduled_tasks", "orchestrator_capabilities",
}

_cache = {"at": 0.0, "screen": ""}
_elsewhere = {}
_cache_lock = threading.Lock()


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
    from . import fleet

    try:
        from . import settings

        chosen = str(settings.get("lock.host") or "").strip()
    except Exception:
        chosen = ""
    return chosen or fleet.by_role("desktop")


def probe(run=subprocess.run, target=None):
    """Ask the box now, the lock host unless another is named. Never raises; a failure is unknown."""
    import socket

    target = target or host()
    if not target:
        return "unknown"
    if socket.gethostname() == target:
        argv = ["bash", "-c", PROBE]
    else:
        argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=2", target, PROBE]
    try:
        done = run(argv, capture_output=True, text=True, timeout=PROBE_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if getattr(done, "returncode", 1) == 255:
        return "unknown"
    return parse(done.stdout)


def screen(now=None, run=subprocess.run, target=None):
    now = time.monotonic() if now is None else now
    target = str(target or "").strip().lower().split(".")[0]
    with _cache_lock:
        if target and target != host() and target not in _elsewhere and len(_elsewhere) >= 16:
            _elsewhere.clear()
        cache = _cache if not target or target == host() else _elsewhere.setdefault(target, {"at": 0.0, "screen": ""})
        if cache["screen"] and now - cache["at"] <= CACHE_SECONDS:
            return cache["screen"]
    found = probe(run, target or None)
    with _cache_lock:
        cache.update(at=now, screen=found)
    return found


@lru_cache(maxsize=1)
def spoken_on():
    """What a spoken origin looks like. Read when first asked: hub.devices brings the database with it, which
    the hooks, run anew for every tool call, do not need."""
    from .devices import SPOKEN_ON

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
    from .devices import KINDS

    text = " ".join(str(origin or "").split())
    if text.startswith(KINDS["voice"].split(",")[0]) or spoken_on().match(text):
        return "voice"
    for desktop in (KINDS["desktop"], KINDS["launcher"]):
        if text.startswith(desktop):
            named = text.startswith(desktop + " on ")
            return "desktop" if not named or (host() and host().lower() in text.lower()) else ""
    return ""


def last_seen(origin, since):
    """The lock state the guard read for this origin's box at or after `since` (monotonic), without
    asking the box again; empty for an origin the guard does not cover or when nothing was read."""
    try:
        kind = kind_of(origin)
    except Exception:
        return ""
    if not kind or not enabled():
        return ""
    where = host_of(origin) if kind == "voice" else host()
    where = str(where or "").strip().lower().split(".")[0]
    with _cache_lock:
        cache = _cache if not where or where == host() else _elsewhere.get(where) or {}
        found, at = str(cache.get("screen") or ""), float(cache.get("at") or 0.0)
    return found if found and at >= since else ""


def decide(kind, found):
    return bool(kind) and (found == "locked" or (found == "unknown" and kind == "voice"))


def for_turn(origin, look=None):
    """The guard for one turn. Never raises: a failure counts as unknown."""
    try:
        if not enabled():
            return Guard(origin=origin)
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
        return Guard(kind=kind, screen="unknown", restricted=kind == "voice", origin=origin)


def state_path(conv):
    conv = str(conv or "main")
    safe = re.sub(r"[^\w.-]", "_", conv)[:60]
    return STATE / f"locked-{safe}-{hashlib.sha1(conv.encode()).hexdigest()[:10]}.json"


def arm(conv, guard):
    """Leave this turn's guard where the tool layers can read it. A restricted turn that cannot be armed fails."""
    path = state_path(conv)
    from . import character

    body = json.dumps({"restricted": guard.restricted, "screen": guard.screen, "kind": guard.kind,
                       "origin": guard.origin[:160], "host": guard.host, "spoken": character.spoken(guard.origin),
                       "ts": time.time()})
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(body)
        tmp.replace(path)
    except OSError:
        if guard.restricted:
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


def note_turn(path, origin, message=None):
    """Write the origin of the turn a session is about to run, and the message it answers, where its
    MCP server reads them."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"origin": str(origin or "")[:160], "message": message, "ts": time.time()}))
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

    A reminder may be set, but not one that runs as a task: that turn would start later with no lock on it.
    Nor may a command with an Execute button go up, to wait there for his click once he is back.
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
    if short not in SAFE_HOUSE:
        return False
    if short in LATER_TURNS and isinstance(arguments, dict) and arguments.get("task"):
        return False
    if short == "choose_voice" and isinstance(arguments, dict) and arguments.get("keep"):
        return False
    if short == "show_on_screen" and isinstance(arguments, dict):
        blocks = arguments.get("code")
        return not any(isinstance(block, dict) and block.get("run") for block in blocks) if isinstance(blocks, list) else not blocks
    return True


def reason(name, screen="locked", where=""):
    from . import owner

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
    state = armed(conv)
    if not state.get("restricted") or allowed(name, arguments):
        return None
    log(name, state, where)
    return reason(name, state.get("screen") or "locked", state.get("host") or "")


def hook_command(conv, root=None, python=None):
    """The hook's shell line. An unrestricted turn only costs a grep; anything else asks Python."""
    root = root or str(Path(__file__).resolve().parent.parent)
    python = python or sys.executable
    path = shlex.quote(str(state_path(conv)))
    full = f"env PYTHONPATH={shlex.quote(root)} {shlex.quote(python)} -S -m hub.lockguard hook {shlex.quote(str(conv))}"
    free = f"grep -qs '\"restricted\": false' {path}" if is_side(conv) else f"[ ! -e {path} ] || grep -q '\"restricted\": false' {path}"
    return (f"if {free}; then cat >/dev/null; exit 0; fi; {full} || exit 2")


def hook_settings(conv):
    """The --settings json that puts the PreToolUse guard in front of every tool in a claude session, with
    the hub's other hooks behind it: guests, the Gmail connector, which is refused whatever the screen says
    (hub/mailtools.py), and the rules of hub/rules.py. This list is the one place a further hook is added."""
    from . import character, fullsend, mailtools, rules, streamer

    return json.dumps({"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": hook_command(conv)}]},
                                                character.hook_entry(conv), streamer.hook_entry(conv), mailtools.hook_entry(),
                                                *rules.entries(conv), fullsend.hook_entry()]}})


def hook(conv, stdin=sys.stdin, stderr=sys.stderr):
    """PreToolUse: exit 2 blocks the tool and shows stderr to the model. Any failure blocks a restricted turn."""
    try:
        raw = stdin.read()
        state = armed(conv)
        if not state.get("restricted"):
            return 0
        try:
            event = json.loads(raw or "{}")
        except ValueError:
            event = {}
        name = str(event.get("tool_name") or "")
        arguments = event.get("tool_input")
        if name and allowed(name, arguments):
            return 0
        text = refusal(name or "this tool", conv, "claude hook", arguments) or reason(name or "this tool")
    except Exception as error:
        text = f"refused: the lock guard failed ({error}), so nothing runs from a possibly locked desktop"
    print(text, file=stderr, flush=True)
    return 2


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "hook":
        sys.exit(hook(sys.argv[2] if len(sys.argv) > 2 else "main"))
    print(screen())
