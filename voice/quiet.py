"""The desk as the hub's proactive goals see it, and the two things they do there.

The hub runs this on the desktop box over ssh (hub/proactive.py), one command a call, and reads
the last JSON line it prints. Standard library only, so it runs on the system python.

    python3 -m voice.quiet probe        what the desk is doing right now
    python3 -m voice.quiet say TEXT     hand an offer to the ears, said aloud with the question window after it
    python3 -m voice.quiet play         resume Spotify, starting it first when it is not running

probe prints {"cursor", "window", "fullscreen", "sound", "call", "dictating", "ears"}: the pointer
and the focused window, which the hub compares between polls to tell he is at the desk; the apps
playing sound right now; the app holding a microphone for a call; whether gvoice is recording;
and the ears' own state. A part that could not be read is null, never a guess.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

STATE = Path.home() / ".local/state/diablo"
EARS_STATE = STATE / "ears.json"
EARS_URL = "http://127.0.0.1:8758"
EARS_STALE_S = 15 * 60
GVOICE_STALE_S = 600
OWN = ("diablo", "pw-play", "pw-cat", "paplay", "speech-dispatcher")
CALL_APPS = ("discord", "vesktop", "legcord", "armcord", "webcord", "equibop", "dissent", "zoom", "teams", "slack",
             "signal", "telegram", "skype", "whatsapp", "element", "jitsi", "mumble", "zen", "firefox", "chrom",
             "brave", "vivaldi", "edge", "opera")
SPOTIFY = "spotify"
START_WAIT_S = 20


def run(argv, timeout=5):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def pactl(kind):
    out = run(["pactl", "-f", "json", "list", kind])
    if out is None:
        return None
    try:
        rows = json.loads(out or "[]")
    except ValueError:
        return None
    return rows if isinstance(rows, list) else None


def app_of(row):
    props = row.get("properties") or {}
    return " ".join(str(props.get(key) or "") for key in (
        "application.name", "application.process.binary", "node.name", "application.id")).strip().lower()


def own(name):
    return any(name.startswith(word) or f" {word}" in name for word in OWN)


def sound(rows):
    """The apps playing into a speaker right now: every stream that is not paused (corked) and is not
    Diablo's own voice or chimes. None when pactl did not answer."""
    if rows is None:
        return None
    out = []
    for row in rows:
        name = app_of(row)
        if row.get("corked") or not name or own(name):
            continue
        label = str((row.get("properties") or {}).get("application.name") or name.split()[0])
        if label not in out:
            out.append(label)
    return out


def call(rows):
    """The app holding a live microphone stream for a call or a meeting, or None. The ears' own capture
    and banditshell's meters are not calls."""
    for row in rows or []:
        name = app_of(row)
        if row.get("corked") or not name or own(name):
            continue
        if any(app in name for app in CALL_APPS):
            return str((row.get("properties") or {}).get("application.name") or name.split()[0])
    return None


def players():
    """{player: status} from playerctl, or None when it did not answer."""
    out = run(["playerctl", "-a", "metadata", "--format", "{{playerName}}|{{status}}"])
    if out is None:
        return None
    found = {}
    for line in out.splitlines():
        name, _, status = line.partition("|")
        if name.strip():
            found[name.strip()] = status.strip()
    return found


def hypr(*args):
    out = run(["hyprctl", "-i", "0", *args])
    return out.strip() if out else None


def window():
    """(focused window key, fullscreen) from Hyprland, (None, None) when it did not answer."""
    out = hypr("-j", "activewindow")
    try:
        found = json.loads(out) if out else None
    except ValueError:
        found = None
    if not isinstance(found, dict):
        return None, None
    key = f"{found.get('address') or ''} {found.get('title') or ''}".strip()
    return key, bool(found.get("fullscreen"))


def proc_age(proc):
    ticks = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[19])
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    return uptime - ticks / os.sysconf("SC_CLK_TCK")


def dictating(proc_root=Path("/proc")):
    """gvoice records with a pw-record child of voice-daemon, alive only while the key is held."""
    for proc in proc_root.iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if (proc / "comm").read_text().strip() != "pw-record":
                continue
            ppid = next(line.split()[1] for line in (proc / "status").read_text().splitlines()
                        if line.startswith("PPid:"))
            parent = (proc_root / ppid / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            if "voice-daemon" in parent and proc_age(proc) < GVOICE_STALE_S:
                return True
        except (OSError, StopIteration, IndexError, ValueError):
            continue
    return False


def ears(now=None, path=EARS_STATE):
    """The ears' state from the file they write on every change. A busy state left that long is a
    crashed ears; asleep stays true however old it is."""
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    now = time.time() if now is None else now
    state = "dictation" if found.get("dictation") else str(found.get("state") or "") or None
    if state not in ("asleep", "off") and now - float(found.get("at") or 0) > EARS_STALE_S:
        return None
    return state


def probe():
    key, fullscreen = window()
    playing = sound(pactl("sink-inputs"))
    status = players()
    if playing is not None and status:
        known = {name.lower() for name in playing}
        playing += [name for name, state in status.items() if state == "Playing" and name.lower() not in known]
    return {"cursor": hypr("cursorpos"), "window": key, "fullscreen": fullscreen, "sound": playing,
            "call": call(pactl("source-outputs")), "dictating": dictating(), "ears": ears()}


def say(text, opener=urllib.request.urlopen):
    """Hands the offer to the ears, which say it once he is quiet and then listen for his answer."""
    body = json.dumps({"text": text}).encode()
    request = urllib.request.Request(f"{EARS_URL}/v1/ears/say", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "X-Diablo-Ears": "1"})
    try:
        with opener(request, timeout=5) as reply:
            found = json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            found = json.loads(error.read() or b"{}")
        except ValueError:
            found = {}
        return {"ok": False, "why": str(found.get("error") or f"the ears said {error.code}")}
    except (OSError, ValueError) as error:
        return {"ok": False, "why": f"the ears did not answer: {error}"}
    return {"ok": bool(found.get("ok")), "why": str(found.get("why") or found.get("error") or "")}


def play(wait_s=START_WAIT_S, sleep=time.sleep, clock=time.monotonic):
    """Resumes Spotify where he left it. Not running: start it, wait for its player, then play."""
    found = players() or {}
    how = "resumed"
    if SPOTIFY not in found:
        if hypr("dispatch", "exec", SPOTIFY) is None:
            try:
                subprocess.Popen([SPOTIFY], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as error:
                return {"ok": False, "why": f"could not start Spotify: {error}"}
        how = "started"
        until = clock() + wait_s
        while SPOTIFY not in (players() or {}):
            if clock() >= until:
                return {"ok": False, "why": "Spotify did not come up"}
            sleep(0.5)
        sleep(1.0)
    if run(["playerctl", "-p", SPOTIFY, "play"]) is None:
        return {"ok": False, "why": "Spotify would not play"}
    return {"ok": True, "how": how}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv else ""
    if verb == "probe":
        out = probe()
    elif verb == "say" and len(argv) > 1:
        out = say(" ".join(argv[1:]))
    elif verb == "play":
        out = play()
    else:
        print("usage: python3 -m voice.quiet probe | say TEXT | play", file=sys.stderr)
        return 2
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
