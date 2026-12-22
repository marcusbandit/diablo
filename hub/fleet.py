"""The machines Diablo knows, each with its roles, from this box's local.env (docs/components.md).

DIABLO_FLEET lists them, best T3 box first: entries split by ';', fields by whitespace, the ssh
alias first, then its roles, `t3` when it runs T3 Code and `wake=MAC` for wake on LAN. `diablo
setup` writes it:

    DIABLO_FLEET="hubbox hub t3; sparebox standby t3; deskbox desktop t3 wake=00:11:22:33:44:55"

Without it the fleet is what the older keys name: DIABLO_DESKTOP_HOST with DIABLO_WOL_MAC,
DIABLO_LAPTOPS and DIABLO_FLEET_EXTRA. Code asks for a box by its role, never by its name, and a
hub with no fleet has no machines to reach.
"""

import logging
import socket
from dataclasses import dataclass

log = logging.getLogger("diablo.fleet")

ROLES = ("hub", "standby", "desktop", "laptop", "build", "other")
LOCAL = {socket.gethostname().split(".")[0]}


@dataclass(frozen=True)
class Box:
    host: str
    roles: tuple = ("other",)
    t3: bool = False
    mac: str = ""


def _env(key):
    from hub import localenv

    return localenv.get(key).strip()


def _split(raw):
    return [item.strip() for item in str(raw or "").split(",") if item.strip()]


def parse(text):
    boxes, seen = [], set()
    for entry in str(text or "").split(";"):
        fields = entry.split()
        if not fields or fields[0] in seen:
            continue
        roles, t3, mac = [], False, ""
        for field in fields[1:]:
            word = field.lower()
            if word in ROLES and word not in roles:
                roles.append(word)
            elif word == "t3":
                t3 = True
            elif word.startswith("wake="):
                mac = field.split("=", 1)[1]
        seen.add(fields[0])
        boxes.append(Box(fields[0], tuple(roles or ["other"]), t3, mac))
    return boxes


def _older_keys():
    boxes = []
    desktop = _env("DIABLO_DESKTOP_HOST")
    if desktop:
        boxes.append(Box(desktop, ("desktop",), True, _env("DIABLO_WOL_MAC")))
    boxes += [Box(host, ("laptop",), True) for host in _split(_env("DIABLO_LAPTOPS")) if host != desktop]
    return boxes


def listed():
    """The boxes DIABLO_FLEET (or the older keys) names, without the extras."""
    return parse(_env("DIABLO_FLEET")) or _older_keys()


def boxes():
    found = listed()
    known = {box.host for box in found}
    for host in _split(_env("DIABLO_FLEET_EXTRA")):
        if host not in known:
            known.add(host)
            found.append(Box(host))
    return found


def hosts():
    return [box.host for box in boxes()]


def others():
    """The boxes other than this one: the ones reached over ssh."""
    return [box.host for box in boxes() if box.host.lower() not in {name.lower() for name in LOCAL}]


def find(host):
    host = str(host or "").strip().split(".")[0].lower()
    return next((box for box in boxes() if box.host.lower() == host), None)


def with_role(role):
    return [box.host for box in boxes() if role in box.roles]


def by_role(role):
    """The first box with this role, or "" when the fleet has none."""
    found = with_role(role)
    return found[0] if found else ""


def roles(host):
    box = find(host)
    return box.roles if box else ()


def t3_hosts():
    return [box.host for box in boxes() if box.t3]


def work_host():
    """The T3 box new and small work goes to: the standby, else the hub, else a build box, else any
    T3 box that is not a desktop or a laptop."""
    t3 = [box for box in boxes() if box.t3]
    for role in ("standby", "hub", "build"):
        found = next((box.host for box in t3 if role in box.roles), "")
        if found:
            return found
    return next((box.host for box in t3 if not {"desktop", "laptop"} & set(box.roles)), "")


def mac(host):
    box = find(host)
    return box.mac if box else ""


def notes():
    """A note for a box, from DIABLO_FLEET_NOTES=host1=a note;host2=another."""
    found = {}
    for item in _env("DIABLO_FLEET_NOTES").split(";"):
        host, _, note = item.partition("=")
        if host.strip() and note.strip():
            found[host.strip()] = note.strip()
    return found
