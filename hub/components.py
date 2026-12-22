"""The hub's parts as components: what each one needs, and whether it is on (docs/components.md).

Each one but the core is a folder in hub/parts that declares it (hub/part.py). A component brings its
own feature modules (panels and their tools), tools, packs, background loops and charter text. It is
on when it is enabled and everything it needs is there: an env key in local.env, a hub setting, a
program on this box, a machine with a role in DIABLO_FLEET, something his desktop can do, or another component. A hub with nothing set up has only the core: no tool reaches a machine it does not have.
A tool of a component that is on is off by itself when his desktop said it lacks what that tool needs (hub/deskcan.py).

Enabled is the setting `components.<id>`, on unless it says off; the older switches DIABLO_MAIL,
DIABLO_SELFTEST, DIABLO_SPENDWATCH and DIABLO_AUTOSHIP set to 0 still turn theirs off. Tools, panels,
packs, charter text and background loops (hub/loops.py) follow at once.

`python -m hub.components` prints the list, `GET /v1/components` serves it, and `diablo setup
components` shows it.
"""

import fnmatch
import os
import shutil
import threading
import time
from dataclasses import asdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import coretools, db, deskcan, fleet, localenv, parts, tools
from .part import Module, Pack, Part, check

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


CORE = Part("brain", "Brain and memory", (check("brain", _brain, "Claude Code logged in on this box, or brain.backend api with llm_api_key"),),
            modules=(Module("today", "...modules.today", order=0), Module("usage", "...modules.usage", order=190)), tools=coretools.TOOLS, core=True, doc="docs/setup.md")
COMPONENTS = (CORE, *parts.PARTS)
BY_ID = {c.id: c for c in COMPONENTS}

_lock = threading.Lock()
_cache = {"at": 0.0, "states": None}
# Called when a setting may have changed what is on.
changed = []
_desk = {"at": 0.0, "lacks": None}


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
    if kind == "desk":
        return need.name not in desk_lacks()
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
    if need.kind == "desk":
        return deskcan.says(need.name)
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
            "on": comp.core or (switched_on and configured), "needs": needs, "modules": list(comp.module_ids),
            "tools": [tool.name for tool in comp.tools], "lacks": {tool.name: lacked(tool) for tool in comp.tools if lacked(tool)}, "packs": list(comp.pack_names), "loops": [loop.name for loop in comp.loops], "doc": comp.doc}


def states(fresh=False):
    """Every component's state, read again at most every TTL_S seconds. While the settings cannot be read the last one
    known holds, also after forget(), and what was made of the failed read is not kept."""
    from . import settings

    now = time.monotonic()
    with _lock:
        if not fresh and _cache["states"] is not None and now - _cache["at"] < TTL_S:
            return _cache["states"]
    settings.unread.failed = False
    found = {comp.id: _state(comp) for comp in COMPONENTS}
    if settings.unread.failed:
        with _lock:
            return _cache["states"] or found
    with _lock:
        _cache.update(at=now, states=found)
    return found


def forget():
    with _lock:
        _cache["at"] = float("-inf")
        _desk.update(at=0.0, lacks=None)
    for tell in changed:
        tell()


def desk_lacks():
    """What his desktop said it cannot do, read again as seldom as the states are, and the last one known while the
    settings cannot be read."""
    now = time.monotonic()
    with _lock:
        if _desk["lacks"] is not None and now - _desk["at"] < TTL_S:
            return _desk["lacks"]
    try:
        found = deskcan.lacks()
    except Exception:
        with _lock:
            return _desk["lacks"] or frozenset()
    with _lock:
        _desk.update(at=now, lacks=found)
    return found


@dataclass(frozen=True)
class Seen:
    """What was on at one moment, and what his desktop lacked then, for what is built from both and kept."""

    active: frozenset
    lacks: frozenset

    def __call__(self, cid):
        return cid in self.active


def lacked(tool, is_on=None):
    """What a tool needs of his desktop that it has not got, in words."""
    lacks = is_on.lacks if isinstance(is_on, Seen) else desk_lacks() if tool.desk else ()
    return [deskcan.says(name) for name in tool.desk if name in lacks]


def on(cid):
    found = states().get(cid)
    return bool(found and found["on"])


def running(cid):
    """Whether a part does its share of a turn: while it is on. A standby stands in for a hub that may have what this box
    lacks, so there it does unless he switched it off."""
    from . import duty

    return on(cid) or cid in BY_ID and duty.is_standby() and wanted(BY_ID[cid])


