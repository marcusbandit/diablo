"""Faces in a picture: where they are and what they look like, as numbers.

Two ONNX models from InsightFace's buffalo_l pack run on the CPU through onnxruntime: SCRFD finds the
faces and their five landmarks, ArcFace turns each face, turned upright and cut to 112 pixels, into
512 numbers. Two faces of one person point the same way, so the cosine of their vectors says how alike
they are. Decoding, alignment and the vector maths are plain numpy and Pillow, so they are tested
without a model; onnxruntime is imported only when a model is opened.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

DETECT_MODEL = "det_10g.onnx"
EMBED_MODEL = "w600k_r50.onnx"
DETECT_SIZE = 640
DETECT_SCORE = 0.6
NMS_IOU = 0.4
ANCHORS = 2
STRIDES = (8, 16, 32)
MIN_FACE_PX = 40
ALIGNED = 112
TEMPLATE = np.array([
    [38.2946, 51.6963],
    [73.5318, 51.5014],
    [56.0252, 71.7366],
    [41.5493, 92.3655],
    [70.7299, 92.2041],
], dtype=np.float32)


@dataclass
class Face:
    box: tuple
    score: float
    points: np.ndarray
    vector: np.ndarray = None

    @property
    def width(self):
        return float(self.box[2] - self.box[0])


def letterbox(image, size=DETECT_SIZE):
    """The picture shrunk to fit a size by size square from its top left corner, as a float NCHW blob
    in SCRFD's scale, and the factor that maps the square back to the picture."""
    width, height = image.size
    scale = min(size / width, size / height)
    new_w, new_h = max(1, int(round(width * scale))), max(1, int(round(height * scale)))
    canvas = np.zeros((size, size, 3), dtype=np.float32)
    canvas[:new_h, :new_w] = np.asarray(image.convert("RGB").resize((new_w, new_h), Image.BILINEAR), dtype=np.float32)
    blob = ((canvas - 127.5) / 128.0).transpose(2, 0, 1)[None]
    return np.ascontiguousarray(blob), scale


def centers(stride, size=DETECT_SIZE, anchors=ANCHORS):
    side = size // stride
    ys, xs = np.mgrid[:side, :side]
    grid = np.stack([xs, ys], axis=-1).reshape(-1, 2).astype(np.float32) * stride
    return np.repeat(grid, anchors, axis=0)


def sorted_outputs(outputs):
    """SCRFD's nine outputs as (scores, boxes, points) per stride, finest first, whatever order the
    exported graph lists them in: a score has one column, a box four and the points ten."""
    flat = [np.asarray(out).reshape(-1, np.asarray(out).shape[-1]) for out in outputs]
    groups = {1: [], 4: [], 10: []}
    for out in flat:
        if out.shape[-1] in groups:
            groups[out.shape[-1]].append(out)
    for key in groups:
        groups[key].sort(key=lambda out: -out.shape[0])
    if any(len(groups[key]) != len(STRIDES) for key in groups):
        raise ValueError("the detector gave outputs this decoder does not know")
    return list(zip(groups[1], groups[4], groups[10]))


def nms(boxes, scores, iou=NMS_IOU):
    order = scores.argsort()[::-1]
    keep = []
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    while order.size:
        best = order[0]
        keep.append(int(best))
        x1 = np.maximum(boxes[best, 0], boxes[order[1:], 0])
        y1 = np.maximum(boxes[best, 1], boxes[order[1:], 1])
        x2 = np.minimum(boxes[best, 2], boxes[order[1:], 2])
        y2 = np.minimum(boxes[best, 3], boxes[order[1:], 3])
        inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
        overlap = inter / (areas[best] + areas[order[1:]] - inter + 1e-9)
        order = order[1:][overlap <= iou]
    return keep


