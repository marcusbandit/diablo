"""The game in front of a set card: finding it, freezing it while the card is up, and waking it again.

A game is only known by how it was started. Steam runs every game under `reaper SteamLaunch
AppId=...`, and the game itself is whatever in that tree runs from the game's own install folder:
the window, a watcher, a local server for the single-player world. Minecraft from Prism and wine
games from Heroic or Lutris carry their launcher's mark in the environment. Nothing else counts as
a game, so Steam, launchers, wrappers, browsers and the compositor are never touched.

Freezing is SIGSTOP on those processes, SIGCONT to wake them. A pause key would mean guessing which
key this game uses and whether its menu is open already, with no way to see if it worked. A game
with any socket that reaches past this machine is left running, and so is one that can't be read.

The client and its own local server each drop the other after a few silent seconds, and frozen time
counts. So the window stops a moment before the rest and wakes a moment before the rest: each side
then finds fresh data from the other waiting when it looks at the clock.

A guard process does the freezing and holds it only as long as its stdin stays open. The daemon
crashing, being killed or restarted closes it, and the game wakes. What is frozen is on disk too,
for `pushup thaw`, which systemd runs after the service stops for any reason at all.
"""

import ipaddress
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

PROC = Path("/proc")
FROZEN = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "pushup" / "frozen.json"
GAP_S = 0.3
SETTLE_S = 2.0
WEB_WAIT_S = 0.5
MARKS = ("INST_ID", "HEROIC_APP_NAME", "LUTRIS_GAME_UUID")
STEAM_PORTS = (27036,)
ANTI_CHEAT = ("easyanticheat", "battleye", "beservice", "beclient", "start_protected_game", "equ8", "punkbuster")
ANTI_CHEAT_DEPTH = 3
ESTABLISHED, CLOSE_WAIT, LISTEN = 0x01, 0x08, 0x0A


def read(pid, name):
    try:
        return (PROC / str(pid) / name).read_bytes()
    except OSError:
        return b""


def argv(pid):
    return [a.decode(errors="replace") for a in read(pid, "cmdline").split(b"\0") if a]


def environ(pid):
    pairs = (e.decode(errors="replace").partition("=") for e in read(pid, "environ").split(b"\0") if e)
    return {k: v for k, _, v in pairs}


def exe(pid):
    try:
        return os.readlink(PROC / str(pid) / "exe").removesuffix(" (deleted)")
    except OSError:
        return ""


def stat(pid):
    """(state, parent, start time) of a process, None once it is gone."""
    try:
        fields = read(pid, "stat").decode(errors="replace").rsplit(")", 1)[1].split()
        return fields[0], int(fields[1]), int(fields[19])
    except (IndexError, ValueError):
        return None


def parents():
    found = ((int(p.name), stat(p.name)) for p in PROC.iterdir() if p.name.isdigit())
    return {pid: s[1] for pid, s in found if s}


def below(root, ups):
    """Every process under root, root left out."""
    kids = {}
    for pid, up in ups.items():
        kids.setdefault(up, []).append(pid)
    out, todo = set(), [root]
    while todo:
        for kid in kids.get(todo.pop(), ()):
            if kid not in out:
                out.add(kid)
                todo.append(kid)
    return out


def steam_reaper(pid, ups):
    seen = set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        words = argv(pid)
        if words and Path(words[0]).name == "reaper" and words[1:2] == ["SteamLaunch"]:
            return pid
        pid = ups.get(pid, 0)
    return None


def program(pid):
    """The program a process runs, the .exe itself under wine."""
    path = exe(pid)
    if "wine" in Path(path).name.lower():
        return (argv(pid) or [""])[0].replace("\\", "/")
    return path


def is_wine(pid):
    return "wine" in Path(exe(pid)).name.lower()


def runs_from(pid, folder):
    path = program(pid)
    if not path or not folder or "launcher" in Path(path).name.lower():
        return False
    if re.match(r"^[a-zA-Z]:/", path):
        return f"/common/{Path(folder).name}/".lower() in path.lower()
    return path.startswith(folder.rstrip("/") + "/")


class Game:
    """pid is the window's process, pids the whole game, around everything its launcher started."""

    def __init__(self, name, pid, pids=(), around=(), folder="", app="", steam=False):
        self.name, self.pid, self.folder, self.app, self.steam = name, pid, folder, app, steam
        self.pids, self.around = set(pids), set(around) | set(pids)


