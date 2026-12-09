"""diablo-vision.service: pose, gestures and objects on the room camera, docs/camera.md.

It reads the camera service's stream at its own pace (DIABLO_VISION_FPS), always the newest frame,
runs YOLO11n pose on each and YOLO11n objects every DIABLO_VISION_OBJECTS_S, and posts what it saw
to the camera service's /vision, which hands it to every viewer beside the frames and to the hub.
It is a reader like any other, so the camera stays on while it runs.
"""

import io
import json
import logging
import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np

from camera.server import read_parts
from vision import detector

log = logging.getLogger("diablo.vision")

INPUT = (640, 384)


class Settings:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.camera = (env.get("DIABLO_VISION_CAMERA") or "").rstrip("/")
        self.fps = min(max(float(env.get("DIABLO_VISION_FPS") or 8), 0.5), 30.0)
        self.objects_s = float(env.get("DIABLO_VISION_OBJECTS_S") or 1.0)
        self.threads = int(env.get("DIABLO_VISION_THREADS") or 2)
        default = Path.home() / ".local/share/diablo-vision/models"
        self.models = Path(env.get("DIABLO_VISION_MODELS") or default)


def camera_url(settings):
    if settings.camera:
        return settings.camera
    port = os.environ.get("DIABLO_CAMERA_PORT") or "8759"
    bind = os.environ.get("DIABLO_CAMERA_BIND")
    if not bind:
        try:
            out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5).stdout.split()
        except (OSError, subprocess.TimeoutExpired):
            out = []
        bind = out[0] if out else "127.0.0.1"
    return f"http://{bind}:{port}"


class Latest:
    """The newest frame from the stream; older ones are dropped, never queued."""

    def __init__(self):
        self.cond = threading.Condition()
        self.frame = None
        self.seq = 0
        self.at = 0.0

    def put(self, seq, jpeg):
        with self.cond:
            self.frame, self.seq, self.at = jpeg, seq, time.monotonic()
            self.cond.notify_all()

    def take(self, after, timeout):
        end = time.monotonic() + timeout
        with self.cond:
            while self.seq <= after:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.cond.wait(left)
            return self.seq, self.frame, self.at


def read_stream(url, fps, latest):
    """Reads the camera stream for ever, reconnecting with a pause when it breaks."""
    pause = 1.0
    while True:
        try:
            with urllib.request.urlopen(f"{url}/stream.mjpg?fps={fps:g}", timeout=15) as response:
                pause = 1.0
                for jpeg in read_parts(response):
                    latest.put(latest.seq + 1, jpeg)
        except Exception as error:
            log.warning("camera stream: %s", error)
        time.sleep(pause)
        pause = min(pause * 2, 30.0)


def post(url, result):
    data = json.dumps(result, separators=(",", ":")).encode()
    request = urllib.request.Request(f"{url}/vision", data=data, method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=3) as response:
        response.read()


class Models:
    def __init__(self, settings):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = settings.threads
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        providers = ["CPUExecutionProvider"]
        self.pose = ort.InferenceSession(str(settings.models / "yolo11n-pose.onnx"), options, providers=providers)
        path = settings.models / "yolo11n.onnx"
        self.objects = ort.InferenceSession(str(path), options, providers=providers) if settings.objects_s > 0 and path.exists() else None

    @staticmethod
    def run(session, tensor):
        return session.run(None, {session.get_inputs()[0].name: tensor})[0]


def decode(jpeg):
    """The frame as RGB at the model's input size, letterboxed, and the frame's own size."""
    from PIL import Image

    image = Image.open(io.BytesIO(jpeg))
    size = image.size
    scale = min(INPUT[0] / size[0], INPUT[1] / size[1])
    fitted = (round(size[0] * scale), round(size[1] * scale))
    image.draft("RGB", fitted)
    image = image.convert("RGB")
    if image.size != fitted:
        image = image.resize(fitted, Image.BILINEAR)
    tensor, (_, px, py) = detector.letterbox(np.asarray(image), *INPUT)
    return tensor, (fitted[0] / size[0], px, py), size


def run(settings):
    url = camera_url(settings)
    models = Models(settings)
    latest = Latest()
    threading.Thread(target=read_stream, args=(url, settings.fps, latest), name="vision-stream", daemon=True).start()
    tracker = detector.Tracker()
    objects, objects_at = [], 0.0
    seq = 0
    rate = None
    last = None
    log.info("vision on %s, %g fps, objects every %gs", url, settings.fps, settings.objects_s)
    while True:
        got = latest.take(seq, 10.0)
        if got is None:
            continue
        seq, jpeg, arrived = got
        started = time.monotonic()
        try:
            tensor, box, size = decode(jpeg)
        except Exception as error:
            log.warning("could not read a frame: %s", error)
            continue
        decoded = time.monotonic()
        people = detector.decode_pose(Models.run(models.pose, tensor), box, size)
        posed = time.monotonic()
        people = tracker.step(people, posed)
        objects_ms = None
        if models.objects is not None and posed - objects_at >= settings.objects_s:
            objects = detector.decode_objects(Models.run(models.objects, tensor), box, size)
            objects_at = time.monotonic()
            objects_ms = (objects_at - posed) * 1000
        done = time.monotonic()
        if last is not None:
            gap = done - last
            rate = 1 / gap if rate is None else rate * 0.8 + 0.2 / gap
        last = done
        result = {
            "t": round(time.time(), 3),
            "size": list(size),
            "people": detector.rounded(people),
            "objects": detector.rounded(objects),
            "objects_age_s": round(done - objects_at, 2) if objects_at else None,
            "gestures": [{"person": p["id"], "name": g} for p in people for g in p["gestures"]],
            "fps": round(rate, 1) if rate else None,
            "ms": {
                "decode": round((decoded - started) * 1000, 1),
                "pose": round((posed - decoded) * 1000, 1),
                "objects": round(objects_ms, 1) if objects_ms is not None else None,
                "latency": round((done - arrived) * 1000, 1),
            },
        }
        try:
            post(url, result)
        except OSError as error:
            log.warning("could not tell the camera what it saw: %s", error)
        pause = 1 / settings.fps - (time.monotonic() - started)
        if pause > 0:
            time.sleep(pause)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(Settings())


if __name__ == "__main__":
    main()
