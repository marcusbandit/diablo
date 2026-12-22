"""The hub's parts as components: what each one needs, and whether it is on (docs/components.md).

Each one but the core is a folder in hub/parts that declares it (hub/part.py). A component brings its
own feature modules (panels and their tools), tools, packs, background loops and charter text. It is
on when it is enabled and everything it needs is there: an env key in local.env, a hub setting, a
program on this box, a machine with a role in DIABLO_FLEET, or another component. A hub with nothing set up has only the core: no tool reaches a machine it does not have.

Enabled is the setting `components.<id>`, on unless it says off; the older switches DIABLO_MAIL,
DIABLO_SELFTEST, DIABLO_SPENDWATCH and DIABLO_AUTOSHIP set to 0 still turn theirs off. Tools, panels
and packs follow at once; charter text and background loops follow on the next start.

`python -m hub.components` prints the list, `GET /v1/components` serves it, and `diablo setup
components` shows it.
"""

import fnmatch
import os
import shutil
import threading
import time
from functools import lru_cache
from pathlib import Path

from . import db, fleet, localenv, parts
from .part import Part, check

OFF = ("0", "off", "false", "no")
ON = ("1", "on", "true", "yes")
SHOWN_KEY = "rooms.shown"
TTL_S = 30.0


def _settings_get(key):
    from . import settings

    return settings.peek(key)


def _brain():
    from . import settings

    try:
        backend = settings.brain_backend()
    except Exception:
        backend = "claude"
    if backend == "api":
        from . import llm

        try:
            base, key, _ = llm.chosen()
        except llm.LLMError:
            return False
        return bool(str(key).strip()) or llm.provider() != llm.DEFAULT_PROVIDER
    return bool(shutil.which(backend) or shutil.which(backend, path=str(Path.home() / ".local" / "bin")))


CORE_TOOLS = (
    "save_fact", "recall_facts", "forget_fact", "confirm_fact", "ask_user", "cancel_question", "update_task", "list_tasks",
    "now", "notify", "emit_object", "workspace_todo", "thread_history", "restart_self", "pair_device", "list_devices",
    "revoke_device", "guests", "streamer_mode", "load_pack", "talk_to_milim", "talk_to_diablo", "save_skill",
    "forget_skill", "list_skills", "run_shell", "frontend_read", "frontend_edit", "set_speech_rate", "set_voice",
)
CORE = Part("brain", "Brain and memory", (check("brain", _brain, "Claude Code logged in on this box, or brain.backend api with llm_api_key"),),
            modules=("today", "usage"), tools=CORE_TOOLS, core=True, doc="docs/setup.md")
COMPONENTS = (CORE, *parts.PARTS)
BY_ID = {c.id: c for c in COMPONENTS}

_lock = threading.Lock()
_cache = {"at": 0.0, "states": None}


def _path(raw):
    return Path(os.path.expanduser(str(raw or ""))) if raw else None


def _met(need, seen):
    kind = need.kind
    if kind == "env":
        return bool(localenv.get(need.name).strip())
    if kind == "setting":
        return bool(str(_settings_get(need.name) or "").strip())
    if kind == "program":
        path_env, default = need.options or ("", "")
        chosen = _path(localenv.get(path_env) if path_env else "")
        if chosen:
            return chosen.is_file() and os.access(chosen, os.X_OK)
        found = shutil.which(need.name) or shutil.which(need.name, path=str(Path.home() / ".local" / "bin"))
        if found:
            return True
        fallback = _path(default)
        return bool(fallback and fallback.is_file() and os.access(fallback, os.X_OK))
    if kind == "role":
        return bool(fleet.by_role(need.name))
    if kind == "t3":
        return bool(fleet.t3_hosts())
    if kind == "folder":
        chosen = _path(localenv.get(need.name) or need.options[0])
        return bool(chosen and chosen.is_dir())
    if kind == "config":
        from .config import get_config

        return bool(str(get_config().get(need.name) or "").strip())
    if kind == "component":
        return need.name not in seen and need.name in BY_ID and _state(BY_ID[need.name], seen)["on"]
    if kind == "any":
        return any(_met(option, seen) for option in need.options)
    if kind == "check":
        try:
            return bool(need.options[0]())
        except Exception:
            return False
    return False


def says(need):
    if need.label:
        return need.label
    if need.kind == "env":
        return f"{need.name} in local.env"
    if need.kind == "setting":
        return f"the {need.name} setting"
    if need.kind == "program":
        return f"{need.name} on this box"
    if need.kind == "role":
        return f"a {need.name} in DIABLO_FLEET"
    if need.kind == "t3":
        return "a machine with t3 in DIABLO_FLEET"
    if need.kind == "folder":
        return f"the folder {need.options[0]} ({need.name})"
    if need.kind == "config":
        return f"{need.name} in config.toml"
    if need.kind == "component":
        return f"{BY_ID[need.name].title if need.name in BY_ID else need.name} on"
    if need.kind == "any":
        return " or ".join(says(option) for option in need.options)
    return need.name


def enabled(comp):
    if comp.core:
        return True
    if comp.switch and os.environ.get(comp.switch, "1").strip().lower() in OFF:
        return False
    return str(_settings_get(f"components.{comp.id}") or "on").strip().lower() not in OFF


