"""His shell without the hub's keys: a session of the claude CLI and everything it runs, inside bubblewrap.

Inside it the box looks as it does outside, with these gone: the hub's config, its database and their old copies, the keys of
his connections, what the hub keeps in ~/.config/diablo beside its word lists, the private keys of ssh, and the hub's own
process with its open files. The hub's code can be read and not changed. ssh still works: an agent of the hub signs, and gives
no key away. The user's own service manager is gone too, since it starts anything outside.

What a session needs of the hub it asks for with its own key (hub/session.py): the tools, a look into the database
(hub/looking.py), and the rules for a command (hub/rules.py).

It is on where bubblewrap works and brain.sandbox is not "off". It does not hold against somebody who sits on another box of his
and comes back from there over ssh: the rules refuse ssh to this very box and no more.
"""

import functools
import logging
import os
import re
import shutil
import socket
import subprocess
import threading
from pathlib import Path

from . import config, session, settings, shellread
from .skillbook import HUB_ROOT

logger = logging.getLogger(__name__)

WAYS = ("on", "off")
SHOWN = {"voices.json", "hearing.txt", "pronunciation.toml"}
KEPT_BACK = re.compile(r"^(?:config\.toml|standby\.json|.+\.db)(?:[.-].*)?$|\.bak\b|\.bak-|^archive$|^\.env")
CODE = {"hub", "venv", ".venv"}
LEFT = re.compile(r"^(?:DBUS_SESSION_BUS_ADDRESS|DIABLO_HUB_DB|DIABLO_HUB_CONFIG|NOTIFY_SOCKET|LISTEN_\w+|INVOCATION_ID)$")
NEEDED = ("CLAUDE_", "ANTHROPIC_", "GH_")
PRIVATE = b"PRIVATE KEY-----"
COPIES = {"scp", "sftp", "rsync"}
AGENT_S = 10
SSH_WORDS = Path("/etc/ssh/ssh_config.d")
_agent = {"proc": None, "at": "", "keys": ()}
_lock = threading.Lock()


