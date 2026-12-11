"""Clips that are not his voice: waiting for ones played beside the ears, and loading ones handed to
the ears so they play in line with his replies.

A sound Diablo starts on the desk is his, and he never talks over it. On 2026-12-11 he played voice
samples with `nohup pw-play` over ssh, ended his turn, and the reply came out on top of the third
clip. Two things stop that:

- Every line the Speaker says, the instant acknowledgement included, first waits while a clip
  player runs outside the ears' own process tree (wait_quiet): pw-play, pw-cat, paplay, aplay or
  ffplay, mpv playing sound only with no terminal of its own, or a shell whose command plays them
  in turn, started in the last MAX_AGE_S. It waits for them to finish and then a short settle, so
  the gap between two clips of a loop does not let the reply in, for at most WAIT_CAP_S. A player
  waited out to the cap, and everything its shell starts after, is not waited for again. Spotify, a
  browser, music he plays with mpv in a terminal and an mpv playing a video are never waited for;
  the duck turns those down.
- The proper path queues clips through the Speaker itself (POST /v1/ears/clip, `voice.quiet clip`,
  the hub's play_at_desk tool), so clips and replies take turns by design.

The ears' own chimes and recordings are children of the ears and never count.
"""

import io
import logging
import os
import re
import subprocess
import time
import wave
from pathlib import Path

log = logging.getLogger("diablo.clips")

WAIT_CAP_S = 180.0
SETTLE_S = 1.2
POLL_S = 0.1
MAX_AGE_S = 600.0
PLAYERS = {"pw-play", "pw-cat", "paplay", "aplay", "ffplay"}
SHELLS = {"sh", "bash", "zsh", "dash", "fish"}
AUDIO = (".wav", ".mp3", ".ogg", ".oga", ".opus", ".flac", ".m4a", ".aac")
NO_VIDEO = {"--no-video", "--vid=no", "--video=no", "--no-vid", "--vo=null"}
PLAYS = re.compile(r"(?<![\w-])(?:pw-play|pw-cat|paplay|aplay|ffplay)(?![\w-])")
INBOX = Path.home() / ".cache/diablo/clips"
MAX_BYTES = 100 * 1024 * 1024

_ignored = set()


def _read(path):
    try:
        return path.read_bytes()
    except OSError:
        return None


