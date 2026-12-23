"""diablo-room-guard.service: somebody in the room while he is out locks the desktop, then pings his phone.

It runs on the box the room camera hangs on and reads what the detector saw from the camera service
(camera/server.py, /vision); it opens no camera and keeps no picture. The lock goes first and never waits
for the hub, the phone or the message. docs/room-guard.md.
"""

import hmac
import http.client
import json
import logging
import os
import socket
import threading
import time
import tomllib
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from camera.server import allowed, tailscale_ip
from guard import screen, watch

log = logging.getLogger("diablo.guard")

PORT = 8770
LOOK_S = 2.0
BLIND_S = 45.0
CLEAR_S = 60.0
DARK = 12.0
WHERE_S = 60.0
ASK_S = 180.0
TRIES = 3
RETRY_S = 5.0
UNLOCK_S = 10.0
TELL_S = 6 * 3600
SAFE = (screen.LOCKED, screen.NOBODY)

SAYS = {
    "locked": "Someone is in your room. I locked your screen.",
    "was": "Someone is in your room. Your screen was already locked.",
    "open": "Someone is in your room. Your screen is still open. I could not lock it.",
    "nobody": "Someone is in your room. No one is logged in on your desktop.",
    "silent": "Someone is in your room. Your desktop did not answer, so I do not know if it is locked.",
    "blind": "I cannot guard your room right now. The camera shows nothing. No one has been seen.",
    "dark": "Your room is too dark for me to see if anyone is there.",
}


def fleet_desktop(text):
    """The box with the desktop role in DIABLO_FLEET (deploy/local.env.example)."""
    for box in (text or "").split(";"):
        words = box.split()
        if "desktop" in words[1:]:
            return words[0]
    return ""


class Settings:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        home = Path(env.get("HOME") or Path.home())
        self.bind = env.get("DIABLO_CAMERA_BIND") or ""
        self.camera = (env.get("DIABLO_VISION_CAMERA") or "").rstrip("/")
        self.camera_port = int(env.get("DIABLO_CAMERA_PORT") or 8759)
        self.port = int(env.get("DIABLO_GUARD_PORT") or PORT)
        self.desk = env.get("DIABLO_GUARD_DESK") or fleet_desktop(env.get("DIABLO_FLEET"))
        self.ignore = watch.zones(env.get("DIABLO_GUARD_IGNORE"))
        self.empty_s = float(env.get("DIABLO_GUARD_EMPTY_MIN") or 10) * 60
        self.gone_s = float(env.get("DIABLO_GUARD_GONE_S") or 60)
        self.hubs = [u.rstrip("/") for u in (env.get("DIABLO_HUB_URL"), env.get("DIABLO_STANDBY_URL")) if u]
        self.token = env.get("DIABLO_GUARD_TOKEN") or token(home)
        state = Path(env.get("XDG_STATE_HOME") or home / ".local/state")
        self.state = Path(env.get("DIABLO_GUARD_STATE") or state / "diablo/room-guard.json")


def token(home):
    """The machine token, from the voice config on a desktop box or the hub's own on a hub box."""
    for path in (home / ".config/diablo/config.toml", home / "diablo-hub/config.toml"):
        try:
            found = tomllib.loads(path.read_text()).get("hub_token")
        except (OSError, ValueError):
            continue
        if found:
            return str(found)
    return ""


def ask(url, body=None, token="", timeout=5.0):
    headers = {"Content-Type": "application/json"} | ({"X-Diablo-Token": token} if token else {})
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout) as answer:
            return json.loads(answer.read())
    except http.client.HTTPException as error:
        raise OSError(f"the answer broke off: {type(error).__name__}") from error


class Hub:
    """The main hub, and the standby when the main one does not answer."""

    def __init__(self, urls, token):
        self.urls, self.token = urls, token

    def where(self, fresh):
        """Where his phone is: home, away or unknown. Whatever goes wrong is unknown."""
        for url in self.urls[:1]:
            try:
                said = ask(f"{url}/v1/phone/home?fresh={int(fresh)}", token=self.token, timeout=25).get("state")
            except (OSError, ValueError, AttributeError):
                continue
            if said in (watch.HOME, watch.AWAY):
                return said
        return watch.UNKNOWN

    def tell(self, text, key):
        """One message to his phone. The key makes a second try of the same message no second message."""
        for url in self.urls:
            try:
                if ask(f"{url}/v1/notify", {"text": text, "kind": "guard", "client_id": key}, self.token, 15).get("ok"):
                    return True
            except (OSError, ValueError, AttributeError) as error:
                log.warning("a hub did not take the message: %s", type(error).__name__)
        return False