def decode(outputs, scale, threshold=DETECT_SCORE, size=DETECT_SIZE):
    """Faces from SCRFD's raw outputs, in the picture's own pixels."""
    boxes, scores, points = [], [], []
    for stride, (score, box, kps) in zip(STRIDES, sorted_outputs(outputs)):
        anchor = centers(stride, size)
        if anchor.shape[0] != score.shape[0]:
            raise ValueError("the detector's outputs do not match its strides")
        hit = score[:, 0] >= threshold
        if not hit.any():
            continue
        a, b, k = anchor[hit], box[hit] * stride, kps[hit] * stride
        boxes.append(np.stack([a[:, 0] - b[:, 0], a[:, 1] - b[:, 1], a[:, 0] + b[:, 2], a[:, 1] + b[:, 3]], axis=1))
        points.append(np.stack([a[:, 0:1].repeat(5, 1) + k[:, 0::2], a[:, 1:2].repeat(5, 1) + k[:, 1::2]], axis=2))
        scores.append(score[hit, 0])
    if not boxes:
        return []
    boxes, scores, points = np.concatenate(boxes) / scale, np.concatenate(scores), np.concatenate(points) / scale
    return [Face(tuple(float(v) for v in boxes[i]), float(scores[i]), points[i].astype(np.float32))
            for i in nms(boxes, scores)]


def similarity(src, dst):
    """The 2x3 rotation, uniform scale and shift that best carries src points onto dst (Umeyama)."""
    src, dst = np.asarray(src, dtype=np.float64), np.asarray(dst, dtype=np.float64)
    mean_s, mean_d = src.mean(0), dst.mean(0)
    cs, cd = src - mean_s, dst - mean_d
    cov = cd.T @ cs / len(src)
    u, s, vt = np.linalg.svd(cov)
    sign = np.eye(2)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        sign[1, 1] = -1
    rotation = u @ sign @ vt
    scale = np.trace(np.diag(s) @ sign) / cs.var(0).sum()
    shift = mean_d - scale * rotation @ mean_s
    return np.hstack([scale * rotation, shift[:, None]])


def aligned(image, points, size=ALIGNED):
    """The face turned upright and cut to ArcFace's template."""
    matrix = np.vstack([similarity(points, TEMPLATE * (size / ALIGNED)), [0, 0, 1]])
    inverse = np.linalg.inv(matrix)
    return image.convert("RGB").transform((size, size), Image.AFFINE, data=tuple(inverse[:2].ravel()), resample=Image.BILINEAR)


def unit(vector):
    vector = np.asarray(vector, dtype=np.float32).ravel()
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 0 else vector


class Models:
    """The two ONNX models of a folder, opened on first use."""

    def __init__(self, folder, threads=2):
        self.folder = Path(folder)
        self.threads = threads
        self._detect = self._embed = None

    def ready(self):
        return (self.folder / DETECT_MODEL).is_file() and (self.folder / EMBED_MODEL).is_file()

    def _session(self, name):
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = self.threads
        options.inter_op_num_threads = 1
        return onnxruntime.InferenceSession(str(self.folder / name), options, providers=["CPUExecutionProvider"])

    def detect(self, image):
        if self._detect is None:
            self._detect = self._session(DETECT_MODEL)
        blob, scale = letterbox(image)
        outputs = self._detect.run(None, {self._detect.get_inputs()[0].name: blob})
        return decode(outputs, scale)

    def embed(self, face_image):
        if self._embed is None:
            self._embed = self._session(EMBED_MODEL)
        pixels = (np.asarray(face_image.convert("RGB"), dtype=np.float32) - 127.5) / 127.5
        blob = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
        return unit(self._embed.run(None, {self._embed.get_inputs()[0].name: blob})[0])


def faces_in(image, models, min_px=MIN_FACE_PX):
    """Every face big enough to know again, with its vector."""
    found = []
    for face in models.detect(image):
        if face.width < min_px:
            continue
        face.vector = unit(models.embed(aligned(image, face.points)))
        found.append(face)
    return found
