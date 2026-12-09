"""What the room camera sees: people with their keypoints, simple gestures, and objects.

Pure numpy around two YOLO11n ONNX models (pose and objects), so the decoding, the tracking and the
gesture rules can be tested without a camera or a model. vision/service.py feeds it frames.
Coordinates leave here as fractions of the picture, 0 to 1, so any view size can draw them.
"""

import math
from collections import deque

import numpy as np

KEYPOINTS = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow", "left_wrist", "right_wrist",
    "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
)
K = {name: i for i, name in enumerate(KEYPOINTS)}

LABELS = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
    "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard",
    "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
)

SEEN = 0.4
GESTURES = ("hand_up_left", "hand_up_right", "both_hands_up", "wave_left", "wave_right")


def letterbox(image, width, height):
    """An RGB uint8 array (h, w, 3) fitted into width by height, padded grey, as the model's input.

    Returns the NCHW float tensor and (scale, pad_x, pad_y) to map model pixels back.
    """
    h, w = image.shape[:2]
    scale = min(width / w, height / h)
    nw, nh = round(w * scale), round(h * scale)
    if (nw, nh) != (w, h):
        ys = np.minimum((np.arange(nh) / scale).astype(np.int32), h - 1)
        xs = np.minimum((np.arange(nw) / scale).astype(np.int32), w - 1)
        image = image[ys][:, xs]
    canvas = np.full((height, width, 3), 114, dtype=np.uint8)
    px, py = (width - nw) // 2, (height - nh) // 2
    canvas[py:py + nh, px:px + nw] = image
    tensor = canvas.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    return tensor, (scale, px, py)


def iou(a, b):
    x1, y1 = np.maximum(a[0], b[:, 0]), np.maximum(a[1], b[:, 1])
    x2, y2 = np.minimum(a[2], b[:, 2]), np.minimum(a[3], b[:, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1]) - inter
    return inter / np.maximum(area, 1e-9)


def nms(boxes, scores, threshold=0.5):
    order = np.argsort(-scores)
    keep = []
    while order.size:
        i = order[0]
        keep.append(int(i))
        if order.size == 1:
            break
        rest = order[1:]
        order = rest[iou(boxes[i], boxes[rest]) < threshold]
    return keep


def _corners(raw, scale, px, py, w, h, centred=True):
    if centred:
        cx, cy, bw, bh = raw[:, 0], raw[:, 1], raw[:, 2], raw[:, 3]
        boxes = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], axis=1)
    else:
        boxes = raw[:, :4].astype(np.float32).copy()
    boxes[:, [0, 2]] = (boxes[:, [0, 2]] - px) / scale / w
    boxes[:, [1, 3]] = (boxes[:, [1, 3]] - py) / scale / h
    return np.clip(boxes, 0.0, 1.0)


POSE_ROWS = 56


def decode_pose(output, box, size, threshold=0.45, limit=6, keypoints=0.4):
    """People from the pose model's output: box, score and 17 keypoints, as fractions.

    YOLO11 gives (1, 56, N) to be filtered by NMS; YOLO26 gives (1, 300, 57), one row per person
    with its class after the score. A box whose keypoints average under `keypoints` confidence is
    dropped: the model is sure something is there but finds no body in it, which is what a heap
    of clothes looks like, while a person, even half hidden, shows a head and shoulders.
    """
    scale, px, py = box
    w, h = size
    e2e = output.shape[1] != POSE_ROWS
    rows = output[0] if e2e else output[0].T
    rows = rows[rows[:, 4] >= threshold]
    if not len(rows):
        return []
    boxes = _corners(rows, scale, px, py, w, h, centred=not e2e)
    keep = nms(boxes, rows[:, 4])[:limit]
    first = 6 if e2e else 5
    people = []
    for i in keep:
        kp = rows[i, first:first + 51].reshape(17, 3).copy()
        if kp[:, 2].mean() < keypoints:
            continue
        kp[:, 0] = np.clip((kp[:, 0] - px) / scale / w, 0.0, 1.0)
        kp[:, 1] = np.clip((kp[:, 1] - py) / scale / h, 0.0, 1.0)
        people.append({"box": boxes[i].tolist(), "score": float(rows[i, 4]), "keypoints": kp.tolist()})
    return people