class Guard:
    def __init__(self, settings, hub, box, clock=time.monotonic, sleep=time.sleep):
        self.s, self.hub, self.desk, self.clock, self.sleep = settings, hub, box, clock, sleep
        kept = self._read()
        self.lock = threading.RLock()
        self.on = kept.get("on") is not False
        self.watch = watch.Watch(settings.empty_s, settings.gone_s, armed=kept.get("armed") is True, entry=kept.get("entry") is True)
        self.last = kept.get("last") if isinstance(kept.get("last"), dict) else None
        self.sight_at = clock()
        self.clear_at = None
        self.dark = False
        self.blind_told = False
        self.count = 0
        self.wrote = None
        self.visit = 0

    def _read(self):
        try:
            kept = json.loads(self.s.state.read_text())
        except (OSError, ValueError):
            return {}
        return kept if isinstance(kept, dict) else {}

    def keep(self):
        with self.lock:
            now = {"on": self.on, "armed": self.watch.armed, "entry": self.watch.entry, "last": self.last}
            if now == self.wrote:
                return
            try:
                self.s.state.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.s.state.with_suffix(".tmp")
                tmp.write_text(json.dumps(now))
                tmp.replace(self.s.state)
                self.wrote = json.loads(json.dumps(now))
            except OSError as error:
                log.warning("the guard's state was not kept: %s", error)

    def power(self, on):
        with self.lock:
            self.on = on
            self.watch.entry = False
            self.watch.empty_since = None
            self.keep()
        log.info("guard turned %s", "on" if on else "off")
        return self.status()

    def status(self):
        with self.lock:
            blind = self.clock() - self.sight_at > BLIND_S
            return {"on": self.on, "armed": self.on and self.watch.armed, "why": self.watch.why, "phone": self.watch.where,
                    "sees": not blind, "dark": self.dark, "inside": 0 if blind else self.count, "desk": self.s.desk, "last": self.last}

    def saw(self, seen):
        """One detection from the camera service. Starts the lock when somebody came in."""
        count = len(watch.inside(seen.get("people") or [], self.s.ignore.values()))
        light = seen.get("light")
        with self.lock:
            now = self.clock()
            self.dark = isinstance(light, (int, float)) and light < DARK
            if self.dark and not count:
                self.clear_at = None
                return False
            if self.clear_at is None or now - self.sight_at > watch.GAP_S:
                self.clear_at = now
            if now - self.clear_at >= CLEAR_S:
                self.blind_told = False
            self.sight_at, self.count = now, count
            armed = self.watch.armed
            came = self.watch.saw(count, now) and self.on
            if came:
                self.visit += 1
                visit, began = self.visit, time.time()
                entry = self.last = {"at": round(began), "key": f"room-guard-{int(began * 1000)}", "lock": screen.SILENT,
                                     "was_locked": False, "took_s": None, "told": False}
            if self.watch.armed != armed:
                log.info("armed: %s", self.watch.why)
        if came:
            log.info("somebody came in")
            threading.Thread(target=self.answer, args=(visit, entry), name="guard-lock", daemon=True).start()
        self.keep()
        return came

    def here(self, visit):
        with self.lock:
            return self.on and self.watch.entry and self.visit == visit

    def resume(self):
        """Finishes what a restart cut off: a lock not yet proven, a message not yet sent."""
        with self.lock:
            entry = self.last
            if not self.on or not entry or entry.get("told") or not entry.get("key") or time.time() - entry.get("at", 0) > TELL_S:
                return
            visit, inside = self.visit, self.watch.entry
        log.info("going on with the last entry")
        run, args = (self.answer, (visit, entry)) if inside else (self.report, (entry,))
        threading.Thread(target=run, args=args, daemon=True).start()

    def note(self, entry, **more):
        with self.lock:
            entry.update(more)
        self.keep()

    def answer(self, visit, entry):
        """Locks, checks, tries again, tells him once, and keeps at a screen that would not lock."""
        began = time.monotonic()
        state, was = screen.SILENT, False
        for _ in range(TRIES):
            state, was = self.desk.lock()
            if state in SAFE:
                break
        took = round(time.monotonic() - began, 2)
        log.info("the screen is %s after %s s", state, took)
        self.note(entry, lock=state, was_locked=was, took_s=took)
        threading.Thread(target=self.report, args=(dict(entry), entry), daemon=True).start()
        while state not in SAFE and self.here(visit):
            self.sleep(RETRY_S)
            state, _ = self.desk.lock()
            if state in SAFE:
                log.info("the screen is %s on a later try", state)
                self.note(entry, lock=state)
        while self.here(visit):
            self.sleep(UNLOCK_S)
            if self.desk.look() == screen.OPEN:
                with self.lock:
                    stood_down = self.here(visit) and self.watch.unlocked()
                log.info("the screen was unlocked, %s", "standing down" if stood_down else "with his phone away")
                self.keep()
                return

    def report(self, went, entry=None):
        """Tells him how an entry went, as it stood when the first tries were over."""
        said = "was" if went["lock"] == screen.LOCKED and went["was_locked"] else went["lock"]
        if self.tell(SAYS[said], went["key"]):
            self.note(went if entry is None else entry, told=True)

    def tell(self, text, key):
        """Sends one message, trying again for hours when no hub answers."""
        end, pause = self.clock() + TELL_S, 2.0
        while not self.hub.tell(text, key):
            if self.clock() > end:
                log.error("no hub took the message")
                return False
            self.sleep(pause)
            pause = min(pause * 2, 60.0)
        log.info("told him")
        return True

    def lost(self):
        """No detections at all: whatever light the last one had says nothing now."""
        with self.lock:
            self.dark = False

    def unseen(self):
        """Nothing to see for a while: told once while armed, and again only after the guard saw in between."""
        with self.lock:
            if self.clock() - self.sight_at <= BLIND_S or self.blind_told or not (self.on and self.watch.armed):
                return False
            self.blind_told = True
            why = "dark" if self.dark else "blind"
        log.warning("the guard cannot see: %s", why)
        threading.Thread(target=self.tell, args=(SAYS[why], f"room-guard-blind-{int(time.time() * 1000)}"), daemon=True).start()
        return True

    def follow_phone(self):
        asked = None
        while True:
            now = self.clock()
            fresh = self.on and (asked is None or now - asked >= ASK_S)
            if fresh:
                asked = now
            try:
                where = self.hub.where(fresh)
                with self.lock:
                    before = self.watch.where
                    changed = self.watch.told(where)
                if where != before or changed:
                    log.info("his phone: %s, the guard is %s", where, "armed" if self.watch.armed else "not armed")
                self.keep()
            except Exception:
                log.exception("could not ask where his phone is")
            self.sleep(WHERE_S)

    def follow_camera(self, url):
        seq, quiet = None, 0
        while True:
            alive()
            after = "" if seq is None else f"&after={seq}"
            try:
                seen = ask(f"{url}/vision?wait={LOOK_S:g}{after}", timeout=LOOK_S + 3)
            except (OSError, ValueError):
                seen = {}
                self.sleep(1)
            if isinstance(seen, dict) and seen.get("state") == "seen":
                quiet = 0
                if seen.get("seq") != seq:
                    seq = seen.get("seq")
                    self.saw(seen)
            else:
                quiet += 1
                if quiet >= 2:
                    seq = None
                    self.lost()
            self.unseen()


