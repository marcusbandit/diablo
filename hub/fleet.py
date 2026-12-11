"""The boxes Diablo knows, each with its roles, from this box's local.env (docs/config.md).

DIABLO_FLEET lists them, best T3 box first: entries split by ';', fields by whitespace, the ssh
alias first, then its roles, `t3` when it runs T3 Code and `wake=MAC` for wake on LAN:

    DIABLO_FLEET="box-hub hub t3; box-standby standby t3; box-desktop desktop t3 wake=00:11:22:33:44:55"

Without it the fleet is what the older keys name: DIABLO_DESKTOP_HOST with DIABLO_WOL_MAC and
DIABLO_LAPTOPS, both taken to run T3, and DIABLO_FLEET_EXTRA. Code asks by role, never by name.
"""

import logging
import socket
import subprocess
from dataclasses import dataclass

log = logging.getLogger("diablo.fleet")

ROLES = ("hub", "standby", "desktop", "laptop", "build", "other")


@dataclass(frozen=True)
class Box:
    host: str
    roles: tuple = ("other",)
    t3: bool = False
    mac: str = ""

    @property
    def role(self):
        return self.roles[0]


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
    boxes += [Box(host, ("laptop",), True) for host in _split(_env("DIABLO_LAPTOPS"))]
    return boxes


def boxes():
    found = parse(_env("DIABLO_FLEET")) or _older_keys()
    known = {box.host for box in found}
    for host in _split(_env("DIABLO_FLEET_EXTRA")):
        if host not in known:
            known.add(host)
            found.append(Box(host))
    return found


def hosts():
    return [box.host for box in boxes()]


def find(host):
    return next((box for box in boxes() if box.host == host), None)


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
    """The T3 box new and small work goes to: the standby, else the hub, else any T3 box that is not a desktop or a laptop."""
    t3 = [box for box in boxes() if box.t3]
    for role in ("standby", "hub", "build"):
        found = next((box.host for box in t3 if role in box.roles), "")
        if found:
            return found
    return next((box.host for box in t3 if not {"desktop", "laptop"} & set(box.roles)), "")


def main_hub():
    """How texts name the always-on hub box: its alias, or "the main hub" when none is set."""
    return by_role("hub") or "the main hub"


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


def local():
    return socket.gethostname().split(".")[0]


def _check(host):
    known = hosts()
    if host not in known:
        return f"unknown host {host}; fleet is {', '.join(known) or 'empty, set DIABLO_FLEET in local.env'}"
    if host == local():
        return "that host runs this very agent, use run_shell instead"
    return None


def fleet_run(host, command, timeout=60):
    reject = _check(host)
    if reject:
        return reject
    try:
        done = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", host, command],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return f"timed out after {timeout}s"
    except OSError as error:
        return f"ssh failed: {error}"
    out = (done.stdout + done.stderr).strip()
    note = notes().get(host)
    if note:
        out += f"\n(note: {note})"
    return f"exit {done.returncode}\n{out[:4000] or '(no output)'}"


def fleet_fetch(host, remote_path, local_path="/tmp/opencode"):
    reject = _check(host)
    if reject:
        return reject
    try:
        done = subprocess.run(
            ["scp", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes", f"{host}:{remote_path}", local_path],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return "scp timed out after 60s"
    except OSError as error:
        return f"scp failed: {error}"
    if done.returncode != 0:
        return f"scp failed: {done.stderr.strip()[:300]}"
    return f"fetched {host}:{remote_path} to {local_path}"


def fleet_put(host, local_path, remote_path):
    reject = _check(host)
    if reject:
        return reject
    try:
        done = subprocess.run(
            ["scp", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes", local_path, f"{host}:{remote_path}"],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return "scp timed out after 60s"
    except OSError as error:
        return f"scp failed: {error}"
    if done.returncode != 0:
        return f"scp failed: {done.stderr.strip()[:300]}"
    return f"put {local_path} to {host}:{remote_path}"
