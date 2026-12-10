"""Phone calls through the desk: the phone is paired as a Bluetooth hands-free link, PipeWire's
native backend runs the call, and this file reads and drives it over its D-Bus service,
org.pipewire.Telephony on the session bus.

    call.py watch          one JSON line per change: {"call": null} or {"call": {...}}
    call.py status         the call now, one JSON line
    call.py answer         take the ringing call
    call.py decline        turn the ringing call down
    call.py hangup         end the call
    call.py mute [on|off|toggle]
    call.py dial NUMBER

A call is {state, name, number, since, muted}: state is incoming, dialing, alerting, active, held
or waiting; since is when it was answered, in epoch seconds, 0 before that. Muted means the desk
microphone does not reach the phone: the hands-free sink that carries it to the phone is muted,
so the microphone keeps working for everything else.

watch also keeps ~/.local/state/diablo/call.json, so the ears and the hub can read the call
without asking the bus. Each verb prints {"ok": true, ...} or {"ok": false, "error": "..."}.

Standard library only: the system python runs it, no venv.
"""

import json
import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path

SERVICE = "org.pipewire.Telephony"
ROOT = "/org/pipewire/Telephony"
CALL = "org.pipewire.Telephony.Call1"
GATEWAY = "org.pipewire.Telephony.AudioGateway1"
RINGING = ("incoming", "waiting")
LIVE = ("active", "held")
ORDER = ("incoming", "waiting", "active", "dialing", "alerting", "held")
SCO_CODECS = ("msbc", "cvsd", "lc3_swb", "lc3-swb")
NUMBER = re.compile(r"^\+?[0-9*#]{1,32}$")


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "diablo"


def run(argv: list[str], timeout: float = 5) -> str:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(str(e)) from e
    if done.returncode != 0:
        raise RuntimeError((done.stderr or done.stdout).strip() or f"{argv[0]} failed")
    return done.stdout


def unwrap(value):
    if isinstance(value, dict) and set(value) == {"type", "data"}:
        return unwrap(value["data"])
    if isinstance(value, dict):
        return {k: unwrap(v) for k, v in value.items()}
    if isinstance(value, list):
        return [unwrap(v) for v in value]
    return value


def objects() -> dict:
    out = run(["busctl", "--user", "--json=short", "call", SERVICE, ROOT,
               "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"])
    data = unwrap(json.loads(out))
    if isinstance(data, list):
        data = data[0] if data else {}
    return data if isinstance(data, dict) else {}


def calls(tree: dict) -> list[dict]:
    found = []
    for path, ifaces in tree.items():
        props = ifaces.get(CALL)
        if props is None:
            continue
        found.append({
            "path": path,
            "state": str(props.get("State", "")),
            "name": str(props.get("Name", "") or ""),
            "number": str(props.get("LineIdentification", "") or ""),
        })
    return found


def gateways(tree: dict) -> list[str]:
    return sorted(path for path, ifaces in tree.items() if GATEWAY in ifaces)


def pick(found: list[dict]) -> dict | None:
    if not found:
        return None
    rank = {s: i for i, s in enumerate(ORDER)}
    return min(found, key=lambda c: (rank.get(c["state"], len(ORDER)), c["path"]))


def shown(found: list[dict], since: float, muted: bool) -> dict | None:
    c = pick(found)
    if c is None:
        return None
    return {"state": c["state"], "name": c["name"], "number": c["number"],
            "since": since if c["state"] in LIVE else 0, "muted": muted}


def sco_sinks() -> list[dict]:
    try:
        sinks = json.loads(run(["pactl", "-f", "json", "list", "sinks"]))
    except (RuntimeError, ValueError):
        return []
    found = []
    for s in sinks:
        props = s.get("properties", {})
        if not str(s.get("name", "")).startswith("bluez_output."):
            continue
        codec = str(props.get("api.bluez5.codec", "")).lower()
        profile = str(props.get("api.bluez5.profile", "")).lower()
        if codec in SCO_CODECS or "head" in profile or "hfp" in profile or "hsp" in profile:
            found.append(s)
    return found


def is_muted() -> bool:
    sinks = sco_sinks()
    return bool(sinks) and all(s.get("mute") for s in sinks)