def decode_objects(output, box, size, threshold=0.4, limit=20, skip=("person",)):
    """Objects from the detection model's output, people left to the pose model.

    YOLO11 gives (1, 84, N), a score per class; YOLO26 gives (1, 300, 6): corners, score, class.
    """
    scale, px, py = box
    w, h = size
    e2e = output.shape[2] == 6
    if e2e:
        rows = output[0]
        classes = rows[:, 5].astype(np.int64)
        scores = rows[:, 4]
    else:
        rows = output[0].T
        classes = rows[:, 4:].argmax(axis=1)
        scores = rows[np.arange(len(rows)), 4 + classes]
    mask = scores >= threshold
    rows, classes, scores = rows[mask], classes[mask], scores[mask]
    if not len(rows):
        return []
    boxes = _corners(rows, scale, px, py, w, h, centred=not e2e)
    found = []
    for c in np.unique(classes):
        idx = np.where(classes == c)[0]
        for j in nms(boxes[idx], scores[idx]):
            label = LABELS[int(c)] if int(c) < len(LABELS) else str(int(c))
            if label not in skip:
                found.append({"label": label, "box": boxes[idx[j]].tolist(), "score": float(scores[idx[j]])})
    found.sort(key=lambda o: -o["score"])
    return found[:limit]


def _point(kp, name):
    x, y, c = kp[K[name]]
    return (x, y) if c >= SEEN else None


def _size(kp):
    """How big the person is on the picture: shoulder width, or the shoulder to hip span."""
    ls, rs = _point(kp, "left_shoulder"), _point(kp, "right_shoulder")
    lh, rh = _point(kp, "left_hip"), _point(kp, "right_hip")
    spans = []
    if ls and rs:
        spans.append(math.dist(ls, rs))
    for s, hip in ((ls, lh), (rs, rh)):
        if s and hip:
            spans.append(math.dist(s, hip) * 0.6)
    return max(spans) if spans else None


def hand_up(kp, side):
    """The wrist on that side (the person's own side) is clearly above the shoulder."""
    wrist, shoulder = _point(kp, f"{side}_wrist"), _point(kp, f"{side}_shoulder")
    size = _size(kp)
    if not (wrist and shoulder and size):
        return False
    return shoulder[1] - wrist[1] > 0.5 * size


