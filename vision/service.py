"""diablo-vision.service: pose, gestures and objects on the room camera, docs/camera.md.

It reads the camera service's stream at its own pace (DIABLO_VISION_FPS), always the newest frame,
runs a small pose model on each (DIABLO_VISION_POSE, YOLO26n) and a larger object model on its own
thread every DIABLO_VISION_OBJECTS_S (DIABLO_VISION_OBJECT_MODEL, YOLO26m), and posts what it saw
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
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

from camera.server import read_parts
from vision import detector

log = logging.getLogger("diablo.vision")

INPUT = (640, 384)
POSE_MODEL = "yolo26n-pose"
OBJECTS_MODEL = "yolo26m"
OFF_POLL_S = 1.0


class Settings:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.camera = (env.get("DIABLO_VISION_CAMERA") or "").rstrip("/")
        self.fps = min(max(float(env.get("DIABLO_VISION_FPS") or 8), 0.5), 30.0)
        self.objects_s = float(env.get("DIABLO_VISION_OBJECTS_S") or 2.0)
        self.threads = int(env.get("DIABLO_VISION_THREADS") or 2)
        self.object_threads = int(env.get("DIABLO_VISION_OBJECT_THREADS") or 1)
        default = Path.home() / ".local/share/diablo-vision/models"
        self.models = Path(env.get("DIABLO_VISION_MODELS") or default)
        self.pose_model = env.get("DIABLO_VISION_POSE") or POSE_MODEL
        self.objects_model = env.get("DIABLO_VISION_OBJECT_MODEL") or OBJECTS_MODEL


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


def turned_off(error):
    """Whether the camera refused the stream because it was turned off, not because it broke."""
    if not isinstance(error, urllib.error.HTTPError) or error.code != 503:
        return False
    try:
        return json.loads(error.read() or b"{}").get("state") == "off"
    except (OSError, ValueError, AttributeError):
        return False


def read_stream(url, fps, latest):
    """Reads the camera stream for ever, reconnecting with a pause when it breaks.

    While the camera is turned off it asks again every OFF_POLL_S, so detection is back within a
    moment of it being turned on, and runs nothing in between.
    """
    pause = 1.0
    was_off = False
    while True:
        try:
            with urllib.request.urlopen(f"{url}/stream.mjpg?fps={fps:g}", timeout=15) as response:
                pause = 1.0
                if was_off:
                    log.info("camera on again")
                    was_off = False
                for jpeg in read_parts(response):
                    latest.put(latest.seq + 1, jpeg)
        except Exception as error:
            if turned_off(error):
                if not was_off:
                    log.info("camera turned off; waiting for it")
                    was_off = True
                time.sleep(OFF_POLL_S)
                pause = 1.0
                continue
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

        def options(threads):
            out = ort.SessionOptions()
            out.intra_op_num_threads = threads
            out.inter_op_num_threads = 1
            out.add_session_config_entry("session.intra_op.allow_spinning", "0")
            return out

        providers = ["CPUExecutionProvider"]
        self.pose = ort.InferenceSession(str(settings.models / f"{settings.pose_model}.onnx"), options(settings.threads), providers=providers)
        path = settings.models / f"{settings.objects_model}.onnx"
        use = settings.objects_s > 0 and path.exists()
        self.objects = ort.InferenceSession(str(path), options(settings.object_threads), providers=providers) if use else None

    @staticmethod
    def run(session, tensor):
        return session.run(None, {session.get_inputs()[0].name: tensor})[0]

    @staticmethod
    def size(session):
        """The (width, height) a model was exported for."""
        _, _, h, w = session.get_inputs()[0].shape
        return int(w), int(h)


def decode(jpeg, input=INPUT):
    """The frame as RGB at the model's input size (width, height), letterboxed, and the frame's own size."""
    tensor, box, size, _ = read(jpeg, input)
    return tensor, box, size


def read(jpeg, input=INPUT):
    """What decode() gives, and how light the frame was, from 0 to 255."""
    from PIL import Image

    image = Image.open(io.BytesIO(jpeg))
    size = image.size
    scale = min(input[0] / size[0], input[1] / size[1])
    fitted = (round(size[0] * scale), round(size[1] * scale))
    image.draft("RGB", fitted)
    image = image.convert("RGB")
    if image.size != fitted:
        image = image.resize(fitted, Image.BILINEAR)
    light = float(np.asarray(image.convert("L")).mean())
    tensor, (_, px, py) = detector.letterbox(np.asarray(image), *input)
    return tensor, (fitted[0] / size[0], px, py), size, light


class Objects:
    """Finds objects on its own thread, every `every` seconds on the newest frame, so the larger
    object model never holds up a pose pass; the loop reads what it found last."""

    def __init__(self, session, latest, every):
        self.session, self.latest, self.every = session, latest, every
        self.lock = threading.Lock()
        self.found, self.at, self.ms = [], 0.0, None
        threading.Thread(target=self._run, name="vision-objects", daemon=True).start()

    def _run(self):
        seq = 0
        while True:
            got = self.latest.take(seq, 10.0)
            if got is None:
                continue
            seq, jpeg, _ = got
            started = time.monotonic()
            try:
                tensor, box, size = decode(jpeg, Models.size(self.session))
                found = detector.decode_objects(Models.run(self.session, tensor), box, size)
            except Exception as error:
                log.warning("objects: %s", error)
                found = []
            done = time.monotonic()
            with self.lock:
                self.found, self.at, self.ms = found, done, (done - started) * 1000
            pause = self.every - (time.monotonic() - started)
            if pause > 0:
                time.sleep(pause)

    def last(self):
        with self.lock:
            return self.found, self.at, self.ms


def run(settings):
    url = camera_url(settings)
    models = Models(settings)
    latest = Latest()
    threading.Thread(target=read_stream, args=(url, settings.fps, latest), name="vision-stream", daemon=True).start()
    finder = Objects(models.objects, latest, settings.objects_s) if models.objects is not None else None
    tracker = detector.Tracker()
    told_at = 0.0
    seq = 0
    rate = None
    last = None
    log.info("vision on %s with %s and %s, %g fps, objects every %gs", url, settings.pose_model, settings.objects_model, settings.fps, settings.objects_s)
    while True:
        got = latest.take(seq, 10.0)
        if got is None:
            continue
        seq, jpeg, arrived = got
        started = time.monotonic()
        try:
            tensor, box, size, light = read(jpeg, Models.size(models.pose))
        except Exception as error:
            log.warning("could not read a frame: %s", error)
            continue
        decoded = time.monotonic()
        people = detector.decode_pose(Models.run(models.pose, tensor), box, size)
        posed = time.monotonic()
        people = tracker.step(people, posed)
        objects, objects_at, objects_ms = finder.last() if finder else ([], 0.0, None)
        if objects_at and time.monotonic() - objects_at > 3 * max(settings.objects_s, 1.0):
            objects = []
        if objects_at == told_at:
            objects_ms = None
        told_at = objects_at
        done = time.monotonic()
        if last is not None:
            gap = done - last
            rate = 1 / gap if rate is None else rate * 0.8 + 0.2 / gap
        last = done
        result = {
            "t": round(time.time(), 3),
            "size": list(size),
            "light": round(light, 1),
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
