"""His shell without the hub's keys: a session of the claude CLI and everything it runs, inside bubblewrap.

Inside it the whole box can be read and nothing of it changed, with two lists the other way around. What the setting brain.writes names and
the hub's own home folder can be written. What holds a key, or a way to start something outside, is not there at all: of the hub's folder only what
SHOWN names, nothing of its config and state but the guards' own folder, the private keys of ssh, HELD, the sockets in /run, and
/tmp, which is one of its own. A program that later runs outside cannot be changed from inside.

ssh signs through the hub, for any box but this one, and tailscale can be looked at (hub/shelldoors.py). What a session needs of
the hub it asks for with its own key (hub/session.py): the tools, a look into the database (hub/looking.py), and the rules for a
command (hub/rules.py). A file it names to the hub is read by opened(), and git for the rules by run(), so a name or a repository
made inside leads the hub nowhere it does not go itself.

It is on where bubblewrap works and brain.sandbox is not "off".
"""

import functools
import logging
import os
import re
import shutil
import socket
import stat
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import config, files, lockguard, session, settings, shelldoors, shellread, skillbook
from .skillbook import HUB_ROOT

logger = logging.getLogger(__name__)

WAYS = ("on", "off")
SHOWN = ("hub", "venv", ".venv", "web", "docs", "README.md", "AGENTS.md", "requirements.txt")
WORDS = {"voices.json", "hearing.txt", "pronunciation.toml"}
HELD = (".gnupg", ".password-store", ".aws", ".kube", ".docker", ".netrc", ".pki", ".bash_history", ".zsh_history", ".config/himalaya", ".config/syncthing", ".local/state/syncthing",
        ".local/state/diablo-*", ".local/share/keyrings", ".t3/userdata", ".config/*secret*", ".local/share/*secret*", ".local/state/*secret*")
RUNS_OUTSIDE = ("agents", "commands", "skills", "rules", "plugins", "output-styles", "portable", "opt-in", "hooks")
SETS_OUTSIDE = {"settings.json": "{}\n", "CLAUDE.md": ""}
CACHES = ("ms-playwright",)
LEFT = re.compile(r"^(?:DBUS_SESSION_BUS_ADDRESS|DIABLO_HUB_DB|DIABLO_HUB_CONFIG|NOTIFY_SOCKET|LISTEN_\w+|INVOCATION_ID|TMPDIR|SSH_AUTH_SOCK)$")
NEEDED = ("CLAUDE_", "ANTHROPIC_", "GH_")
SSH_SEEN = re.compile(r"^(?:config|known_hosts2?|authorized_keys|.+\.(?:pub|conf))$")
PRIVATE = b"PRIVATE KEY-----"
COPIES = {"scp", "sftp", "rsync"}
SSH_WORDS = Path("/etc/ssh/ssh_config.d")
RUN_SEEN = ("/run/systemd/resolve", "/run/systemd/system", "/run/log/journal")
SYSTEM_BUS = Path("/run/dbus/system_bus_socket")
OWN_TMP = ("/tmp", "/var/tmp")
TMP_DAYS = 3
KEY_S = 10
_doors = {"proc": None, "keys": None, "agent": None, "tailscale": None}
_swept = {"next": 0.0}
_lock = threading.Lock()


class Hidden(OSError):
    """The hub does not open this for a session."""