def find(window):
    """The game behind a Hyprland window, or None when the window is not a game."""
    pid = window.get("pid") or 0
    if pid <= 1 or not stat(pid):
        return None
    ups = parents()
    env = environ(pid)
    title = str(window.get("title") or window.get("class") or "").strip()
    reaper = steam_reaper(pid, ups)
    if reaper:
        around = below(reaper, ups)
        folder = env.get("STEAM_COMPAT_INSTALL_PATH", "")
        app = next((w.split("=", 1)[1] for w in argv(reaper) if w.startswith("AppId=")), "")
        pids = {p for p in around if runs_from(p, folder)}
        if pid in pids:
            return Game(Path(folder).name, pid, pids, around, folder, app, True)
        if "launcher" in Path(program(pid)).name.lower() or (folder and not is_wine(pid)):
            return None
        return Game(title or "The game", pid, (), around, folder, app, True)
    mark = next((m for m in MARKS if env.get(m)), None)
    if not mark or "launcher" in Path(program(pid)).name.lower():
        return None
    if not (is_wine(pid) or (mark == "INST_ID" and Path(exe(pid)).name.startswith("java"))):
        return None
    around = {p for p in ups if environ(p).get(mark) == env[mark]}
    if mark == "INST_ID":
        return Game("Minecraft", pid, {pid}, around)
    try:
        folder = os.readlink(PROC / str(pid) / "cwd")  # neither launcher says where the game is installed
    except OSError:
        folder = "unknown"
    return Game(title or "The game", pid, {pid}, around, folder)


def address(text):
    """/proc/net's hex address as (ip, port)."""
    raw, port = text.split(":")
    words = [bytes.fromhex(raw[i:i + 8])[::-1] for i in range(0, len(raw), 8)]
    ip = ipaddress.ip_address(b"".join(words))
    return getattr(ip, "ipv4_mapped", None) or ip, int(port, 16)


def net(pid):
    """Every TCP and UDP socket in a process's network, by inode: (kind, local, remote, state).
    Raises OSError when they can't be read; only IPv6 may be missing, on a machine without it."""
    rows = {}
    for table in ("tcp", "tcp6", "udp", "udp6"):
        try:
            text = (PROC / str(pid) / "net" / table).read_text()
        except FileNotFoundError:
            if table.endswith("6"):
                continue
            raise
        for line in text.splitlines()[1:]:
            f = line.split()
            rows[int(f[9])] = (table[:3], address(f[1]), address(f[2]), int(f[3], 16))
    rows.pop(0, None)
    return rows


def nets(pids):
    """net() for every network these processes are in. Most share one; a sandboxed helper has its own."""
    seen = {os.readlink(PROC / str(pid) / "ns/net"): pid for pid in pids}
    rows = {}
    for pid in seen.values():
        rows.update(net(pid))
    return rows


def sockets(pid):
    """The inodes of a process's open sockets. Raises OSError when they can't all be read."""
    out = set()
    for fd in os.scandir(PROC / str(pid) / "fd"):
        try:
            found = re.match(r"socket:\[(\d+)\]", os.readlink(fd.path))
        except FileNotFoundError:
            continue
        if found:
            out.add(int(found[1]))
    return out


def reaches_out(row):
    """A socket that has, or takes, traffic from another machine."""
    kind, local, remote, state = row
    if kind == "tcp":
        if state == CLOSE_WAIT:
            return False
        return not (local if state == LISTEN else remote)[0].is_loopback
    if remote[1]:
        return not remote[0].is_loopback
    return not local[0].is_loopback


def steam_relays():
    """Older games play online through Steam itself, so its own UDP sockets count against a game."""
    for p in PROC.iterdir():
        if p.name.isdigit() and read(p.name, "comm").strip() == b"steam":
            try:
                mine, rows = sockets(p.name), net(p.name)
            except OSError:
                return True
            if any(rows[i][0] == "udp" and reaches_out(rows[i]) and rows[i][1][1] not in STEAM_PORTS for i in mine & rows.keys()):
                return True
    return False


def guarded(folder):
    """Anti-cheat in the game's folder or a few levels down: a game made to be played online.
    Raises OSError when the folder can't be read."""
    if not folder:
        return False
    todo = [(folder, 0)]
    while todo:
        here, depth = todo.pop()
        with os.scandir(here) as files:
            for f in files:
                if f.name.lower().startswith(ANTI_CHEAT):
                    return True
                if depth < ANTI_CHEAT_DEPTH and f.is_dir(follow_symlinks=False):
                    todo.append((f.path, depth + 1))
    return False


