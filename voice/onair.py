"""Whether OBS on this desk is live, told to the hub for streamer mode (hub/streamer.py).

Live is OBS streaming, recording or running its virtual camera, read over obs-websocket on this box with
the password from OBS's own config. When OBS runs but cannot be asked (the websocket is off or refuses
us), it counts as live: an open OBS that might be streaming is treated as streaming. The state goes to
the hub at once on every change and again every half minute.
"""

import base64
import hashlib
import json
import logging
import shutil
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

import httpx

from . import tls

log = logging.getLogger("diablo.onair")

URL = "ws://127.0.0.1:{port}"
CONFIGS = (
    Path.home() / ".config/obs-studio/plugin_config/obs-websocket/config.json",
    Path.home() / ".var/app/com.obsproject.Studio/config/obs-studio/plugin_config/obs-websocket/config.json",
)
OUTPUTS = (("stream", "GetStreamStatus"), ("record", "GetRecordStatus"), ("virtual camera", "GetVirtualCamStatus"))
EVERY_S = 3.0
TELL_S = 30.0
TIMEOUT_S = 3.0


def settings():
    """The port and password OBS's websocket listens with, or None when it is off or not set up."""
    for path in CONFIGS:
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get("server_enabled", True):
            return None
        password = data.get("server_password") if data.get("auth_required", True) else ""
        return int(data.get("server_port") or 4455), str(password or "")
    return None


def installed():
    """Only a box with OBS on it reports, so the ears of another box never say the desk is off air."""
    return bool(shutil.which("obs")) or any(path.exists() for path in CONFIGS)


def running():
    try:
        return subprocess.run(["pgrep", "-x", "obs"], capture_output=True, timeout=3).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def answer(password, hello):
    auth = (hello.get("d") or {}).get("authentication")
    if not auth:
        return None
    secret = base64.b64encode(hashlib.sha256((password + auth["salt"]).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()


def ask(found=None):
    """(live, what, unsure): what lists the outputs that run. Asks OBS once."""
    if not running():
        return False, [], False
    found = found or settings()
    if found is None:
        return True, [], True
    port, password = found
    try:
        from websockets.sync.client import connect

        with connect(URL.format(port=port), open_timeout=TIMEOUT_S, close_timeout=1) as ws:
            hello = json.loads(ws.recv(timeout=TIMEOUT_S))
            identify = {"rpcVersion": 1, "eventSubscriptions": 0}
            auth = answer(password, hello)
            if auth:
                identify["authentication"] = auth
            ws.send(json.dumps({"op": 1, "d": identify}))
            if json.loads(ws.recv(timeout=TIMEOUT_S)).get("op") != 2:
                return True, [], True
            what = []
            for name, request in OUTPUTS:
                rid = uuid.uuid4().hex
                ws.send(json.dumps({"op": 6, "d": {"requestType": request, "requestId": rid}}))
                while True:
                    reply = json.loads(ws.recv(timeout=TIMEOUT_S))
                    if reply.get("op") == 7 and (reply.get("d") or {}).get("requestId") == rid:
                        break
                data = (reply.get("d") or {}).get("responseData") or {}
                if data.get("outputActive"):
                    what.append(name)
            return bool(what), what, False
    except Exception as error:
        log.debug("obs could not be asked: %s", error)
        return True, [], True


def tell(cfg, live, what, unsure):
    try:
        response = httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/streamer/obs",
                              headers={"X-Diablo-Token": cfg.get("hub_token", "")},
                              json={"live": live, "what": what, "unsure": unsure, "host": socket.gethostname()},
                              timeout=5, verify=tls.context())
        response.raise_for_status()
        return True
    except (httpx.HTTPError, ValueError) as error:
        log.debug("obs report failed: %s", error)
        return False


class OnAir:
    """Watches OBS in a thread of its own and tells the hub."""

    def __init__(self, cfg, asker=ask, teller=tell):
        self.cfg, self.asker, self.teller = cfg, asker, teller
        self.last, self.told_at = None, 0.0
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._run, name="onair", daemon=True)
        self.thread.start()

    def step(self, now=None):
        now = time.monotonic() if now is None else now
        found = self.asker()
        if found != self.last or now - self.told_at >= TELL_S:
            if self.teller(self.cfg, *found):
                if found != self.last:
                    log.info("obs live %s %s", found[0], ",".join(found[1]))
                self.last, self.told_at = found, now

    def _run(self):
        while not self.stopped.is_set():
            try:
                self.step()
            except Exception:
                log.exception("obs watch failed")
            self.stopped.wait(EVERY_S)

    def stop(self):
        self.stopped.set()
