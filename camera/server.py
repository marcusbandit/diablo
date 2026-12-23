"""The room camera on the tailnet: diablo-camera.service, docs/camera.md.

One process owns the webcam. It opens the device only while somebody reads frames and lets it
go a few seconds after the last reader leaves, so the camera is dark when nobody watches. Turned
off (`POST /power`), it stays dark whoever asks, until it is turned on again; that choice is kept
on disk, so a restart keeps it. Every
reader gets the same frames: the apps through the hub (`/stream.mjpg`), a browser, and the
detector (vision/service.py), which posts what it saw back here (`/vision`) so every stream
carries it beside the frames. ffmpeg passes the camera's own JPEGs through untouched, or turns
and shrinks them to the view size (DIABLO_CAMERA_ROTATE, DIABLO_CAMERA_VIEW). Standard library only.
"""

import collections
import grp
import ipaddress
import json
import logging
import os
import pwd
import shlex
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

log = logging.getLogger("diablo.camera")

PORT = 8759
TAILNET = ipaddress.ip_network("100.64.0.0/10")
TURNS = {0: None, 90: "transpose=1", 180: "hflip,vflip", 270: "transpose=2"}
BOUNDARY = "diablo-frame"
VISION_STALE_S = 5.0
MIN_FPS = 1.0
VISION_MAX_BYTES = 64 * 1024

PAGE = b"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Camera</title><style>html,body{margin:0;height:100%;background:#000}img{width:100%;height:100%;object-fit:contain}</style>
<img src="stream.mjpg" alt="">"""


class Settings:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.device = env.get("DIABLO_CAMERA_DEVICE") or "/dev/video0"
        self.rotate = int(env.get("DIABLO_CAMERA_ROTATE") or 0) % 360
        if self.rotate not in TURNS:
            raise ValueError(f"DIABLO_CAMERA_ROTATE must be 0, 90, 180 or 270, not {self.rotate}")
        self.size = env.get("DIABLO_CAMERA_SIZE") or "1280x720"
        self.view = int(env.get("DIABLO_CAMERA_VIEW") or 960)
        self.gamma = float(env.get("DIABLO_CAMERA_GAMMA") or 1.0)
        self.controls = [c.strip() for c in (env.get("DIABLO_CAMERA_CONTROLS") or "").split(",") if c.strip()]
        self.fps = int(env.get("DIABLO_CAMERA_FPS") or 30)
        self.quality = int(env.get("DIABLO_CAMERA_QUALITY") or 5)
        self.idle_s = float(env.get("DIABLO_CAMERA_IDLE_S") or 10)
        self.ffmpeg = env.get("DIABLO_CAMERA_FFMPEG") or "ffmpeg"
        self.bind = env.get("DIABLO_CAMERA_BIND") or ""
        self.port = int(env.get("DIABLO_CAMERA_PORT") or PORT)
        state = env.get("XDG_STATE_HOME") or (str(Path(env["HOME"]) / ".local/state") if env.get("HOME") else "")
        kept = env.get("DIABLO_CAMERA_POWER_FILE") or (str(Path(state) / "diablo/camera-power.json") if state else "")
        self.power_file = Path(kept).expanduser() if kept else None


def turned_size(s):
    w, h = (int(x) for x in s.size.split("x"))
    return (h, w) if s.rotate in (90, 270) else (w, h)


def view_size(s):
    """The size of the pictures readers get: the capture size turned, its long side at most `view`."""
    w, h = turned_size(s)
    long = max(w, h)
    if s.view <= 0 or s.view >= long:
        return w, h
    scale = s.view / long
    return round(w * scale / 2) * 2, round(h * scale / 2) * 2


def ffmpeg_args(s):
    """The capture command: MJPEG straight off the camera, as a multipart stream on stdout."""
    head = [s.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-f", "v4l2", "-input_format", "mjpeg", "-video_size", s.size, "-framerate", str(s.fps), "-i", s.device]
    filters = [TURNS[s.rotate]] if TURNS[s.rotate] else []
    w, h = view_size(s)
    if (w, h) != turned_size(s):
        filters.append(f"scale={w}:{h}")
    if s.gamma != 1.0:
        filters.append(f"eq=gamma={s.gamma:g}")
    if not filters:
        body = ["-c:v", "copy", "-bsf:v", "mjpeg2jpeg"]
    else:
        body = ["-vf", ",".join(filters), "-c:v", "mjpeg", "-q:v", str(s.quality)]
    return head + body + ["-fps_mode", "passthrough", "-enc_time_base", "1:1000000", "-f", "mpjpeg", "pipe:1"]


def in_group(args, device):
    """The command as it is, or run in the device's own group when only that group opens the device.

    A desktop session opens the camera through an ACL that logind hands to whoever sits at the box, and
    it is gone at logout. The user may be in the device's group all the same, but a user manager started
    before he was added does not know it until the next boot. sg, or util-linux' newgrp where there is no sg, takes the group from /etc/group.
    """
    if os.access(device, os.R_OK | os.W_OK):
        return args
    try:
        group = grp.getgrgid(os.stat(device).st_gid)
        name = pwd.getpwuid(os.getuid()).pw_name
    except (OSError, KeyError):
        return args
    if name not in group.gr_mem:
        return args
    line = "exec " + shlex.join(args)
    if shutil.which("sg"):
        return ["sg", group.gr_name, "-c", line]
    return ["newgrp", "-c", line, group.gr_name] if shutil.which("newgrp") else args


def controls_args(s):
    """One v4l2-ctl per control in DIABLO_CAMERA_CONTROLS, in order.

    One at a time, because a camera refuses a control that another in the same call still holds
    inactive: focus_absolute only takes once focus_automatic_continuous=0 has gone in.
    """
    return [["v4l2-ctl", "-d", s.device, "-c", control] for control in s.controls]


def read_parts(stream):
    """Yields each JPEG of an mpjpeg stream, read by its Content-length."""
    while True:
        line = stream.readline()
        if not line:
            return
        if not line.startswith(b"--"):
            continue
        length = None
        while True:
            header = stream.readline()
            if not header:
                return
            header = header.strip()
            if not header:
                break
            name, _, value = header.partition(b":")
            if name.strip().lower() == b"content-length":
                length = int(value.strip())
        if length is None:
            continue
        data = stream.read(length)
        if len(data) < length:
            return
        yield data


def own(address, bind):
    """This box itself: loopback or the address the server listens on."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback or address == bind