def judge(game, never=()):
    """("solo", "") when it is safe to freeze, else ("online" or "unsure", why)."""
    names = {str(n).strip().lower() for n in never}
    if game.name.lower() in names or (game.app and game.app in names):
        return "unsure", "you said never to pause it"
    if not game.pids or game.pid not in game.pids:
        return "unsure", "its processes could not be told apart from its launcher's"
    for again in (True, True, True, False):
        try:
            alive = [pid for pid in game.around if (stat(pid) or "X")[0] not in "ZX"]
            rows = nets(alive)
            held = {pid: sockets(pid) & rows.keys() for pid in alive}
        except (OSError, ValueError, IndexError):
            return "unsure", "its connections could not be read"
        out = [rows[i] for inodes in held.values() for i in inodes if reaches_out(rows[i])]
        if not out:
            break
        # Single-player games send a usage report now and then: one web request, gone in a moment.
        if not again or any(kind != "tcp" or remote[1] != 443 for kind, _, remote, _ in out):
            return "online", "it has a connection to another machine"
        time.sleep(WEB_WAIT_S)
    if game.steam and steam_relays():
        return "online", "Steam is relaying traffic"
    try:
        if guarded(game.folder) or any(Path(program(pid)).name.lower().startswith(ANTI_CHEAT) for pid in alive):
            return "online", "it ships with anti-cheat"
    except OSError:
        return "unsure", "its folder could not be read"
    mine = set().union(*(held.get(pid, set()) for pid in game.pids))
    ends = {(rows[i][2], rows[i][1]) for i in mine if rows[i][0] == "tcp" and rows[i][3] == ESTABLISHED}
    for pid, inodes in held.items():
        if pid not in game.pids and any((rows[i][1], rows[i][2]) in ends for i in inodes - mine):
            return "unsure", "it talks to a local process that is not part of the game"
    return "solo", ""


def send(entry, sig):
    """Signal one process, only while it is still the one that was written down."""
    pid, start = entry
    now = stat(pid)
    if now and now[2] == start:
        try:
            os.kill(pid, sig)
        except OSError:
            pass


def settle(entries):
    """Waits until each has stopped: a stop signal only counts once the process gets a turn, late on a busy box."""
    ends = time.monotonic() + SETTLE_S
    while time.monotonic() < ends and any(now and now[2] == start and now[0] not in "TtZX" for now, start in ((stat(pid), start) for pid, start in entries)):
        time.sleep(0.005)


def thaw():
    """Wake whatever is written down as frozen. Safe to call at any time, any number of times."""
    try:
        groups = json.loads(FROZEN.read_text())
        groups = [[(int(pid), int(start)) for pid, start in group] for group in groups]
    except (OSError, ValueError, TypeError):
        return False
    for i, group in enumerate(groups):
        if i and group:
            time.sleep(GAP_S)
        for entry in group:
            send(entry, signal.SIGCONT)
    FROZEN.unlink(missing_ok=True)
    return True


def guard(window, pids):
    """Freeze the game and hold it until stdin closes or a signal says stop, then wake it."""
    inbox, outbox = socket.socketpair()
    outbox.setblocking(False)
    signal.set_wakeup_fd(outbox.fileno())
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: None)
    thaw()
    found = {pid: stat(pid) for pid in (window, *pids)}
    if any(s is None or s[0] in "TtZX" for s in found.values()):
        print("gone", flush=True)
        return
    first = [(window, found[window][2])]
    rest = [(pid, s[2]) for pid, s in found.items() if pid != window]
    FROZEN.parent.mkdir(parents=True, exist_ok=True)
    tmp = FROZEN.with_name(f".{FROZEN.name}.{os.getpid()}")
    tmp.write_text(json.dumps([first, rest]))
    tmp.replace(FROZEN)
    try:
        send(first[0], signal.SIGSTOP)
        if rest:
            time.sleep(GAP_S)
        for entry in rest:
            send(entry, signal.SIGSTOP)
        settle([*first, *rest])
        print("frozen", flush=True)
        select.select([sys.stdin, inbox], [], [])
    finally:
        thaw()


class Hold:
    """One frozen game. It stays frozen until release(), or until this process is gone."""

    def __init__(self, proc):
        self.proc = proc

    def release(self):
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        thaw()
        proc.stdout.close()


def freeze(game):
    """Freeze a game that judge() called solo. None when it didn't take."""
    others = sorted(game.pids - {game.pid})
    try:
        proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "guard", str(game.pid), *map(str, others)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, start_new_session=True)
    except OSError:
        return None
    hold = Hold(proc)
    said = proc.stdout.readline().strip() if select.select([proc.stdout], [], [], 5)[0] else ""
    if said != "frozen":
        hold.release()
        return None
    return hold


if __name__ == "__main__":
    if sys.argv[1:2] == ["guard"]:
        guard(int(sys.argv[2]), [int(p) for p in sys.argv[3:]])