@functools.lru_cache(maxsize=1)
def able():
    """Whether bubblewrap can do this here. Not every box lets a user make a namespace, also with it installed."""
    program = shutil.which("bwrap")
    if not program or not shutil.which("curl"):
        return ""
    try:
        done = subprocess.run([program, "--dev-bind", "/", "/", "--unshare-pid", "--proc", "/proc", "--tmpfs", str(Path.home() / ".ssh") if (Path.home() / ".ssh").is_dir() else "/tmp",
                               "true"], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return program if done.returncode == 0 else ""


def on():
    """Whether a session that starts now is shut in. One whose tools run beside it needs the hub's files, so it never is."""
    return session.in_hub() and str(settings.get("brain.sandbox") or WAYS[0]).strip().lower() != "off" and bool(able())


def state():
    """What his shell is, for the settings page and the health of the hub."""
    if not session.in_hub() or str(settings.get("brain.sandbox") or WAYS[0]).strip().lower() == "off":
        return "off"
    return "on" if able() else "missing"


def folder(*more):
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config").joinpath("diablo", *more)


def ssh_keys():
    """The private keys of ssh in his home: files that say so in their first line."""
    found = []
    for path in sorted((Path.home() / ".ssh").glob("*")):
        try:
            if path.is_file() and PRIVATE in path.open("rb").readline(200):
                found.append(path)
        except OSError:
            continue
    return found


def runtime():
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")


def agent():
    """The socket of the hub's own ssh agent, which holds his keys while the hub runs, or nothing."""
    keys = tuple(str(path) for path in ssh_keys())
    with _lock:
        proc = _agent["proc"]
        if proc is not None and proc.poll() is None and _agent["keys"] == keys:
            return _agent["at"]
        if proc is not None:
            proc.terminate()
        _agent.update(proc=None, at="", keys=keys)
        if not keys or not shutil.which("ssh-agent"):
            return ""
        at = runtime() / f"diablo-agent-{os.getpid()}.sock"
        try:
            at.unlink(missing_ok=True)
            proc = subprocess.Popen(["ssh-agent", "-D", "-a", str(at)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(100):
                if at.exists() or proc.poll() is not None:
                    break
                threading.Event().wait(0.02)
            for each in keys:
                added = subprocess.run(["ssh-add", "-q", each], env={**os.environ, "SSH_AUTH_SOCK": str(at), "SSH_ASKPASS_REQUIRE": "never"}, stdin=subprocess.DEVNULL,
                                       capture_output=True, text=True, timeout=AGENT_S)
                if added.returncode:
                    logger.warning("the ssh agent did not take a key: %s", added.stderr.strip()[-200:])
        except (OSError, subprocess.SubprocessError) as error:
            logger.warning("no ssh agent for his shell: %s", error)
            return ""
        _agent.update(proc=proc, at=str(at))
        return str(at)


def close():
    with _lock:
        if _agent["proc"] is not None:
            _agent["proc"].terminate()
        _agent.update(proc=None, at="", keys=())


def public_of(key):
    """The public half of a key where ssh looks for it, so it knows which one to ask the agent for."""
    beside = key.with_name(key.name + ".pub")
    if beside.exists():
        return None
    made = runtime() / f"diablo-{key.name}.pub"
    done = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", str(key)], stdin=subprocess.DEVNULL, capture_output=True, timeout=AGENT_S)
    if done.returncode:
        return None
    made.write_bytes(done.stdout)
    return made


def ssh_words():
    """The box's own settings for ssh as files of this user. In a namespace root's files look like nobody's, and ssh refuses
    those with "bad owner"."""
    if not SSH_WORDS.is_dir():
        return []
    made = runtime() / "diablo-ssh.d"
    made.mkdir(mode=0o700, exist_ok=True)
    for old in made.iterdir():
        old.unlink()
    for path in SSH_WORDS.iterdir():
        try:
            (made / path.name).write_bytes(path.read_bytes())
        except OSError:
            continue
    return ["--ro-bind", str(made), str(SSH_WORDS)]


def binds():
    """What bubblewrap lays over the box, in order."""
    out = []
    out += ["--tmpfs", str(HUB_ROOT)]
    for path in sorted(HUB_ROOT.iterdir()):
        if not KEPT_BACK.search(path.name):
            out += ["--ro-bind" if path.name in CODE else "--bind", str(path), str(path)]
    covered = [Path(config.config_path()), Path(os.environ.get("DIABLO_HUB_DB") or HUB_ROOT / "diablo.db")]
    for path in covered:
        if path.exists() and HUB_ROOT not in path.parents:
            for each in sorted(path.parent.glob(path.name + "*")):
                out += ["--ro-bind", "/dev/null", str(each)]
    if folder().is_dir():
        out += ["--tmpfs", str(folder())]
        for name in sorted(SHOWN):
            if folder(name).exists():
                out += ["--bind", str(folder(name)), str(folder(name))]
    for path in hidden():
        if path.is_dir():
            out += ["--tmpfs", str(path)]
    keys = ssh_keys()
    for key in keys:
        made = public_of(key)
        out += ["--ro-bind", "/dev/null", str(key)]
        if made is not None:
            out += ["--ro-bind", str(made), str(key) + ".pub"]
    out += ssh_words()
    if (runtime() / "systemd").is_dir():
        out += ["--tmpfs", str(runtime() / "systemd")]
    if (runtime() / "bus").exists():
        out += ["--ro-bind", "/dev/null", str(runtime() / "bus")]
    return out


def hidden():
    """The folders of the parts that hold keys."""
    from . import parts

    return [Path(path) for hook in parts.hooks("kept from his shell") for path in hook()]


@functools.lru_cache(maxsize=256)
def is_here(host):
    """Whether ssh to this name ends on this box: ssh says which address it means, and one of our own can be bound."""
    try:
        done = subprocess.run(["ssh", "-G", "--", host], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
        named = next((line.split(" ", 1)[1] for line in done.stdout.splitlines() if line.startswith("hostname ")), host)
        for family, kind, _, _, address in socket.getaddrinfo(named, None, type=socket.SOCK_STREAM):
            with socket.socket(family, kind) as probe:
                try:
                    probe.bind((address[0], 0, *address[2:]))
                    return True
                except OSError:
                    continue
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return False


def reached(command):
    """The boxes a command gets to over ssh, by the names it gives them."""
    if command.host:
        return [str(command.host)]
    program = os.path.basename(command.words[0]) if command.words else ""
    if program not in COPIES:
        return []
    ends = ":|$" if program == "sftp" else ":"
    named = [re.match(r"(?:sftp|scp|rsync)://([^/:]+)", word) or re.match(rf"([^/:\s]+)(?:{ends})", word) for word in command.words[1:] if not word.startswith("-")]
    return [found.group(1) for found in named if found]


def refused(command):
    """Why a command may not run, when it would come back to this box from outside, or nothing."""
    read = shellread.read(command)
    if any(each.root and not each.host for each in read):
        return ("refused: nothing runs as root from the shell you are in, not with his yes either. Give him the whole command in a code block, "
                "to run himself on this box. As root on another box it goes over ssh as before.")
    if any(is_here(host) for each in read for host in reached(each)):
        return "refused: that is ssh into the box you are on, which leaves the shell you were given. Run it here without ssh; hub_look reads the hub's database."
    return None


def wrap(argv):
    """The command line of a session, shut in."""
    return [able(), "--dev-bind", "/", "/", *binds(), "--unshare-pid", "--proc", "/proc", "--die-with-parent", "--", *argv]


def environment(env):
    """The environment of a session, without what names a key or the hub's own files."""
    out = {name: value for name, value in env.items()
           if not LEFT.match(name) and (name.startswith(NEEDED) or name == session.ENV or not settings.secret(name))}
    at = agent()
    out.pop("SSH_AUTH_SOCK", None)
    return {**out, **({"SSH_AUTH_SOCK": at} if at else {})}
