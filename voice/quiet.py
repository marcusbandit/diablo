"""The desk as the hub's proactive goals see it, and the two things they do there.

The hub runs this on the desktop box over ssh (hub/proactive.py), one command a call, and reads
the last JSON line it prints. Standard library only, so it runs on the system python.

    python3 -m voice.quiet probe        what the desk is doing right now
    python3 -m voice.quiet say TEXT     hand an offer to the ears, said aloud with the question window after it
    python3 -m voice.quiet tell TEXT    hand a line to the ears, said aloud with no window after it (new mail)
    python3 -m voice.quiet play         resume Spotify, starting it only when no Spotify is up

DIABLO_SAY_AS=milim (or diablo) in the environment speaks say and tell in that persona's voice.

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
             "brave", "vivaldi", "edge", "opera", "obs")
SPOTIFY = "spotify"
START_WAIT_S = 20
PLAYING_WAIT_S = 5


def run(argv, timeout=5):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def streams():
    """The PipeWire stream nodes as {"kind", "state", "app", "name"}, or None when pw-dump did not
    answer. kind is output or input; state is running only while sound actually flows, so a paused
    player or an open but silent browser tab is idle."""
    out = run(["pw-dump"], timeout=8)
    if out is None:
        return None
    try:
        objects = json.loads(out or "[]")
    except ValueError:
        return None
    found = []
    for obj in objects if isinstance(objects, list) else []:
        info = (obj.get("info") or {}) if isinstance(obj, dict) else {}
        props = info.get("props") or {}
        media = str(props.get("media.class") or "")
        if not media.startswith("Stream/") or "Internal" in media or "Audio" not in media:
            continue
        app = " ".join(str(props.get(key) or "") for key in (
            "application.name", "application.process.binary", "node.name", "application.id")).strip().lower()
        found.append({"kind": "output" if media.startswith("Stream/Output") else "input",
                      "state": str(info.get("state") or ""), "app": app,
                      "name": str(props.get("application.name") or "") or (app.split(" ")[0] if app else "")})
    return found


def own(name):
    return any(name.startswith(word) or f" {word}" in name for word in OWN)


def sound(nodes):
    """The apps playing into a speaker right now: every output stream that is running and is not
    Diablo's own voice or chimes. None when the streams could not be read."""
    if nodes is None:
        return None
    out = []
    for node in nodes:
        if node["kind"] != "output" or node["state"] != "running" or not node["app"] or own(node["app"]):
            continue
        if node["name"] and node["name"].lower() not in {name.lower() for name in out}:
            out.append(node["name"])
    return out


def call(nodes):
    """The app holding a live microphone for a call, a meeting or a recording, or None. The ears' own
    capture and banditshell's meters are not calls."""
    for node in nodes or []:
        if node["kind"] != "input" or node["state"] != "running" or not node["app"] or own(node["app"]):
            continue
        if any(app in node["app"] for app in CALL_APPS):
            return node["name"] or "a call"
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


def spotify_running():
    """Whether Spotify is already up: a spotify process, or a window Hyprland names Spotify. The
    process covers a blind Hyprland and a window still mapping with an empty class."""
    if run(["pgrep", "-x", SPOTIFY]):
        return True
    out = hypr("-j", "clients")
    try:
        clients = json.loads(out) if out else []
    except ValueError:
        clients = []
    return isinstance(clients, list) and any(
        isinstance(c, dict) and SPOTIFY in (str(c.get("class") or "").lower(), str(c.get("initialClass") or "").lower())
        for c in clients)


def window():
    """(focused window key, fullscreen) from Hyprland, (None, None) when it did not answer. The key is
    the window's address and class, never its title, which many apps change on their own."""
    out = hypr("-j", "activewindow")
    try:
        found = json.loads(out) if out else None
    except ValueError:
        found = None
    if not isinstance(found, dict):
        return None, None
    key = f"{found.get('address') or ''} {found.get('class') or ''}".strip()
    return key, fullscreen(found)


def fullscreen(found):
    """Real fullscreen, never maximized: Hyprland's fullscreen is a mode number where 1 is maximized
    and 2 or more is fullscreen; older versions give a bool with fullscreenMode 1 for maximized."""
    value = found.get("fullscreen")
    if isinstance(value, bool):
        return value and found.get("fullscreenMode", 0) == 0
    try:
        return int(value or 0) >= 2
    except (TypeError, ValueError):
        return False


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
    key, full = window()
    nodes = streams()
    playing = sound(nodes)
    status = players()
    if playing is not None and status:
        known = {name.lower() for name in playing}
        playing += [name for name, state in status.items() if state == "Playing" and name.lower() not in known]
    return {"cursor": hypr("cursorpos"), "window": key, "fullscreen": full, "sound": playing,
            "call": call(nodes), "dictating": dictating(), "ears": ears()}


def say(text, opener=urllib.request.urlopen, ask=True):
    """Hands the offer to the ears, which say it once he is quiet and then listen for his answer. With ask
    false the line is only said, and the ears wait for his name again after it."""
    body = {"text": text, "ask": bool(ask)}
    persona = os.environ.get("DIABLO_SAY_AS", "").strip().lower()
    if persona:
        body["persona"] = persona
    body = json.dumps(body).encode()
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
        return {"ok": False, "why": str(found.get("why") or found.get("error") or f"the ears said {error.code}")}
    except (OSError, ValueError) as error:
        return {"ok": False, "why": f"the ears did not answer: {error}"}
    return {"ok": bool(found.get("ok")), "why": str(found.get("why") or found.get("error") or "")}


def play(wait_s=START_WAIT_S, sleep=time.sleep, clock=time.monotonic):
    """Resumes Spotify where he left it. Not running at all: start it. Either way, wait for its
    player before pressing play. A Spotify that is already up is never launched again: the second
    launch raises its window, and Hyprland's focus_on_activate pulls special:music over his work."""
    found = players() or {}
    how = "resumed"
    if SPOTIFY not in found:
        if not spotify_running():
            if run(["hyprctl", "-i", "0", "dispatch", "exec", SPOTIFY]) is None:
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
    until = clock() + PLAYING_WAIT_S
    while (run(["playerctl", "-p", SPOTIFY, "status"]) or "").strip() != "Playing":
        if clock() >= until:
            return {"ok": False, "why": "Spotify has nothing to play"}
        sleep(0.5)
    return {"ok": True, "how": how}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv else ""
    if verb == "probe":
        out = probe()
    elif verb == "say" and len(argv) > 1:
        out = say(" ".join(argv[1:]))
    elif verb == "tell" and len(argv) > 1:
        out = say(" ".join(argv[1:]), ask=False)
    elif verb == "play":
        out = play()
    else:
        print("usage: python3 -m voice.quiet probe | say TEXT | tell TEXT | play", file=sys.stderr)
        return 2
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
