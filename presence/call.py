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
ENDS = ("active", "dialing", "alerting", "held", "incoming", "waiting")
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


def addresses(tree: dict) -> set[str]:
    return {str(ifaces[GATEWAY].get("Address", "")).upper() for ifaces in tree.values()
            if GATEWAY in ifaces and ifaces[GATEWAY].get("Address")}


def ranked(found: list[dict], order: tuple) -> dict | None:
    if not found:
        return None
    rank = {s: i for i, s in enumerate(order)}
    return min(found, key=lambda c: (rank.get(c["state"], len(order)), c["path"]))


def pick(found: list[dict]) -> dict | None:
    return ranked(found, ORDER)


def gateway_of(path: str) -> str:
    return path.rsplit("/", 1)[0]


def shown(found: list[dict], since: float, muted: bool) -> dict | None:
    c = pick(found)
    if c is None:
        return None
    return {"path": c["path"], "state": c["state"], "name": c["name"], "number": c["number"],
            "since": since if c["state"] in LIVE else 0, "muted": muted}


def sco_sinks(phones: set[str]) -> list[dict]:
    if not phones:
        return []
    try:
        sinks = json.loads(run(["pactl", "-f", "json", "list", "sinks"]))
    except (RuntimeError, ValueError):
        return []
    found = []
    for s in sinks:
        props = s.get("properties", {})
        if not str(s.get("name", "")).startswith("bluez_output."):
            continue
        if str(props.get("api.bluez5.address", "")).upper() not in phones:
            continue
        codec = str(props.get("api.bluez5.codec", "")).lower()
        profile = str(props.get("api.bluez5.profile", "")).lower()
        if codec in SCO_CODECS or "gateway" in profile or "hfp" in profile or "hsp" in profile:
            found.append(s)
    return found


def is_muted(phones: set[str]) -> bool:
    sinks = sco_sinks(phones)
    return bool(sinks) and all(s.get("mute") for s in sinks)


def set_mute(phones: set[str], on: bool) -> bool:
    sinks = sco_sinks(phones)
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


def answer() -> dict:
    found = calls(objects())
    ringing = ranked([c for c in found if c["state"] in RINGING], ORDER)
    if ringing is None:
        raise RuntimeError("no call is ringing")
    if any(c["state"] in LIVE for c in found):
        method(gateway_of(ringing["path"]), GATEWAY, "HoldAndAnswer")
    else:
        method(ringing["path"], CALL, "Answer")
    return {"answered": ringing["number"] or ringing["name"]}


def decline() -> dict:
    found = calls(objects())
    ringing = ranked([c for c in found if c["state"] in RINGING], ORDER)
    if ringing is None:
        raise RuntimeError("no call is ringing")
    method(ringing["path"], CALL, "Hangup")
    return {"declined": ringing["number"] or ringing["name"]}


def hangup() -> dict:
    found = calls(objects())
    c = ranked(found, ENDS)
    if c is None:
        raise RuntimeError("no call")
    method(c["path"], CALL, "Hangup")
    return {"ended": c["number"] or c["name"]}


def dial(number: str) -> dict:
    number = re.sub(r"[\s().-]", "", number or "")
    if not NUMBER.match(number):
        raise RuntimeError("not a phone number")
    ags = gateways(objects())
    if not ags:
        raise RuntimeError("no phone connected")
    method(ags[0], GATEWAY, "Dial", number)
    return {"dialing": number}


def mute(how: str) -> dict:
    phones = addresses(objects())
    if how == "toggle":
        on = not is_muted(phones)
    elif how in ("on", "off"):
        on = how == "on"
    else:
        raise RuntimeError("mute takes on, off or toggle")
    return {"muted": set_mute(phones, on)}


def save(call: dict | None) -> None:
    d = state_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "call.json.tmp"
        tmp.write_text(json.dumps({"call": call, "at": time.time()}))
        tmp.replace(d / "call.json")
    except OSError:
        pass


def saved() -> dict:
    try:
        got = json.loads((state_dir() / "call.json").read_text()).get("call") or {}
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def since_for(path: str, before: dict) -> float:
    if before.get("path") != path:
        return 0
    try:
        return float(before.get("since") or 0)
    except (TypeError, ValueError):
        return 0


class Tracker:
    def __init__(self, before: dict | None = None):
        before = before or {}
        self.path = before.get("path")
        self.since = since_for(self.path, before) if self.path else 0
        self.last = object()

    def step(self, found: list[dict], muted: bool, clock: float) -> dict | None:
        c = pick(found)
        if c is None:
            self.path, self.since = None, 0
            return None
        if c["path"] != self.path:
            self.path, self.since = c["path"], 0
        if c["state"] in LIVE and not self.since:
            self.since = clock
        return shown(found, self.since, muted)

    def changed(self, call: dict | None) -> bool:
        if call == self.last:
            return False
        self.last = call
        return True


def status() -> dict | None:
    try:
        tree = objects()
    except RuntimeError:
        return None
    found = calls(tree)
    c = pick(found)
    if c is None:
        return None
    since = since_for(c["path"], saved()) or time.time()
    return shown(found, since, is_muted(addresses(tree)))


def signals() -> subprocess.Popen | None:
    try:
        return subprocess.Popen(["busctl", "--user", "monitor", "--json=short",
                                 f"--match=type='signal',sender='{SERVICE}'"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None


def watch() -> None:
    track = Tracker(saved())
    mon = None
    while True:
        if mon is None or mon.poll() is not None:
            mon = signals()
        try:
            tree = objects()
        except RuntimeError:
            tree = {}
        found = calls(tree)
        call = track.step(found, is_muted(addresses(tree)) if found else False, time.time())
        if track.changed(call):
            save(call)
            print(json.dumps({"call": call}), flush=True)
        wait = 1 if found else 5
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
            got = decline()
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