def _uptime(root=Path("/proc")):
    try:
        return float((root / "uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def processes(root=Path("/proc")):
    """{pid: (name, argv, parent pid, seconds running or None, controlling tty)} for every process
    that could be read. argv is read only for the names that can be a clip player."""
    found = {}
    uptime = _uptime(root)
    tick = os.sysconf("SC_CLK_TCK")
    try:
        entries = list(root.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        stat = _read(entry / "stat")
        if not stat:
            continue
        try:
            head, tail = stat.decode(errors="replace").rsplit(")", 1)
            name = head.split("(", 1)[1]
            fields = tail.split()
            parent, tty, started = int(fields[1]), int(fields[4]), int(fields[19])
        except (IndexError, ValueError):
            continue
        age = uptime - started / tick if uptime is not None else None
        argv = None
        if name in PLAYERS or name in SHELLS or name == "mpv":
            raw = _read(entry / "cmdline") or b""
            argv = [part.decode(errors="replace") for part in raw.split(b"\0") if part]
        found[int(entry.name)] = (name, argv or [], parent, age, tty, started)
    return found


def _fields(entry):
    name, argv, parent, *rest = entry
    age = rest[0] if len(rest) > 0 else None
    tty = rest[1] if len(rest) > 1 else 0
    started = rest[2] if len(rest) > 2 else None
    return name, argv, parent, age, tty, started


def _key(pid, table):
    return pid, _fields(table[pid])[5] if pid in table else None


def _ancestry(pid, table):
    seen = []
    while pid and pid not in seen:
        seen.append(pid)
        pid = _fields(table[pid])[2] if pid in table else 0
    return seen


def _audio_only(argv):
    if any(arg in NO_VIDEO for arg in argv[1:]):
        return True
    files = [arg for arg in argv[1:] if not arg.startswith("-")]
    return bool(files) and all(arg.lower().endswith(AUDIO) for arg in files)


def _is_his_voice(argv):
    return any("application.name" in arg and "diablo" in arg.lower() for arg in argv)


def kind(name, argv, tty=0):
    """What a process is as a clip: "player", "mpv", "sequence", or None when it is not one. An mpv
    counts only with no terminal of its own, as a sample started over ssh runs, never one he
    started to listen to music."""
    if name in PLAYERS:
        return None if _is_his_voice(argv) else "player"
    if name == "mpv":
        return "mpv" if tty == 0 and _audio_only(argv) else None
    if name in SHELLS and "-c" in argv[1:]:
        command = " ".join(argv[argv.index("-c") + 1:])
        return "sequence" if PLAYS.search(command) else None
    return None


def playing(own=None, table=None):
    """[((pid, start), what)] for the clip players started in the last MAX_AGE_S outside the ears'
    own process tree, leaving out any whose player or parent was waited out to the cap before."""
    own = os.getpid() if own is None else own
    table = processes() if table is None else table
    out = []
    for pid, entry in table.items():
        name, argv, _parent, age, tty, _started = _fields(entry)
        what = kind(name, argv, tty)
        if what is None or (age is not None and age > MAX_AGE_S):
            continue
        line = _ancestry(pid, table)
        if own in line or any(_key(p, table) in _ignored for p in line):
            continue
        out.append((_key(pid, table), f"{what} {' '.join(argv)[:120] or name}"))
    return out


def wait_quiet(scan=None, cap_s=WAIT_CAP_S, settle_s=SETTLE_S, clock=time.monotonic, sleep=time.sleep, stop=None):
    """Blocks while a clip plays beside the ears, then for settle_s of quiet, at most cap_s. stop()
    true ends it at once. Returns the seconds waited, 0.0 at once when nothing plays."""
    scan = scan or playing
    found = scan()
    if not found:
        return 0.0
    start = clock()
    log.info("waiting for a clip to finish before speaking: %s", "; ".join(what for _, what in found))
    quiet_since = None
    while True:
        if clock() - start >= cap_s:
            _ignored.update(key for key, _ in found)
            log.warning("a clip still played after %.0f s; speaking anyway and no longer waiting for it", cap_s)
            break
        if stop is not None and stop():
            break
        sleep(POLL_S)
        now_found = scan()
        if now_found:
            found, quiet_since = now_found, None
            continue
        if quiet_since is None:
            quiet_since = clock()
        elif clock() - quiet_since >= settle_s:
            break
    waited = clock() - start
    log.info("the clip is over after %.1f s, speaking now", waited)
    return waited


def load(path, run=subprocess.run):
    """16 bit WAV bytes for a clip file: a 16 bit WAV as it is, anything else through ffmpeg. Raises
    ValueError with the reason."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise ValueError(f"no file {path}")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path.name} is over {MAX_BYTES // (1024 * 1024)} MB")
    data = path.read_bytes()
    try:
        with wave.open(io.BytesIO(data)) as handle:
            if handle.getsampwidth() == 2 and handle.getnframes() > 0:
                return data
    except (wave.Error, EOFError):
        pass
    try:
        done = run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-ac", "1", "-ar", "44100",
                    "-sample_fmt", "s16", "-f", "wav", "-"], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"could not read {path.name}: {error}") from error
    if done.returncode != 0 or not done.stdout:
        raise ValueError(f"could not read {path.name}: {(done.stderr or b'').decode(errors='replace').strip()[-160:]}")
    return done.stdout


def drop_inbox(paths, inbox=None):
    """drop_if_inbox for each path, never raising."""
    for path in paths:
        try:
            drop_if_inbox(path, inbox)
        except (OSError, ValueError):
            pass


def drop_if_inbox(path, inbox=None):
    """Removes a clip once it is loaded, when the hub copied it into the inbox for this one play."""
    inbox = (inbox or INBOX).resolve()
    path = Path(path).expanduser().resolve()
    if inbox in path.parents:
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass
