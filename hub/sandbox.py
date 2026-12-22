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
import json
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

from . import claudeauth, config, files, lockguard, session, settings, shelldoors, shellread, skillbook, transcripts
from .skillbook import HUB_ROOT

logger = logging.getLogger(__name__)

WAYS = ("on", "off")
SHOWN = ("hub", "venv", ".venv", "web", "docs", "README.md", "AGENTS.md", "requirements.txt")
WORDS = {"voices.json", "hearing.txt", "pronunciation.toml"}
HELD = (".gnupg", ".password-store", ".aws", ".kube", ".docker", ".netrc", ".pki", ".bash_history", ".zsh_history", ".config/himalaya", ".config/syncthing", ".local/state/syncthing",
        ".local/state/diablo-*", ".local/share/keyrings", ".t3/userdata", ".config/*secret*", ".local/share/*secret*", ".local/state/*secret*")
CLI_OWN = {".credentials.json", "projects", "sessions", "session-env", "shell-snapshots", "todos", "tasks", "file-history", "debug", "cache", "backups", "plans", "telemetry", "statsig", "state",
           "downloads", "history.jsonl", "paste-cache", "jobs", ".last-cleanup"}
GUARDED = {".obsidian", ".git"}
BARE = {"objects", "refs"}
DEEP, WALK_S = 4, 60
MOST, MOST_CHARS = 2000, 400_000
SOCKETS_MOST = 200
SIGNED = re.compile(r"sk-ant-[\w-]{8,500}")
LOGIN = ("accessToken", "refreshToken", "expiresAt", "refreshTokenExpiresAt")
LOGIN_BYTES, LOGIN_DAYS, LATEST = 100_000, 30, 10 ** 14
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
_walked = {"of": None, "found": [], "until": 0.0}
_kept = set()
_lock, _login = threading.Lock(), threading.RLock()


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


def usable(path):
    """A folder a session may write, open for the hub and the next session again when one shut it."""
    if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
        path.chmod(path.stat().st_mode | 0o700)
    return path


def own(*more):
    """The folder the hub keeps for its shells. Nobody else can read it."""
    path = (lockguard.STATE / "shell").joinpath(*more)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return usable(path)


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


def named():
    """The folders brain.writes names, as he wrote them."""
    return [path for path in (Path(each.strip()).expanduser() for each in str(settings.get("brain.writes") or "").split(",") if each.strip()) if path.is_absolute()]


def writable():
    """The folders of his a shell may change. One that lies in another counts only where that one really has it: a session could make
    a link there in its name."""
    home, all_named, found = Path.home().resolve(), named(), []
    for path in all_named:
        real = path.resolve()
        if path.is_dir() and real not in (home, *home.parents) and all(real == above.resolve() / path.relative_to(above) for above in all_named if above in path.parents):
            found.append(real)
    return found


def shown():
    """What is there again of the folders held() takes away, to be read."""
    found = [HUB_ROOT / name for name in SHOWN] + [files.root(), lockguard.STATE / lockguard.GUARD, *(folder(name) for name in sorted(WORDS))]
    (lockguard.STATE / lockguard.GUARD).mkdir(parents=True, exist_ok=True)
    return [path for path in found if path.exists()]


def runs_outside(places):
    """What lies in a folder a shell may write and yet runs outside it: the programs his ~/.local/bin points at, what a vault loads
    into Obsidian, and a repository's own folder, which names programs git runs. With each the folder it lies in."""
    key = tuple(map(str, places))
    if _walked["of"] != key or time.monotonic() > _walked["until"]:
        _walked.update(of=key, found=walked(places), until=time.monotonic() + WALK_S)
    found = list(_walked["found"])
    for link in (Path.home() / ".local" / "bin").glob("*"):
        real = Path(os.path.realpath(link))
        found += [(place, place / real.relative_to(place).parts[0]) for place in places if link.is_symlink() and place in real.parents]
    return list(dict.fromkeys(found))


def walked(places):
    """A folder that cannot be looked into, whose vault or repository is only a link, or with more of them than a command line can
    name is read only as a whole."""
    found, linked = {place: [] for place in places}, set()
    for place, here in found.items():
        for at, folders, names in os.walk(place, onerror=lambda error: here.append(Path(error.filename))):
            at = Path(at)
            guarded = GUARDED.intersection([*folders, *names])
            links = {Path(os.path.realpath(at / name)) for name in guarded if os.path.islink(at / name)}
            linked |= links
            if "HEAD" in names and BARE <= set(folders) or links or not os.access(at, os.X_OK):
                here.append(at)
                folders[:] = []
                continue
            here += [at / name for name in guarded]
            folders[:] = [] if len(at.relative_to(place).parts) >= DEEP else [name for name in folders if name not in GUARDED and name != "node_modules"]
    for place, here in found.items():
        here += [path for path in linked if os.path.exists(path) and place in (path, *path.parents)]
        mounted = {*here, *(place / above for path in here for above in path.relative_to(place).parents)}
        if len(mounted) > MOST // len(places) or sum(2 * len(os.fsencode(path)) + 20 for path in mounted) > MOST_CHARS // len(places):
            here[:] = [place]
        if place in here:
            logger.warning("%s is only read by his shell: it cannot be looked into, its own vault or repository is a link, or it holds too many to guard each", place)
    return [(place, path) for place, here in found.items() for path in here]


def guard_binds(places):
    """A folder that is mounted cannot be moved out of the way, so each one down to what is guarded is mounted on itself."""
    out, done = [], set()
    for place, path in sorted(runs_outside(places)):
        for above in reversed(path.relative_to(place).parents[:-1]):
            if place / above not in done:
                done.add(place / above)
                out += ["--bind-try", str(place / above), str(place / above)]
    for _, path in runs_outside(places):
        out += ["--ro-bind-try", str(path), str(path)]
    return out


def claude_dir():
    return Path(os.path.realpath(Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()))


def begin():
    """A folder for what the CLI of one session keeps, or None when it is not shut in. finish() takes it away."""
    if not on():
        return None
    for left in own("cli").iterdir():
        if left not in _kept and not (left.name.split("-")[0] != str(os.getpid()) and Path("/proc", left.name.split("-")[0]).exists()):
            finish(left)
    kept = own("cli") / f"{os.getpid()}-{uuid.uuid4().hex}"
    _kept.add(kept)
    kept.mkdir(mode=0o700)
    return kept


def finish(kept):
    if not kept or not kept.exists():
        _kept.discard(kept)
        return
    try:
        login(kept)
    finally:
        _kept.discard(kept)
        shutil.rmtree(kept, ignore_errors=True)
        if kept.exists():
            subprocess.run(["chmod", "-R", "u+rwx", str(kept)], capture_output=True, timeout=KEY_S)
            shutil.rmtree(kept, ignore_errors=True)


def claude_binds(kept):
    """The CLI has a new folder of its own in every session, with the login and the transcripts of the hub's sessions in it. The rest is
    what his other sessions on the box have, to be read: they run what stands there, so nothing of it changes and nothing is added."""
    place, talks = claude_dir(), transcripts.folder()
    if not place.is_dir():
        return []
    (kept / "claude").mkdir(exist_ok=True)
    login(kept)
    talks.mkdir(parents=True, exist_ok=True)
    usable(talks)
    out = ["--bind", str(kept / "claude"), str(place), "--bind", str(talks), str(place / "projects" / talks.name)]
    for path in sorted(place.iterdir()):
        if path.name not in CLI_OWN:
            out += ["--ro-bind-try", str(path), str(path)]
    said = place / ".claude.json" if os.environ.get("CLAUDE_CONFIG_DIR") else Path.home() / ".claude.json"
    if said.exists():
        put(kept / "claude.json", said.read_bytes())
        out += ["--bind-try", str(kept / "claude.json"), str(said)]
    return out