def alive():
    """Tells systemd the loop still turns, so a guard that hangs is started again."""
    where = os.environ.get("NOTIFY_SOCKET")
    if not where:
        return
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as out:
        try:
            out.sendto(b"READY=1\nWATCHDOG=1", "\0" + where[1:] if where.startswith("@") else where)
        except OSError:
            pass


def handler_for(guard):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

        def answer(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not allowed(self.client_address[0]):
                self.answer(403, {"detail": "tailnet only"})
            elif self.path == "/status":
                self.answer(200, guard.status())
            else:
                self.answer(404, {"detail": "not found"})

        def do_POST(self):
            if not allowed(self.client_address[0]):
                self.answer(403, {"detail": "tailnet only"})
                return
            if self.path != "/power":
                self.answer(404, {"detail": "not found"})
                return
            given = (self.headers.get("X-Diablo-Token") or "").encode()
            if not guard.s.token or not hmac.compare_digest(given, guard.s.token.encode()):
                self.answer(403, {"detail": "the machine token turns the guard on and off"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if 0 < length <= 1024 else None
            except ValueError:
                body = None
            if not isinstance(body, dict) or not isinstance(body.get("on"), bool):
                self.answer(400, {"detail": 'a json object such as {"on": false}'})
                return
            self.answer(200, guard.power(body["on"]))

    return Handler


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = Settings()
    bind = settings.bind or tailscale_ip()
    if not bind:
        raise SystemExit("no tailnet address yet: bring tailscale up or set DIABLO_CAMERA_BIND")
    if not settings.desk:
        raise SystemExit("no desktop to lock: set DIABLO_GUARD_DESK, or give a box the desktop role in DIABLO_FLEET")
    if not settings.hubs or not settings.token:
        log.warning("no hub address or token: the screen still locks, but nobody is told")
    guard = Guard(settings, Hub(settings.hubs, settings.token), screen.Desk(settings.desk))
    server = ThreadingHTTPServer((bind, settings.port), handler_for(guard))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=guard.follow_phone, daemon=True).start()
    guard.resume()
    log.info("guarding %s, %s zones ignored, %s", settings.desk, len(settings.ignore), "on" if guard.on else "off")
    guard.follow_camera(settings.camera or f"http://{bind}:{settings.camera_port}")


if __name__ == "__main__":
    main()