class Smooth:
    """A One Euro filter over keypoint positions: still joints stop shivering, moving ones keep up.

    The cutoff rises with speed, so a wave passes nearly untouched while a resting hand holds still.
    Positions are fractions of the picture; speeds are fractions a second.
    """

    def __init__(self, min_cutoff=1.5, beta=8.0, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x = self.dx = None
        self.t = None

    @staticmethod
    def _alpha(dt, cutoff):
        return 1.0 / (1.0 + 1.0 / (2 * math.pi * cutoff * dt))

    def __call__(self, x, t):
        x = np.asarray(x, dtype=np.float64)
        if self.x is None or t <= self.t:
            self.x, self.dx, self.t = x, np.zeros_like(x), t
            return x
        dt = t - self.t
        self.t = t
        a = self._alpha(dt, self.d_cutoff)
        self.dx = a * (x - self.x) / dt + (1 - a) * self.dx
        cutoff = self.min_cutoff + self.beta * np.abs(self.dx)
        a = self._alpha(dt, cutoff)
        self.x = a * x + (1 - a) * self.x
        return self.x


class Person:
    """One tracked person: its id, recent wrist positions and how long each pose has held."""

    def __init__(self, pid, box, now):
        self.id = pid
        self.box = box
        self.seen = now
        self.hits = 0
        self.shown = False
        self.last = None
        self.held = {}
        self.wrists = {"left": deque(maxlen=24), "right": deque(maxlen=24)}
        self.smooth = Smooth()

    def steady(self, person, now):
        """The person with its keypoints smoothed; a joint the model is unsure of keeps its place."""
        kp = np.array(person["keypoints"], dtype=np.float64)
        sure = kp[:, 2:3] >= SEEN
        if self.smooth.x is not None:
            kp[:, :2] = np.where(sure, kp[:, :2], self.smooth.x)
        kp[:, :2] = self.smooth(kp[:, :2], now)
        return dict(person, keypoints=kp.tolist())

    def update(self, person, now, hold_s=0.25, wave_s=1.6):
        kp = person["keypoints"]
        self.box = person["box"]
        self.seen = now
        self.hits += 1
        size = _size(kp) or 0.0
        raw = set()
        for side in ("left", "right"):
            up = hand_up(kp, side)
            if up:
                raw.add(f"hand_up_{side}")
            wrist, elbow = _point(kp, f"{side}_wrist"), _point(kp, f"{side}_elbow")
            track = self.wrists[side]
            if up and wrist and elbow and size:
                track.append((now, (wrist[0] - elbow[0]) / size))
            else:
                track.clear()
            while track and now - track[0][0] > wave_s:
                track.popleft()
            if waving(track):
                raw.add(f"wave_{side}")
        if "hand_up_left" in raw and "hand_up_right" in raw:
            raw.add("both_hands_up")
        for name in list(self.held):
            if name not in raw:
                del self.held[name]
        for name in raw:
            self.held.setdefault(name, now)
        return sorted(name for name, since in self.held.items() if now - since >= hold_s or name.startswith("wave_"))


def waving(track, swing=0.25, turns=2):
    """The wrist went side to side across the elbow at least `turns` times by more than `swing`."""
    if len(track) < 4:
        return False
    xs = [x for _, x in track]
    changes, direction, anchor = 0, 0, xs[0]
    for x in xs[1:]:
        if direction >= 0 and x < anchor - swing:
            changes += direction > 0
            direction, anchor = -1, x
        elif direction <= 0 and x > anchor + swing:
            changes += direction < 0
            direction, anchor = 1, x
        elif (direction > 0 and x > anchor) or (direction < 0 and x < anchor):
            anchor = x
    return changes >= turns


class Tracker:
    """Keeps a person's id from frame to frame by box overlap; forgets one gone for `forget_s`.

    It also steadies what it hands on, leaving the gesture rules to the model's own keypoints,
    since a smoothed wave is a smaller wave. Someone new shows once seen in `confirm` frames, or at once
    when the model is sure of them (`sure`), so a shadow the model takes for a person for one frame
    never appears. Someone the model misses for a moment is held where last seen for `coast_s`, so
    a person does not blink out of the picture. Keypoints are smoothed (Smooth).
    """

    def __init__(self, forget_s=2.0, confirm=2, sure=0.7, coast_s=0.5):
        self.people = {}
        self.next_id = 1
        self.forget_s = forget_s
        self.confirm = confirm
        self.sure = sure
        self.coast_s = coast_s

    def step(self, found, now):
        free = dict(self.people)
        out = []
        for person in sorted(found, key=lambda p: -p["score"]):
            best, best_iou = None, 0.3
            box = np.array(person["box"])
            for pid, tracked in free.items():
                overlap = float(iou(box, np.array([tracked.box]))[0])
                if overlap > best_iou:
                    best, best_iou = pid, overlap
            if best is None:
                best = self.next_id
                self.next_id += 1
                self.people[best] = Person(best, person["box"], now)
            else:
                del free[best]
            tracked = self.people[best]
            gestures = tracked.update(person, now)
            tracked.last = dict(tracked.steady(person, now), id=best, gestures=gestures)
            if tracked.hits >= self.confirm or person["score"] >= self.sure:
                tracked.shown = True
            if tracked.shown:
                out.append(tracked.last)
        for pid, tracked in free.items():
            if tracked.shown and now - tracked.seen <= self.coast_s:
                out.append(dict(tracked.last, gestures=[]))
        for pid, tracked in list(self.people.items()):
            if now - tracked.seen > self.forget_s:
                del self.people[pid]
        return out


def rounded(value, digits=3):
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, list):
        return [rounded(v, digits) for v in value]
    if isinstance(value, dict):
        return {k: rounded(v, digits) for k, v in value.items()}
    return value