def signed_in(path):
    """What a file of the CLI says of its login, or nothing when it is none. A session can put anything in its place."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(handle, "rb") as held_there:
            data = held_there.read(LOGIN_BYTES) if stat.S_ISREG(os.fstat(handle).st_mode) else b""
        said = json.loads(data)
        return said if isinstance(said["claudeAiOauth"], dict) else {}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return {}


def until(said):
    """When a login ends."""
    ends = said.get("claudeAiOauth", {}).get("expiresAt")
    return ends if type(ends) is int and 0 < ends < LATEST else 0


def token_of(said):
    return str(said.get("claudeAiOauth", {}).get("accessToken") or "")


def login(*fresh):
    """Keeps the login of the CLI the same outside and in every session that runs, when one of them renews it. With a token of the
    hub's own (hub/claudeauth.py) a session needs none, so it has none. A renewal from inside counts when it is a later one of the same
    shape and he has not signed in anew, or out, since that session got its login. The rest of his file stays."""
    there, own_token = Path(os.path.realpath(claude_dir() / ".credentials.json")), claudeauth.token()
    with _login:
        for step in (() if own_token else (take_out,)) + (hand_in,):
            for kept in {*_kept, *fresh}:
                try:
                    step(kept, there, own_token)
                except OSError as error:
                    logger.warning("the login of the brain was not brought along: %s", type(error).__name__)


def take_out(kept, there, _):
    outer, inner = signed_in(there), signed_in(kept / "claude" / ".credentials.json")
    if token_of(outer) and token_of(outer) == given(kept) != token_of(inner) and until(inner) > until(outer) and renewed(inner["claudeAiOauth"], outer["claudeAiOauth"]):
        put(there, json.dumps({**outer, "claudeAiOauth": {**outer["claudeAiOauth"], **{name: inner["claudeAiOauth"][name] for name in LOGIN if name in inner["claudeAiOauth"]}}}).encode())


def given(kept):
    """The login a session was last given, by its token. It is beside what the session sees."""
    try:
        return (kept / "given").read_text()
    except OSError:
        return ""


def hand_in(kept, there, own_token):
    here, outer = kept / "claude" / ".credentials.json", {} if own_token else signed_in(there)
    if not here.parent.is_dir() or not own_token and not outer:
        return
    usable(here.parent)
    if not own_token and token_of(signed_in(here)) == given(kept) == token_of(outer):
        return
    if here.is_dir() and not here.is_symlink():
        shutil.rmtree(here)
    if own_token:
        here.unlink(missing_ok=True)
    else:
        put(kept / "given", token_of(outer).encode())
        put(here, json.dumps({"claudeAiOauth": outer["claudeAiOauth"]}).encode())


def renewed(said, before):
    """Whether a login a session left is one his account could have had next."""
    return said.get("accountUuid") == before.get("accountUuid") and type(said.get(LOGIN[3], 0)) is int and all(SIGNED.fullmatch(str(said.get(name))) for name in LOGIN[:2]) and \
        time.time() * 1000 < said["expiresAt"] < (time.time() + LOGIN_DAYS * 86400) * 1000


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
    fresh.touch(mode=0o600)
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
    """The sockets in his home that something outside listens on. With very many of them it is the folders they are in."""
    try:
        listed = Path("/proc/net/unix").read_text(errors="replace").splitlines()[1:]
    except OSError:
        return []
    home, found = f"{Path.home()}/", set()
    for line in listed:
        path = line.split(None, 7)[7:]
        if path and path[0].startswith(home) and Path(path[0]).is_socket():
            found.add(path[0])
    for most in ("parent", "top"):
        if len(found) > SOCKETS_MOST:
            found = {str(Path(path).parent) if most == "parent" else home + path[len(home):].split("/")[0] for path in found} - {str(Path.home())}
    return sorted(found)


def binds(mine=(), kept=None):
    """What bubblewrap lays over the box, in order: later ones lie on top. mine: files of the hub that are for this session.
    kept: the folder of begin() when the CLI runs in it."""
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
    if kept:
        out += claude_binds(kept)
    out += guard_binds(writes)
    for path in sockets():
        out += ["--tmpfs", path] if os.path.isdir(path) else ["--ro-bind-try", "/dev/null", path]
    for path in held():
        out += ["--tmpfs", str(path)] if path.is_dir() else ["--ro-bind-try", "/dev/null", str(path)]
    for path in (*shown(), *mine):
        out += ["--ro-bind-try", str(path), str(path)]
    work = usable(skillbook.home())
    (work / ".claude").mkdir(exist_ok=True)
    out += ["--bind", str(work), str(work), "--ro-bind", str(work / ".claude"), str(work / ".claude")]
    return [*out, *ssh_binds(), *doors(), "--perms", "0700", "--dir", str(runtime())]


def wrap(argv, mine=(), cwd=None, kept=None):
    """The command line of a session, shut in."""
    return [able(), "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-pid", "--unshare-ipc", "--proc", "/proc", *binds(mine, kept), "--chdir", str(cwd or skillbook.home()), "--die-with-parent", "--", *argv]


def environment(env):
    """The environment of a session, without what names a key or the hub's own files."""
    out = {name: value for name, value in env.items()
           if not LEFT.match(name) and (name.startswith(NEEDED) or name == session.ENV or not settings.secret(name))}
    return {**out, "XDG_RUNTIME_DIR": str(runtime()), **({"SSH_AUTH_SOCK": str(agent_at())} if _doors["agent"] else {})}