def wanted(comp):
    """Whether he has switched off neither the part nor one it cannot do without."""
    return enabled(comp) and all(wanted(BY_ID[need.name]) for need in comp.needs if need.kind == "component" and need.name in BY_ID)


parts.running = lambda cid: running(cid)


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
    from . import duty

    return not duty.is_standby()


def showing():
    """The ids with a place in the app. The main hub keeps the list in its database, and a standby
    answers from the copy it mirrors, since a box without himalaya still holds his mail."""
    from . import settings, duty

    kept = str(_settings_get(SHOWN_KEY) or "")
    if duty.is_standby():
        if kept:
            return kept.split(",")
        return [comp.id for comp in COMPONENTS if shown(comp.id)]
    found = [comp.id for comp in COMPONENTS if shown(comp.id)]
    if ",".join(found) != kept:
        settings.set_setting(SHOWN_KEY, ",".join(found))
    return found


def screens(ids):
    """The pages the parts in ids add to the app's menu, in its order, with those another part is set up on."""
    found = [screen for comp in COMPONENTS for screen in comp.screens if comp.id in ids or screen.setup and settable(comp, ids)]
    return [{name: value for name, value in asdict(screen).items() if name != "setup"} for screen in sorted(found, key=lambda screen: screen.place)]


def settable(comp, ids):
    """Whether a part only waits for him to set it up: he left it on, and the parts it needs are in ids."""
    return enabled(comp) and all(need.name in ids for need in comp.needs if need.kind == "component")


def room_shown(section, ids):
    """A room shows while one of the components behind it is in ids. One with none behind it always shows."""
    owners = {comp.id for panel in section.get("panels") or () for comp in _owners("module_ids", panel)}
    owners.update(comp.id for comp in _owners("room_ids", section["id"]))
    return not owners or any(cid in ids for cid in owners)


def active():
    return [cid for cid, found in states().items() if found["on"]]


@lru_cache(maxsize=1024)
def _owners(kind, name):
    return tuple(comp for comp in COMPONENTS if any(fnmatch.fnmatch(name, pattern) for pattern in getattr(comp, kind)))


def tool_on(name, is_on=None):
    """False only for a tool that belongs to a component that is off, or needs what his desktop has not got."""
    owner = tools.part_of(name)
    return not owner or (is_on or on)(owner) and not lacked(tools.get(name), is_on)


def module_on(module_id, is_on=None):
    owners = _owners("module_ids", module_id)
    return not owners or any((is_on or on)(comp.id) for comp in owners)


@lru_cache(maxsize=256)
def _pack_tools(name):
    """The hub's own tools a pack names."""
    patterns = [pattern for comp in COMPONENTS for pack in comp.packs if isinstance(pack, Pack) and pack.name == name for pattern in pack.tools]
    return tuple(tool for tool in tools.LISTED if any(fnmatch.fnmatch(tool.name, pattern) for pattern in patterns))


def pack_on(name, is_on=None):
    """A pack is off with its components, and when his desktop can run none of the tools it is about."""
    owners, named = _owners("pack_names", name), _pack_tools(name)
    return (not owners or any((is_on or on)(comp.id) for comp in owners)) and (not named or not all(lacked(tool, is_on) for tool in named))


def why_off(tool):
    """One line for a tool that is off: which component, and what it lacks."""
    short, owner = tools.short(tool), tools.part_of(tool)
    if owner and on(owner) and lacked(tools.get(tool)):
        return f"{short} is off: {BY_ID[owner].title} is set up, but this needs {'; '.join(lacked(tools.get(tool)))}, which it has not got."
    if not owner or on(owner):
        return ""
    return f"{short} is off: {off_reason(owner)}"


def off_reason(cid):
    """Why a component is off: he switched it off, or what it lacks."""
    found = states()[cid]
    if not found["enabled"]:
        return f"{found['title']} is switched off on this hub (setting components.{found['id']})."
    missing = "; ".join(need["needs"] for need in found["needs"] if not need["met"])
    return f"{found['title']} is not set up on this hub. It needs {missing}."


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
        if row["on"]:
            lines += [f"    {tool} needs {'; '.join(lacks)}" for tool, lacks in row["lacks"].items()]
    return "\n".join(lines)


if __name__ == "__main__":
    from . import db

    localenv.load()
    db_path = os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))
    if os.path.exists(db_path):
        db.init(db_path)
    print(report())