def _state(comp, seen=()):
    seen = (*seen, comp.id)
    needs = [{"needs": says(need), "kind": need.kind, "met": _met(need, seen)} for need in comp.needs]
    configured = all(need["met"] for need in needs)
    switched_on = enabled(comp)
    return {"id": comp.id, "title": comp.title, "core": comp.core, "enabled": switched_on, "configured": configured,
            "on": comp.core or (switched_on and configured), "needs": needs, "modules": list(comp.modules),
            "tools": list(comp.tools), "packs": list(comp.packs), "loops": [loop.name for loop in comp.loops], "doc": comp.doc}


def states(fresh=False):
    """Every component's state, read again at most every TTL_S seconds."""
    now = time.monotonic()
    with _lock:
        if not fresh and _cache["states"] is not None and now - _cache["at"] < TTL_S:
            return _cache["states"]
    found = {comp.id: _state(comp) for comp in COMPONENTS}
    with _lock:
        _cache.update(at=now, states=found)
    return found


def forget():
    with _lock:
        _cache.update(at=0.0, states=None)


def on(cid):
    found = states().get(cid)
    return bool(found and found["on"])


def shown(cid):
    """Whether the app has a place for it: on, and for one that needs no setup also used once, or
    switched on by hand."""
    comp = BY_ID.get(cid)
    if comp is None or not on(cid):
        return False
    if comp.used is None or str(_settings_get(f"components.{cid}") or "").strip().lower() in ON:
        return True
    try:
        return comp.used() if callable(comp.used) else any(db.has_rows(table) for table in comp.used)
    except Exception:
        return True


def main_hub():
    """Whether this is the main hub, for a part that has nothing else to do with the standby."""
    from . import standby

    return not standby.is_standby()


def showing():
    """The ids with a place in the app. The main hub keeps the list in its database, and a standby
    answers from the copy it mirrors, since a box without himalaya still holds his mail."""
    from . import settings, standby

    kept = str(_settings_get(SHOWN_KEY) or "")
    if standby.is_standby():
        if kept:
            return kept.split(",")
        return [comp.id for comp in COMPONENTS if shown(comp.id)]
    found = [comp.id for comp in COMPONENTS if shown(comp.id)]
    if ",".join(found) != kept:
        settings.set_setting(SHOWN_KEY, ",".join(found))
    return found


def room_shown(section, ids):
    """A room shows while one of the components behind it is in ids. One with none behind it always shows."""
    owners = {comp.id for panel in section.get("panels") or () for comp in _owners("modules", panel)}
    owners.update(comp.id for comp in _owners("rooms", section["id"]))
    return not owners or any(cid in ids for cid in owners)


def active():
    return [cid for cid, found in states().items() if found["on"]]


@lru_cache(maxsize=1024)
def _owners(kind, name):
    return tuple(comp for comp in COMPONENTS if any(fnmatch.fnmatch(name, pattern) for pattern in getattr(comp, kind)))


def tool_on(name, is_on=None):
    """False only for a tool that belongs to components that are all off, itself or through its module."""
    short = str(name or "").rsplit("__", 1)[-1]
    owners = _owners("tools", short) or _owners("modules", _module_of(short))
    return not owners or any((is_on or on)(comp.id) for comp in owners)


def module_on(module_id, is_on=None):
    owners = _owners("modules", module_id)
    return not owners or any((is_on or on)(comp.id) for comp in owners)


def pack_on(name, is_on=None):
    owners = _owners("packs", name)
    return not owners or any((is_on or on)(comp.id) for comp in owners)


def why_off(tool):
    """One line for a tool that is off: which component, and what it lacks."""
    short = str(tool or "").rsplit("__", 1)[-1]
    owners = _owners("tools", short) or _owners("modules", _module_of(short))
    if not owners or any(on(comp.id) for comp in owners):
        return ""
    found = states()[owners[0].id]
    if not found["enabled"]:
        return f"{short} is off: {found['title']} is switched off on this hub (setting components.{found['id']})."
    missing = "; ".join(need["needs"] for need in found["needs"] if not need["met"])
    return f"{short} is off: {found['title']} is not set up on this hub. It needs {missing}."


@lru_cache(maxsize=1024)
def _module_of(tool):
    from . import modules

    module = modules.owner(tool)
    return module.ID if module is not None else ""


def listing(fresh=True):
    found = states(fresh)
    return [found[comp.id] for comp in COMPONENTS]


def report(rows=None):
    lines = []
    for row in rows or listing():
        mark = "on " if row["on"] else ("off" if not row["enabled"] else "-- ")
        missing = [need["needs"] for need in row["needs"] if not need["met"]]
        tail = f"  needs {'; '.join(missing)}" if missing and (row["enabled"] or row["core"]) else ""
        lines.append(f"{mark} {row['id']:<11} {row['title']}{tail}")
    return "\n".join(lines)


if __name__ == "__main__":
    from . import db

    localenv.load()
    db_path = os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))
    if os.path.exists(db_path):
        db.init(db_path)
    print(report())