@functools.lru_cache(maxsize=1)
def able():
    """Where bubblewrap is, when it can do this here. Not every box lets a user make a namespace, also with it installed."""
    program = shutil.which("bwrap")
    if not program or not shutil.which("curl"):
        return ""
    try:
        done = subprocess.run([program, "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-pid", "--unshare-ipc", "--proc", "/proc", "--tmpfs", "/run", "true"], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return program if done.returncode == 0 else ""


def wanted():
    """One whose tools run beside it needs the hub's files, so it is never shut in."""
    return session.in_hub() and str(settings.get("brain.sandbox") or WAYS[0]).strip().lower() != "off"


def on():
    """Whether a session that starts now is shut in."""
    return wanted() and bool(able())


def state():
    return "off" if not wanted() else "on" if able() else "missing"


def folder(*more):
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config").joinpath("diablo", *more)


def runtime():
    """The runtime folder inside, which starts empty."""
    return Path(f"/run/user/{os.getuid()}")


def own(*more):
    """The folder the hub keeps for its shells. Nobody else can read it."""
    path = (lockguard.STATE / "shell").joinpath(*more)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def parted():
    """The folders of the parts that hold keys. They are made first, so a key that comes later is out of sight too."""
    from . import parts

    found = [Path(path) for hook in parts.hooks("kept from his shell") for path in hook()]
    for path in found:
        try:
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError:
            continue
    return found


def beside(path):
    """What covers a file of the hub: its own folder with it, or only the file when that folder holds more than the hub's."""
    path = Path(path).resolve()
    if HUB_ROOT.resolve() in path.parents:
        return []
    if path.parent in (Path("/"), Path("/etc"), Path.home()) or path.parent in Path.home().parents:
        return sorted(path.parent.glob(path.name + "*"))
    return [path.parent]


def held():
    """Everything that is not there inside, folders and files."""
    home = Path.home()
    found = [HUB_ROOT, lockguard.STATE, home / ".local" / "state" / "diablo", folder(), home / ".ssh", *parted(), *beside(config.config_path()), *beside(os.environ.get("DIABLO_HUB_DB") or HUB_ROOT / "diablo.db")]
    for name in HELD:
        found += sorted(home.glob(name))
    return list(dict.fromkeys(path.resolve() for path in found if path.exists()))


def writable():
    """The folders of his a shell may change."""
    named = (Path(each.strip()).expanduser() for each in str(settings.get("brain.writes") or "").split(",") if each.strip())
    return [path.resolve() for path in named if path.is_absolute() and path.is_dir() and path.resolve() not in (Path.home().resolve(), *Path.home().resolve().parents)]


def shown():
    """What is there again of the folders held() takes away, to be read."""
    found = [HUB_ROOT / name for name in SHOWN] + [files.root(), lockguard.STATE / lockguard.GUARD, *(folder(name) for name in sorted(WORDS))]
    (lockguard.STATE / lockguard.GUARD).mkdir(parents=True, exist_ok=True)
    return [path for path in found if path.exists()]


def runs_outside(places):
    """What lies in a folder a shell may write and yet runs outside it: the programs his ~/.local/bin points at, and what a vault
    loads into Obsidian."""
    found = []
    for place in places:
        found += [*place.glob(".obsidian"), *place.glob("*/.obsidian")]
        for link in (Path.home() / ".local" / "bin").glob("*"):
            real = Path(os.path.realpath(link))
            if link.is_symlink() and place in real.parents:
                found.append(place / real.relative_to(place).parts[0])
    return list(dict.fromkeys(path for path in found if path.exists()))


def claude_binds():
    """The CLI keeps its sessions and its login in its folder. What other sessions on the box go by there stays as it is, and its
    settings file is a copy, since that one can name programs too."""
    kept = os.environ.get("CLAUDE_CONFIG_DIR")
    place = Path(kept).expanduser() if kept else Path.home() / ".claude"
    if not place.is_dir():
        return []
    out = ["--bind", str(place), str(place)]
    for name in RUNS_OUTSIDE:
        (place / name).mkdir(exist_ok=True)
        out += ["--ro-bind-try", str(place / name), str(place / name)]
    for name, empty in SETS_OUTSIDE.items():
        if not (place / name).exists():
            (place / name).write_text(empty)
        out += ["--ro-bind-try", str(place / name), str(place / name)]
    said = place / ".claude.json" if kept else Path.home() / ".claude.json"
    if said.exists():
        copy = own("claude") / f"{uuid.uuid4().hex}.json"
        copy.touch(mode=0o600)
        copy.write_bytes(said.read_bytes())
        out += ["--bind-try", str(copy), str(said)]
    return out


def is_key(path):
    try:
        with path.open("rb") as handle:
            return PRIVATE in handle.read(4096)
    except OSError:
        return False


def ssh_keys():
    """The private keys of ssh in his home."""
    return [path for path in sorted((Path.home() / ".ssh").rglob("*")) if path.is_file() and is_key(path)]


def public_of(key):
    """The public half of a key that has none beside it, so ssh knows which one to ask the agent for."""
    made = own("ssh") / f"{key.name}.pub"
    if not made.exists() or made.stat().st_mtime < key.stat().st_mtime:
        done = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", str(key)], stdin=subprocess.DEVNULL, capture_output=True, timeout=KEY_S)
        if done.returncode:
            return None
        put(made, done.stdout)
    return made


def put(path, data):
    """Writes a file at once, for the sessions that start at the same moment."""
    fresh = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    fresh.write_bytes(data)
    fresh.replace(path)


def ssh_binds():
    """His ssh with its settings, the boxes it knows and the public keys. The box's own settings come as files of this user: in a
    namespace root's files look like nobody's, and ssh refuses those with "bad owner"."""
    out, home = [], Path.home() / ".ssh"
    for path in sorted(home.rglob("*")) if home.is_dir() else ():
        if path.is_file() and SSH_SEEN.match(path.name) and not is_key(path):
            out += ["--bind-try" if path.name.startswith("known_hosts") else "--ro-bind-try", str(path), str(path)]
    try:
        for key in ssh_keys():
            made = None if key.with_name(key.name + ".pub").exists() else public_of(key)
            if made is not None:
                out += ["--ro-bind-try", str(made), str(key) + ".pub"]
        if SSH_WORDS.is_dir():
            words = own("ssh", "words")
            for path in SSH_WORDS.glob("*.conf"):
                put(words / path.name, path.read_bytes())
            out += ["--ro-bind-try", str(words), str(SSH_WORDS)]
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning("ssh in his shell goes without some of its settings: %s", error)
    return out


def doors():
    """What stands in for the sockets that are gone, open while the hub runs. The binds for them."""
    out, at = [], own("doors")
    with _lock:
        keys = tuple((str(path), path.stat().st_mtime) for path in ssh_keys())
        proc, door = _doors["proc"], _doors["agent"]
        if door is None or proc is None or proc.poll() is not None or not door.open() or _doors["keys"] != keys:
            shut("agent")
            real = own("agent") / "real"
            proc = shelldoors.agent(real, [path for path, _ in keys]) if keys else None
            _doors.update(proc=proc, keys=keys, agent=shelldoors.Door(at / "ssh" / "agent", lambda client, mine=shelldoors.own_keys(): shelldoors.sign_for(client, real, mine)) if proc else None)
        if shelldoors.TAILSCALE.exists() and (_doors["tailscale"] is None or not _doors["tailscale"].open()):
            _doors["tailscale"] = shelldoors.Door(at / "tailscale" / shelldoors.TAILSCALE.name, lambda client: shelldoors.look_for(client, shelldoors.TAILSCALE))
        if _doors["agent"]:
            out += ["--ro-bind-try", str(at / "ssh"), str(agent_at().parent)]
        if _doors["tailscale"]:
            out += ["--ro-bind-try", str(at / "tailscale"), str(shelldoors.TAILSCALE.parent)]
    return out


def agent_at():
    """Where the door to the agent is, inside."""
    return Path("/run/diablo/agent")


def shut(name):
    if _doors[name] is not None:
        _doors[name].close()
        _doors[name] = None
    if name == "agent" and _doors["proc"] is not None:
        _doors["proc"].terminate()
        _doors["proc"] = None


def close():
    with _lock:
        shut("agent")
        shut("tailscale")


@functools.lru_cache(maxsize=1)
def bus():
    """The system's bus, to ask how a service is. It stays out where this user may start services over it without a word."""
    if not SYSTEM_BUS.exists():
        return False
    try:
        asked = shutil.which("pkcheck")
        return not asked or subprocess.run([asked, "--action-id", "org.freedesktop.systemd1.manage-units", "--process", str(os.getpid())], capture_output=True, timeout=10).returncode != 0
    except (OSError, subprocess.SubprocessError):
        return False


def run_binds():
    out = ["--tmpfs", "/run"]
    named = os.path.realpath("/etc/resolv.conf")
    seen = [*RUN_SEEN, *([str(SYSTEM_BUS)] if bus() else []), *([named] if named.startswith("/run/") else [])]
    for path in seen:
        out += ["--ro-bind-try", path, path]
    return out


def sockets():
    """The sockets in his home that something outside listens on."""
    try:
        listed = Path("/proc/net/unix").read_text().splitlines()[1:]
    except OSError:
        return []
    home, found = f"{Path.home()}/", set()
    for line in listed:
        path = line.split(None, 7)[7:]
        if path and path[0].startswith(home) and os.path.exists(path[0]):
            found.add(path[0])
    return sorted(found)


def binds(mine=(), brain=False):
    """What bubblewrap lays over the box, in order: later ones lie on top. mine: files of the hub that are for this session.
    brain: the CLI runs in it."""
    out = run_binds()
    for path in OWN_TMP:
        out += ["--bind", str(own(path.strip("/").replace("/", "-"))), path]
    writes = writable()
    for path in writes:
        out += ["--bind-try", str(path), str(path)]
    if (Path.home() / ".cache").is_dir():
        out += ["--bind", str(own("cache")), str(Path.home() / ".cache")]
        for name in CACHES:
            out += ["--ro-bind-try", str(Path.home() / ".cache" / name), str(Path.home() / ".cache" / name)]
    if brain:
        out += claude_binds()
    for path in runs_outside(writes):
        out += ["--ro-bind-try", str(path), str(path)]
    for path in sockets():
        out += ["--ro-bind-try", "/dev/null", path]
    for path in held():
        out += ["--tmpfs", str(path)] if path.is_dir() else ["--ro-bind-try", "/dev/null", str(path)]
    for path in (*shown(), *mine):
        out += ["--ro-bind-try", str(path), str(path)]
    work = skillbook.home()
    (work / ".claude").mkdir(exist_ok=True)
    out += ["--bind", str(work), str(work), "--ro-bind", str(work / ".claude"), str(work / ".claude")]
    return [*out, *ssh_binds(), *doors(), "--perms", "0700", "--dir", str(runtime())]


def wrap(argv, mine=(), cwd=None, brain=False):
    """The command line of a session, shut in."""
    return [able(), "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-pid", "--unshare-ipc", "--proc", "/proc", *binds(mine, brain), "--chdir", str(cwd or skillbook.home()), "--die-with-parent", "--", *argv]


def environment(env):
    """The environment of a session, without what names a key or the hub's own files."""
    out = {name: value for name, value in env.items()
           if not LEFT.match(name) and (name.startswith(NEEDED) or name == session.ENV or not settings.secret(name))}
    return {**out, "XDG_RUNTIME_DIR": str(runtime()), **({"SSH_AUTH_SOCK": str(agent_at())} if _doors["agent"] else {})}


def shut_in(argv, env, *mine):
    """A session's command line and environment."""
    sweep()
    argv = wrap(argv, mine, brain=True)
    return argv, environment(env)


def sweep():
    """Throws out what shells left in their /tmp days ago, and the copies of the CLI's settings."""
    if time.monotonic() < _swept["next"]:
        return
    _swept["next"] = time.monotonic() + 3600
    until = time.time() - TMP_DAYS * 86400
    for name in ("tmp", "var-tmp", "claude"):
        for path in own(name).iterdir():
            try:
                if newest(path) < until:
                    shutil.rmtree(path, ignore_errors=True) if path.is_dir() and not path.is_symlink() else path.unlink()
            except OSError:
                continue


def newest(path):
    """When something in it last changed."""
    last = path.lstat().st_mtime
    for at, names, held_there in os.walk(path) if path.is_dir() and not path.is_symlink() else ():
        last = max([last, *(os.lstat(os.path.join(at, name)).st_mtime for name in (*names, *held_there))])
    return last


def run(argv, cwd=None, **more):
    """subprocess.run for a program the hub starts in a place a session made, such as git in a repository: the settings there can
    name programs, so it runs where the session does."""
    if not on():
        return subprocess.run(argv, **({"cwd": cwd} if cwd else {}), **more)
    cwd = str(Path(cwd or skillbook.home()).expanduser())
    return subprocess.run(wrap(argv, cwd=cwd), **{**more, "env": environment(dict(more.get("env") or os.environ))})


def outside(path):
    """Where a file a session names lies for the hub."""
    path = os.path.abspath(os.path.expanduser(str(path)))
    for each in OWN_TMP:
        if on() and (path == each or path.startswith(each + "/")):
            return str(own(each.strip("/").replace("/", "-"))) + path[len(each):]
    return path


def seen(real):
    """Whether a session can see what lies there. real: a path with every link followed, as the hub has it."""
    real = Path(real)

    def under(places):
        return any(real == place or place in real.parents for place in (Path(os.path.realpath(each)) for each in places))
    if under([own("tmp"), own("var-tmp"), skillbook.home(), *shown()]):
        return True
    return not under([*held(), *OWN_TMP, "/run", "/proc", "/dev"]) and not is_key(real)


def opened(path):
    """A file a session names, open to read. What it cannot see itself the hub does not open for it, wherever a link leads."""
    if not on():
        return open(os.path.expanduser(str(path)), "rb")
    handle = os.open(outside(path), os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode) or not seen(os.readlink(f"/proc/self/fd/{handle}")):
            raise Hidden(f"{path} is not for his shell")
        return os.fdopen(handle, "rb")
    except BaseException:
        os.close(handle)
        raise


def own_name(host):
    """Whether this name is the box the hub is on. ssh may know it by yet another one; then its agent does not sign."""
    if host.strip("[]").lower() in ("localhost", socket.gethostname().lower()):
        return True
    try:
        for family, kind, _, _, address in socket.getaddrinfo(host.strip("[]"), None, type=socket.SOCK_STREAM):
            with socket.socket(family, kind) as probe:
                try:
                    probe.bind((address[0], 0, *address[2:]))
                    return True
                except OSError:
                    continue
    except (OSError, ValueError):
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
    named = [re.match(r"(?:sftp|scp|rsync)://([^/:]+)", word) or re.match(rf"(\[[^\]]+\]|[^/:\s]+)(?:{ends})", word) for word in command.words[1:] if not word.startswith("-")]
    return [found.group(1) for found in named if found]


def refused(command):
    """What the brain hears about a command that cannot work from inside, or nothing. A hint and no wall."""
    try:
        read = shellread.read(command)
    except shellread.Unreadable:
        return None
    if any(each.root and not each.host for each in read):
        return ("refused: nothing runs as root from the shell you are in, not with his yes either. Give him the whole command in a code block, "
                "to run himself on this box. As root on another box it goes over ssh as before.")
    if any(own_name(host.rpartition("@")[2]) for each in read for host in reached(each)):
        return "refused: that is ssh into the box you are on, which leaves the shell you were given. Run it here without ssh; hub_look reads the hub's database."
    return None