def shut_in(argv, env, *mine, kept=None):
    """A session's command line and environment. kept: the folder of begin(), for one that runs the CLI."""
    sweep()
    argv = wrap(argv, mine, kept=kept)
    return argv, environment(env)


def sweep():
    """Throws out what shells left in their /tmp days ago."""
    if time.monotonic() < _swept["next"]:
        return
    _swept["next"] = time.monotonic() + 3600
    until = time.time() - TMP_DAYS * 86400
    for name in ("tmp", "var-tmp"):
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
    if under(real, [own("tmp"), own("var-tmp"), skillbook.home(), *shown()]):
        return True
    return not under(real, [*held(), *OWN_TMP, "/run", "/proc", "/dev"]) and not is_key(real)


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


def under(real, places):
    return any(real == place or place in real.parents for place in (Path(os.path.realpath(each)) for each in places))


def placed(path):
    """A path whose first folders are his, with links in those followed and none further in, where a session can make them."""
    for each in (*sorted(named(), key=lambda each: len(each.parts)), Path.home()):
        if each == path or each in path.parents:
            return Path(os.path.realpath(each)) / path.relative_to(each)
    return path


def appended(path, text, first=""):
    """Adds to a file in a folder a session may write too. first: what a new file starts with. A link made inside leads it to no
    place the session could not change itself."""
    path = placed(Path(outside(path)))
    open_to = [*writable(), own("tmp"), own("var-tmp"), skillbook.home()]
    shared, guarded = on() and under(path, open_to), [each for _, each in runs_outside(writable())]

    def let(real):
        if shared and (not under(Path(real), open_to) or under(Path(real), guarded)):
            raise Hidden(f"{path} is not for his shell")

    let(os.path.realpath(next(above for above in path.parents if above.exists())))
    path.parent.mkdir(parents=True, exist_ok=True)
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        let(Path(os.readlink(f"/proc/self/fd/{folder}")) / path.name)
        with os.fdopen(os.open(path.name, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o644, dir_fd=folder), "r+b", buffering=0) as handle:
            size = os.fstat(handle.fileno()).st_size
            if size:
                handle.seek(size - 1)
            handle.write(((first if not size else "" if handle.read(1) == b"\n" else "\n") + text).encode())
    finally:
        os.close(folder)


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
