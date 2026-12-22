"""The hub's optional parts as components: what each one needs, and whether it is on (docs/components.md).

A component brings its own feature modules (panels and their tools), tools, packs, background loops
and charter text. It is on when it is enabled and everything it needs is there: an env key in
local.env, a hub setting, a program on this box, a machine with a role in DIABLO_FLEET, or another
component. A hub with nothing set up has only the core: no tool reaches a machine it does not have.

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
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import fleet, localenv

OFF = ("0", "off", "false", "no")
ON = ("1", "on", "true", "yes")
SHOWN_KEY = "rooms.shown"
TTL_S = 30.0


@dataclass(frozen=True)
class Need:
    kind: str
    name: str = ""
    label: str = ""
    options: tuple = ()

    def met(self, seen=()):
        return _met(self, seen)

    def says(self):
        return self.label or _says(self)


def env(key, label=""):
    return Need("env", key, label)


def setting(key, label=""):
    return Need("setting", key, label)


def program(name, path_env="", default="", label=""):
    return Need("program", name, label, (path_env, default))


def role(name, label=""):
    return Need("role", name, label)


def t3(label=""):
    return Need("t3", "", label)


def folder(path_env, default, label=""):
    return Need("folder", path_env, label, (default,))


def config(key, label=""):
    return Need("config", key, label)


def component(cid, label=""):
    return Need("component", cid, label)


def any_of(*needs, label=""):
    return Need("any", "", label, tuple(needs))


def check(name, fn, label):
    return Need("check", name, label, (fn,))


@dataclass(frozen=True)
class Component:
    id: str
    title: str
    needs: tuple = ()
    modules: tuple = ()
    tools: tuple = ()
    packs: tuple = ()
    loops: tuple = ()
    doc: str = ""
    switch: str = ""
    core: bool = False
    rooms: tuple = ()
    used: object = None
    extra: dict = field(default_factory=dict)


def _settings_get(key):
    from . import settings

    try:
        return settings.get(key)
    except Exception:
        return ""


def _fish_key():
    from . import fishaudio

    try:
        return bool(fishaudio.key(_settings_get))
    except Exception:
        return False


def _under_systemd():
    return bool(os.environ.get("INVOCATION_ID"))


def _desktop_wakes():
    host = fleet.by_role("desktop")
    box = fleet.find(host) if host else None
    return bool(box and box.mac and box.t3)


def _remote_box():
    return bool(fleet.others())


def _telegram_token():
    from .config import get_config

    token = str(_settings_get("telegram_bot_token") or get_config().get("telegram_bot_token") or "").strip()
    return token not in ("", "CHANGE_ME", "...")


def _brain():
    from . import settings

    try:
        backend = settings.brain_backend()
    except Exception:
        backend = "claude"
    if backend == "api":
        return bool(str(_settings_get("llm_api_key") or "").strip())
    return bool(shutil.which(backend) or shutil.which(backend, path=str(Path.home() / ".local" / "bin")))


def _mail_accounts():
    from . import mailbox

    return bool(mailbox.accounts())


def _peer_address():
    from . import mailbox

    return bool(mailbox.addresses("mail.autoreply"))


def _peer_name():
    from . import localenv, settings

    return bool(localenv.get("DIABLO_PEER_NAME").strip() or settings.get("mail.names"))


def _standby_table():
    from . import standby

    try:
        return standby.is_standby()
    except Exception:
        return False


def _rows(*tables):
    def used():
        from . import db

        return any(db.has_rows(table) for table in tables)

    return used


def _trained():
    from .modules import workout

    return workout.used()


CORE_TOOLS = (
    "save_fact", "recall_facts", "forget_fact", "confirm_fact", "ask_user", "cancel_question", "update_task", "list_tasks",
    "now", "notify", "emit_object", "workspace_todo", "thread_history", "restart_self", "pair_device", "list_devices",
    "revoke_device", "guests", "streamer_mode", "load_pack", "talk_to_milim", "talk_to_diablo", "save_skill",
    "forget_skill", "list_skills", "run_shell", "frontend_read", "frontend_edit", "set_speech_rate", "set_voice",
)
DESK_TOOLS = (
    "show_on_screen", "open_settings", "calendar_show", "keep_sound_up", "focus_window", "stage_window", "desk_call",
    "play_at_desk", "review_wake_clips", "desktop_front", "read_window", "find_on_screen", "act_on_desktop",
    "computer_audit", "point_on_screen", "draw_diagram", "show_timeline", "on_screen", "start_task",
)

COMPONENTS = (
    Component("brain", "Brain and memory", (check("brain", _brain, "Claude Code logged in on this box, or brain.backend api with llm_api_key"),),
              modules=("today", "usage"), tools=CORE_TOOLS, core=True, doc="docs/setup.md"),
    Component("telegram", "Telegram", (check("telegram_bot_token", _telegram_token, "a bot token: the telegram_bot_token setting or config.toml"),),
              tools=("send_voice",), loops=("telegram bot",), doc="docs/setup.md"),
    Component("fleet", "Machines over ssh", (check("fleet", _remote_box, "another machine in DIABLO_FLEET"), program("ssh")),
              tools=("fleet_run", "fleet_fetch", "fleet_put"), packs=("fleet",), doc="docs/components.md"),
    Component("fleetview", "Fleet viewer", (setting("fleet.url", "DIABLO_FLEET_URL or the fleet.url setting, the fleet viewer's address"),),
              modules=("machines",), tools=("fleet_where", "fleet_power"), packs=("fleet",)),
    Component("desktop", "His desk", (role("desktop"),),
              tools=DESK_TOOLS, packs=("screen", "voice"), loops=("proactive offers", "interviews", "spoken check-ins"),
              doc="docs/presence.md"),
    Component("wake", "Wake the desktop for T3 work", (check("desktop wake", _desktop_wakes, "a desktop in DIABLO_FLEET with t3 and wake=MAC"),
                                                         component("t3")),
              tools=("wake_desktop",)),
    Component("t3", "T3 Code", (any_of(t3(), setting("t3.environments"), label="a machine with t3 in DIABLO_FLEET"),),
              tools=("t3_where", "watch_t3_thread"), packs=("t3", "t3-*"),
              loops=("T3 links", "T3 watches", "T3 threads"), rooms=("projects",), doc="docs/components.md"),
    Component("hue", "Hue lights", (setting("hue_bridge_ip"), setting("hue_app_key")),
              modules=("lights",), tools=("hue_light",), doc="docs/setup.md"),
    Component("mail", "Mail", (program("himalaya", "DIABLO_HIMALAYA", "/usr/local/bin/himalaya"),
                               check("mail accounts", _mail_accounts, "DIABLO_MAIL_ACCOUNTS or the mail.accounts setting")),
              modules=("mail",), packs=("mail",), loops=("mailbox", "mail news"), switch="DIABLO_MAIL", doc="docs/mail.md"),
    Component("peer", "Mail with a peer agent", (check("peer address", _peer_address, "DIABLO_MAIL_AGENT or the mail.autoreply setting"),
                                                 check("peer name", _peer_name, "DIABLO_PEER_NAME or the mail.names setting"),
                                                 component("mail")),
              modules=("jorbis",), tools=("mail_agent",), doc="docs/mail.md"),
    Component("mailcodes", "Codes from mail", (component("mail"),), loops=("mail codes",), doc="docs/mail.md"),
    Component("parcels", "Parcels", (component("mail"),), modules=("parcels",), doc="docs/parcels.md"),
    Component("standby", "Standby hub", (any_of(env("DIABLO_STANDBY_URL"), check("standby", _standby_table, "a [standby] table in config.toml"),
                                                label="DIABLO_STANDBY_URL, or a [standby] table on the standby"),),
              loops=("standby mirror",), doc="docs/standby.md"),
    Component("camera", "Room camera", (any_of(env("DIABLO_CAMERA_URL"), env("DIABLO_STANDBY_URL"), label="DIABLO_CAMERA_URL"),),
              tools=("room_camera",), doc="docs/camera.md"),
    Component("phone", "His phone", (setting("phone.received", "a phone whose Diablo app has checked in"),),
              modules=("phone",), tools=("phone_status",), packs=("phone",), loops=("bedtime", "wake-up"), doc="docs/phone.md"),
    Component("health", "Health from the phone and watch", (component("phone"),),
              modules=("health",), loops=("Health Connect meals",), doc="docs/health.md"),
    Component("food", "Food delivery", (any_of(env("DIABLO_DELIVERY_AT"), component("phone"), label="DIABLO_DELIVERY_AT, or a phone that reports where it is"),),
              modules=("food",), doc="docs/meals.md"),
    Component("purchases", "Buying for him", (component("food"),), modules=("purchase",), loops=("order tracking",),
              doc="docs/purchases.md"),
    Component("practice", "Language practice", (setting("practice.language"),),
              tools=("japanese_level", "japanese_coach"), packs=("japanese",), loops=("practice",), rooms=("japanese",),
              used=_rows("coach_sessions", "japanese_tries", "japanese_said"), doc="docs/learning.md"),
    Component("accent", "Pronunciation check", (component("practice"), any_of(env("DIABLO_ACCENT_URL"), env("DIABLO_STANDBY_URL"), label="DIABLO_ACCENT_URL")),
              doc="docs/pronunciation.md"),
    Component("people", "People in his photos", (any_of(setting("people.host"), role("desktop"), label="a desktop in DIABLO_FLEET"), program("ssh")),
              modules=("people",), packs=("people",), doc="docs/people.md"),
    Component("reminders", "Reminders", (program("remind", "DIABLO_REMIND_BIN", "~/.local/bin/remind"),),
              modules=("reminders",), loops=("due reminders",), doc="reminders/README.md"),
    Component("voices", "Fish Audio voices", (check("fish key", _fish_key, "a Fish Audio key: fish.api_key or FISH_API_KEY"),),
              tools=("choose_voice", "catalogue_voice"), packs=("voice",), doc="docs/voice.md"),
    Component("vault", "Notes vault", (folder("DIABLO_BRAIN", "~/Obsidian/Agent"),), tools=("brain_search", "brain_read", "brain_log")),
    Component("network", "Network panel", (program("tailscale"),), modules=("network",)),
    Component("selftest", "Self-test", (check("fleet", _remote_box, "another machine in DIABLO_FLEET"),),
              modules=("selftest",), loops=("self-test",), switch="DIABLO_SELFTEST", doc="docs/selftest.md"),
    Component("spendwatch", "Spend watch", (), loops=("spend watch",), switch="DIABLO_SPENDWATCH", doc="docs/api.md"),
    Component("autoship", "Updates after a merge", (env("DIABLO_REPO", "DIABLO_REPO, the GitHub repo to follow"),
                                                     check("systemd", _under_systemd, "the hub running as a systemd unit")),
              loops=("autoship",), switch="DIABLO_AUTOSHIP", doc="docs/api.md"),
    Component("workout", "Workouts", (), modules=("workout",), packs=("health",), used=_trained),
    Component("meals", "Meals", (), modules=("meals",), packs=("food",), loops=("meal sorter",), used=_rows("meals")),
    Component("groceries", "Shopping list", (), modules=("groceries",), packs=("food",), used=_rows("groceries")),
    Component("taste", "His taste", (), modules=("taste",), packs=("food",), used=_rows("tastes")),
    Component("artifacts", "Artifacts", (),
              tools=("artifact_create", "artifact_update", "artifact_read", "artifact_find", "artifact_show", "artifact_change"),
              packs=("artifacts",), doc="docs/artifacts.md"),
    Component("study", "Study plan and calendar", (), modules=("calendar",), packs=("study",),
              used=_rows("calendar_entries", "study_plans")),
)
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
        return need.name not in seen and _state(BY_ID[need.name], seen)["on"]
    if kind == "any":
        return any(_met(option, seen) for option in need.options)
    if kind == "check":
        try:
            return bool(need.options[0]())
        except Exception:
            return False
    return False


def _says(need):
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
        return f"{BY_ID[need.name].title} on"
    if need.kind == "any":
        return " or ".join(option.says() for option in need.options)
    return need.name


def enabled(comp):
    if comp.core:
        return True
    if comp.switch and os.environ.get(comp.switch, "1").strip().lower() in OFF:
        return False
    return str(_settings_get(f"components.{comp.id}") or "on").strip().lower() not in OFF


def _state(comp, seen=()):
    seen = (*seen, comp.id)
    needs = [{"needs": need.says(), "kind": need.kind, "met": _met(need, seen)} for need in comp.needs]
    configured = all(need["met"] for need in needs)
    switched_on = enabled(comp)
    return {"id": comp.id, "title": comp.title, "core": comp.core, "enabled": switched_on, "configured": configured,
            "on": comp.core or (switched_on and configured), "needs": needs, "modules": list(comp.modules),
            "tools": list(comp.tools), "packs": list(comp.packs), "loops": list(comp.loops), "doc": comp.doc}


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
        return bool(comp.used())
    except Exception:
        return True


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