def set_mute(on: bool) -> bool:
    sinks = sco_sinks()
    if not sinks:
        raise RuntimeError("no call audio to mute")
    for s in sinks:
        run(["pactl", "set-sink-mute", s["name"], "1" if on else "0"])
    return on


def method(path: str, iface: str, name: str, *args: str) -> None:
    argv = ["busctl", "--user", "call", SERVICE, path, iface, name]
    if args:
        argv += ["s" * len(args), *args]
    run(argv, timeout=10)


def now_call() -> tuple[dict, dict | None]:
    tree = objects()
    return tree, pick(calls(tree))


def answer() -> dict:
    _, c = now_call()
    if c is None or c["state"] not in RINGING:
        raise RuntimeError("no call is ringing")
    method(c["path"], CALL, "Answer")
    return {"answered": c["number"] or c["name"]}


def hangup(ringing_only: bool = False) -> dict:
    _, c = now_call()
    if c is None:
        raise RuntimeError("no call")
    if ringing_only and c["state"] not in RINGING:
        raise RuntimeError("no call is ringing")
    method(c["path"], CALL, "Hangup")
    return {"ended": c["number"] or c["name"]}


def dial(number: str) -> dict:
    number = re.sub(r"[\s().-]", "", number or "")
    if not NUMBER.match(number):
        raise RuntimeError("not a phone number")
    tree = objects()
    ags = gateways(tree)
    if not ags:
        raise RuntimeError("no phone connected")
    method(ags[0], GATEWAY, "Dial", number)
    return {"dialing": number}


def mute(how: str) -> dict:
    if how == "toggle":
        on = not is_muted()
    elif how in ("on", "off"):
        on = how == "on"
    else:
        raise RuntimeError("mute takes on, off or toggle")
    return {"muted": set_mute(on)}


def save(call: dict | None) -> None:
    d = state_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "call.json.tmp"
        tmp.write_text(json.dumps({"call": call, "at": time.time()}))
        tmp.replace(d / "call.json")
    except OSError:
        pass


def saved_since() -> float:
    try:
        got = json.loads((state_dir() / "call.json").read_text())
        return float((got.get("call") or {}).get("since") or 0)
    except (OSError, ValueError, AttributeError, TypeError):
        return 0


class Tracker:
    def __init__(self, since: float = 0):
        self.since = since
        self.last = object()

    def step(self, found: list[dict], muted: bool, clock: float) -> dict | None:
        c = pick(found)
        if c is None:
            self.since = 0
        elif c["state"] in LIVE and not self.since:
            self.since = clock
        return shown(found, self.since, muted)

    def changed(self, call: dict | None) -> bool:
        if call == self.last:
            return False
        self.last = call
        return True


def status() -> dict | None:
    try:
        found = calls(objects())
    except RuntimeError:
        found = []
    return shown(found, saved_since() or time.time(), is_muted() if found else False)


def watch() -> None:
    track = Tracker(saved_since())
    mon = None
    while True:
        if mon is None or mon.poll() is not None:
            try:
                mon = subprocess.Popen(["busctl", "--user", "monitor", "--json=short", SERVICE],
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            except OSError:
                mon = None
        try:
            found = calls(objects())
        except RuntimeError:
            found = []
        call = track.step(found, is_muted() if found else False, time.time())
        if track.changed(call):
            save(call)
            print(json.dumps({"call": call}), flush=True)
        wait = 0.5 if found else 3
        if mon is not None and mon.stdout is not None:
            ready, _, _ = select.select([mon.stdout], [], [], wait)
            if ready:
                mon.stdout.readline()
                time.sleep(0.1)
        else:
            time.sleep(wait)


def main(argv: list[str]) -> int:
    verb = argv[0] if argv else "status"
    try:
        if verb == "watch":
            watch()
            return 0
        if verb == "status":
            print(json.dumps({"ok": True, "call": status()}))
            return 0
        if verb == "answer":
            got = answer()
        elif verb == "decline":
            got = hangup(ringing_only=True)
        elif verb == "hangup":
            got = hangup()
        elif verb == "mute":
            got = mute(argv[1] if len(argv) > 1 else "toggle")
        elif verb == "dial":
            got = dial(" ".join(argv[1:]))
        else:
            print(json.dumps({"ok": False, "error": f"unknown verb {verb}"}))
            return 2
    except RuntimeError as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    print(json.dumps({"ok": True, **got}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(0)