def allowed(address):
    """The tailnet and this box itself may watch; nobody else."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip in TAILNET


def tailscale_ip():
    try:
        out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.split()[0] if out.split() else ""


class Camera:
    """The one owner of the device. States: idle, starting, live, no_camera, failed."""

    def __init__(self, settings, clock=time.monotonic):
        self.s = settings
        self.clock = clock
        self.cond = threading.Condition()
        self.seq = 0
        self.jpeg = None
        self.wanted = None
        self.readers = 0
        self.waiting = 0
        self.state = "idle"
        self.detail = ""
        self.proc = None
        self.parking = False
        self.failures = 0
        self.last_frame = 0.0
        self.errors = collections.deque(maxlen=5)
        self.vision = None
        self.vision_seq = 0
        self.vision_at = 0.0
        self.off = self._read_power()
        self.stopped = threading.Event()
        self.loops = [threading.Thread(target=self._supervise, name="camera", daemon=True),
                      threading.Thread(target=self._reap, name="camera-reaper", daemon=True)]
        for loop in self.loops:
            loop.start()

    def present(self):
        return Path(self.s.device).exists()

    def _read_power(self):
        if self.s.power_file is None:
            return False
        try:
            return json.loads(self.s.power_file.read_text()).get("on") is False
        except (OSError, ValueError, AttributeError):
            return False

    def power(self, on):
        """Turns the camera on or off. Off lets the device go at once and keeps it dark until on."""
        with self.cond:
            self.off = not on
            if self.off:
                self.parking = True
                self.vision = None
            self.cond.notify_all()
            self._keep_power(on)
        proc = self.proc
        if self.off and proc is not None and proc.poll() is None:
            proc.terminate()
        log.info("camera turned %s", "on" if on else "off")
        return self.status()

    def _keep_power(self, on):
        """Writes the choice to disk; called under the lock, so two requests are kept in their order."""
        if self.s.power_file is None:
            return
        try:
            self.s.power_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.s.power_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"on": bool(on), "t": round(time.time(), 3)}))
            tmp.replace(self.s.power_file)
        except OSError as error:
            log.warning("camera power not kept on disk: %s", error)

    def want(self):
        with self.cond:
            self.wanted = self.clock()
            self.cond.notify_all()

    def _idle(self):
        if self.off:
            return True
        if self.readers or self.waiting:
            return False
        return self.wanted is None or self.clock() - self.wanted > self.s.idle_s

    def status(self):
        with self.cond:
            state = self.state
            if self.off:
                state = "off"
            elif state == "idle" and not self.present():
                state = "no_camera"
            age = round(self.clock() - self.last_frame, 2) if self.jpeg is not None else None
            return {
                "state": state,
                "on": not self.off,
                "detail": "" if self.off else self.detail,
                "rotate": self.s.rotate,
                "size": self.s.size,
                "view": "x".join(str(x) for x in view_size(self.s)),
                "fps": self.s.fps,
                "readers": self.readers,
                "seq": self.seq,
                "age_s": age,
                "vision_age_s": round(self.clock() - self.vision_at, 2) if self.vision is not None else None,
            }

    def see(self, result):
        """What the detector saw in a recent frame, stamped with its own number; nothing while off."""
        with self.cond:
            if self.off:
                return self.vision_seq
            self.vision_seq += 1
            self.vision = dict(result, seq=self.vision_seq)
            self.vision_at = self.clock()
            self.cond.notify_all()
            return self.vision_seq

    def seen(self, after=None, timeout=0.0):
        """The newest detection newer than `after`, waiting up to `timeout`; None when there is none."""
        end = self.clock() + timeout
        with self.cond:
            floor = 0 if after is None else after
            while self.off or self.vision is None or self.vision_seq <= floor:
                left = end - self.clock()
                if left <= 0:
                    return None
                self.cond.wait(min(left, 0.5))
            if self.off or self.clock() - self.vision_at > VISION_STALE_S:
                return None
            return self.vision

    def frame(self, after=None, timeout=6.0):
        """The first frame newer than `after` (the current one when None), or None in time.

        A capture that broke once is tried again within the same wait; two in a row end it early.
        The camera is never idle while a request waits here, however short `idle_s` is.
        """
        if self.off:
            return None
        started = self.clock()
        end = started + timeout
        with self.cond:
            floor = self.seq if after is None else after
            self.waiting += 1
            self.want()
            try:
                while self.seq <= floor or self.jpeg is None:
                    if self.off:
                        return None
                    broken = self.state == "no_camera" or self.state == "failed" and self.failures > 1
                    if broken and self.clock() - started > 2:
                        return None
                    left = end - self.clock()
                    if left <= 0:
                        return None
                    self.cond.wait(min(left, 0.5))
                return self.seq, self.jpeg
            finally:
                self.waiting -= 1
                self.wanted = self.clock()

    def reading(self, delta):
        with self.cond:
            self.readers += delta
            self.wanted = self.clock()
            self.cond.notify_all()

    def _set(self, state, detail=""):
        with self.cond:
            self.state, self.detail = state, detail
            if state == "failed":
                self.failures += 1
            if state not in ("live", "starting"):
                self.jpeg = None
            self.cond.notify_all()

    def close(self):
        """Stops both loops and lets the device go: the service never needs it, a test that made one does."""
        self.stopped.set()
        with self.cond:
            self.cond.notify_all()
        proc = self.proc
        if proc is not None and proc.poll() is None:
            proc.kill()

    def _supervise(self):
        while not self.stopped.is_set():
            with self.cond:
                while self._idle() and not self.stopped.is_set():
                    self.failures = 0
                    self.cond.wait(1.0)
            if self.stopped.is_set():
                return
            try:
                if not self.present():
                    self._set("no_camera", f"{self.s.device} is not there")
                    self.stopped.wait(2)
                    continue
                self._capture()
            except Exception as error:
                log.exception("camera capture broke")
                proc, self.proc = self.proc, None
                if proc is not None and proc.poll() is None:
                    proc.kill()
                self._set("failed", f"capture broke: {error}"[:200])
            if not self._idle():
                self.stopped.wait(1)

    def _capture(self):
        self._set("starting", self.detail if self.failures else "")
        self._controls()
        try:
            proc = subprocess.Popen(in_group(ffmpeg_args(self.s), self.s.device), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as error:
            self._set("failed", f"ffmpeg did not start: {error}")
            return
        self.errors.clear()
        with self.cond:
            self.parking = False
        self.proc = proc
        self.last_frame = self.clock()
        threading.Thread(target=self._drain, args=(proc,), daemon=True).start()
        log.info("camera on")
        for jpeg in read_parts(proc.stdout):
            with self.cond:
                if self.off:
                    continue
                self.seq += 1
                self.failures = 0
                self.jpeg = jpeg
                self.last_frame = self.clock()
                self.state, self.detail = "live", ""
                self.cond.notify_all()
        code = proc.wait()
        self.proc = None
        log.info("camera off (ffmpeg exit %s)", code)
        with self.cond:
            parked, self.parking = self.parking, False
        if parked or self._idle():
            self._set("idle")
        elif not self.present():
            self._set("no_camera", f"{self.s.device} went away")
        else:
            self._set("failed", (self.errors[-1] if self.errors else f"ffmpeg stopped ({code})")[-200:])

    def _controls(self):
        """The camera forgets its controls when it is plugged in again, so they are set on every start."""
        for args in controls_args(self.s):
            try:
                done = subprocess.run(in_group(args, self.s.device), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired) as error:
                log.warning("camera control %s not set: %s", args[-1], error)
                continue
            if done.returncode:
                log.warning("camera control %s not set: %s", args[-1], (done.stderr or done.stdout).strip()[:200])

    def _drain(self, proc):
        for line in proc.stderr:
            text = line.decode(errors="replace").strip()
            if text:
                self.errors.append(text)
                log.warning("ffmpeg: %s", text)

    def _reap(self):
        while not self.stopped.wait(1):
            proc = self.proc
            if proc is None or proc.poll() is not None:
                continue
            with self.cond:
                idle = self._idle()
                stuck = self.clock() - self.last_frame > 10
                self.parking = idle
            if idle or stuck:
                if stuck and not idle:
                    self.errors.append("no frames for 10 seconds")
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()


def handler_for(camera, bind=""):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "diablo-camera"

        def log_message(self, fmt, *args):
            log.debug("%s %s", self.client_address[0], fmt % args)

        def _json(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not allowed(self.client_address[0]):
                self._json(403, {"detail": "tailnet only"})
                return
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path == "/health":
                self._json(200, camera.status())
            elif url.path == "/frame.jpg":
                self._frame(query)
            elif url.path == "/stream.mjpg":
                self._stream(query)
            elif url.path == "/vision":
                self._vision(query)
            elif url.path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(PAGE)))
                self.end_headers()
                self.wfile.write(PAGE)
            else:
                self._json(404, {"detail": "not found"})

        def _frame(self, query):
            try:
                after = int(query["after"][0]) if "after" in query else None
                wait = min(max(float(query.get("wait", ["6"])[0]), 0.1), 15.0)
            except ValueError:
                self._json(400, {"detail": "after and wait are numbers"})
                return
            got = camera.frame(after, wait)
            if got is None:
                self._json(503, camera.status())
                return
            seq, jpeg = got
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Camera-Frame", str(seq))
            self.end_headers()
            self.wfile.write(jpeg)

        def do_POST(self):
            path = urlparse(self.path).path
            if path == "/power":
                self._power()
                return
            if path != "/vision":
                self._json(404, {"detail": "not found"})
                return
            if not own(self.client_address[0], bind):
                self._json(403, {"detail": "only this box may say what it saw"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= VISION_MAX_BYTES:
                    raise ValueError("size")
                result = json.loads(self.rfile.read(length))
                if not isinstance(result, dict):
                    raise ValueError("shape")
            except ValueError:
                self._json(400, {"detail": "a json object under 64 KB"})
                return
            self._json(200, {"seq": camera.see(result)})

        def _power(self):
            if not allowed(self.client_address[0]):
                self._json(403, {"detail": "tailnet only"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= 1024:
                    raise ValueError("size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict) or not isinstance(body.get("on"), bool):
                    raise ValueError("shape")
            except ValueError:
                self._json(400, {"detail": 'a json object such as {"on": false}'})
                return
            self._json(200, camera.power(body["on"]))

        def _vision(self, query):
            try:
                after = int(query["after"][0]) if "after" in query else None
                wait = min(max(float(query.get("wait", ["0"])[0]), 0.0), 15.0)
            except ValueError:
                self._json(400, {"detail": "after and wait are numbers"})
                return
            seen = camera.seen(after, wait)
            if seen is None:
                self._json(200, {"state": "none"})
                return
            self._json(200, dict(seen, state="seen"))

        def _stream(self, query):
            try:
                fps = float(query.get("fps", ["0"])[0])
            except ValueError:
                fps = 0.0
            gap = 1.0 / min(max(fps, MIN_FPS), 60.0) if fps > 0 else 0.0
            if camera.off:
                self._json(503, camera.status())
                return
            camera.reading(+1)
            self.close_connection = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                seq = 0
                told = 0
                sent = 0.0
                while True:
                    if gap:
                        pause = sent + gap - time.monotonic()
                        if pause > 0:
                            time.sleep(pause)
                    got = camera.frame(seq, 6.0)
                    if got is None:
                        if camera.status()["state"] in ("no_camera", "failed", "off"):
                            return
                        continue
                    seq, jpeg = got
                    sent = time.monotonic()
                    head = f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\nX-Camera-Frame: {seq}\r\n"
                    seen = camera.seen(told)
                    if seen is not None:
                        told = seen["seq"]
                        head += f"X-Vision: {json.dumps(seen, separators=(',', ':'))}\r\n"
                    self.wfile.write(head.encode() + b"\r\n" + jpeg + b"\r\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
            finally:
                camera.reading(-1)

    return Handler


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings()
    bind = settings.bind or tailscale_ip()
    if not bind:
        raise SystemExit("no tailnet address yet: set DIABLO_CAMERA_BIND or bring tailscale up")
    server = ThreadingHTTPServer((bind, settings.port), handler_for(Camera(settings), bind))
    server.daemon_threads = True
    log.info("camera %s on %s:%s, turned %s", settings.device, bind, settings.port, settings.rotate)
    server.serve_forever()


if __name__ == "__main__":
    main()
