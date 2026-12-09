"""The room camera on the tailnet: diablo-camera.service, docs/camera.md.

One process owns the webcam. It opens the device only while somebody reads frames and lets it
go a few seconds after the last reader leaves, so the camera is dark when nobody watches. Every
reader gets the same frames: the apps through the hub (`/frame.jpg`), a browser (`/stream.mjpg`),
and later a detector. ffmpeg passes the camera's own JPEGs through untouched, or turns them when
the camera hangs at an angle (DIABLO_CAMERA_ROTATE). Standard library only.
"""

import collections
import ipaddress
import json
import logging
import os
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
        self.fps = int(env.get("DIABLO_CAMERA_FPS") or 30)
        self.quality = int(env.get("DIABLO_CAMERA_QUALITY") or 5)
        self.idle_s = float(env.get("DIABLO_CAMERA_IDLE_S") or 10)
        self.ffmpeg = env.get("DIABLO_CAMERA_FFMPEG") or "ffmpeg"
        self.bind = env.get("DIABLO_CAMERA_BIND") or ""
        self.port = int(env.get("DIABLO_CAMERA_PORT") or PORT)


def ffmpeg_args(s):
    """The capture command: MJPEG straight off the camera, as a multipart stream on stdout."""
    head = [s.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-f", "v4l2", "-input_format", "mjpeg", "-video_size", s.size, "-framerate", str(s.fps), "-i", s.device]
    turn = TURNS[s.rotate]
    body = ["-c:v", "copy", "-bsf:v", "mjpeg2jpeg"] if turn is None else ["-vf", turn, "-c:v", "mjpeg", "-q:v", str(s.quality)]
    return head + body + ["-f", "mpjpeg", "pipe:1"]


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
        self.state = "idle"
        self.detail = ""
        self.proc = None
        self.parking = False
        self.last_frame = 0.0
        self.errors = collections.deque(maxlen=5)
        threading.Thread(target=self._supervise, name="camera", daemon=True).start()
        threading.Thread(target=self._reap, name="camera-reaper", daemon=True).start()

    def present(self):
        return Path(self.s.device).exists()

    def want(self):
        with self.cond:
            self.wanted = self.clock()
            self.cond.notify_all()

    def _idle(self):
        return self.readers == 0 and (self.wanted is None or self.clock() - self.wanted > self.s.idle_s)

    def status(self):
        with self.cond:
            state = self.state
            if state == "idle" and not self.present():
                state = "no_camera"
            age = round(self.clock() - self.last_frame, 2) if self.jpeg is not None else None
            return {
                "state": state,
                "detail": self.detail,
                "rotate": self.s.rotate,
                "size": self.s.size,
                "fps": self.s.fps,
                "readers": self.readers,
                "seq": self.seq,
                "age_s": age,
            }

    def frame(self, after=None, timeout=6.0):
        """The first frame newer than `after` (the current one when None), or None in time."""
        self.want()
        started = self.clock()
        end = started + timeout
        with self.cond:
            floor = self.seq if after is None else after
            while self.seq <= floor or self.jpeg is None:
                if self.state in ("no_camera", "failed") and self.clock() - started > 2:
                    return None
                left = end - self.clock()
                if left <= 0:
                    return None
                self.cond.wait(min(left, 0.5))
                self.wanted = self.clock()
            return self.seq, self.jpeg

    def reading(self, delta):
        with self.cond:
            self.readers += delta
            self.wanted = self.clock()
            self.cond.notify_all()

    def _set(self, state, detail=""):
        with self.cond:
            self.state, self.detail = state, detail
            if state not in ("live", "starting"):
                self.jpeg = None
            self.cond.notify_all()

    def _supervise(self):
        while True:
            with self.cond:
                while self._idle():
                    self.cond.wait(1.0)
            try:
                if not self.present():
                    self._set("no_camera", f"{self.s.device} is not there")
                    time.sleep(2)
                    continue
                self._capture()
            except Exception as error:
                log.exception("camera capture broke")
                proc, self.proc = self.proc, None
                if proc is not None and proc.poll() is None:
                    proc.kill()
                self._set("failed", f"capture broke: {error}"[:200])
            if not self._idle():
                time.sleep(1)

    def _capture(self):
        self._set("starting")
        try:
            proc = subprocess.Popen(ffmpeg_args(self.s), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
                self.seq += 1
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

    def _drain(self, proc):
        for line in proc.stderr:
            text = line.decode(errors="replace").strip()
            if text:
                self.errors.append(text)
                log.warning("ffmpeg: %s", text)

    def _reap(self):
        while True:
            time.sleep(1)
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


def handler_for(camera):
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
                self._stream()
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

        def _stream(self):
            camera.reading(+1)
            self.close_connection = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                seq = 0
                while True:
                    got = camera.frame(seq, 6.0)
                    if got is None:
                        if camera.status()["state"] in ("no_camera", "failed"):
                            return
                        continue
                    seq, jpeg = got
                    head = f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n".encode()
                    self.wfile.write(head + jpeg + b"\r\n")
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
    server = ThreadingHTTPServer((bind, settings.port), handler_for(Camera(settings)))
    server.daemon_threads = True
    log.info("camera %s on %s:%s, turned %s", settings.device, bind, settings.port, settings.rotate)
    server.serve_forever()


if __name__ == "__main__":
    main()
