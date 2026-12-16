"""Reads a window's pixels on this box: lines of text, and shapes that look like icons.

The reflex (voice/reflex.py) asks this only for a window with no accessibility tree, or when the
tree does not hold what a step needs. Nothing here touches the network and no picture is kept on
disk: the last frame stays in memory so the next read only looks at what changed.

Text is PP-OCRv5 mobile through onnxruntime: the detector and the Latin recogniser as RapidOCR
publishes them, both Apache 2.0, fetched once by `diablo-reflex setup` and checked by hash. Icons
are found with plain image operations, since OmniParser's detector is AGPL and stays out of here;
they have a place and no name. Without the models tesseract reads the window, as diablo-hands does.
"""

import hashlib
import os
import threading
import time
from pathlib import Path

MODELS = Path.home() / ".local/share/diablo/reflex"
SOURCE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5"
FILES = {
    "det.onnx": (f"{SOURCE}/det/ch_PP-OCRv5_det_mobile.onnx",
                 "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae"),
    "rec.onnx": (f"{SOURCE}/rec/latin_PP-OCRv5_rec_mobile.onnx",
                 "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a"),
}
GPU_BYTES = 1 << 30
TILE = 32
WHOLE = 0.5
REGIONS = 4
INK = 0.3
BOX_SCORE = 0.5
TEXT_SCORE = 0.6
ROW = 48
BATCH = 16
CACHE = 4000
ICON = (12, 64)


class ReadingError(Exception):
    pass


def ready(folder=MODELS):
    return all(Path(folder, name).is_file() for name in FILES)


def setup(folder=MODELS):
    """Fetches the two models, refusing a file whose hash is not the pinned one."""
    import httpx

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, (url, want) in FILES.items():
        path = folder / name
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == want:
            continue
        answer = httpx.get(url, follow_redirects=True, timeout=120)
        answer.raise_for_status()
        if hashlib.sha256(answer.content).hexdigest() != want:
            raise ReadingError(f"{name} is not the file this code was tested with")
        part = path.with_suffix(".part")
        part.write_bytes(answer.content)
        os.replace(part, path)
    return folder


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def changed_regions(before, after):
    """Boxes (left, top, right, bottom) of what differs between two frames, or None for all of it."""
    import numpy as np
    from scipy import ndimage

    if before is None or before.shape != after.shape:
        return None
    h, w = after.shape[:2]
    differs = np.flatnonzero((before != after).reshape(h, -1).any(axis=1))
    if not differs.size:
        return []
    top, bottom = int(differs[0]), int(differs[-1]) + 1
    moved = (before[top:bottom] != after[top:bottom]).any(axis=2)
    rows, cols = -(-h // TILE), -(-w // TILE)
    grid = np.zeros((rows * TILE, cols * TILE), bool)
    grid[top:bottom, :w] = moved
    tiles = grid.reshape(rows, TILE, cols, TILE).any(axis=(1, 3))
    groups, _ = ndimage.label(ndimage.binary_dilation(tiles), np.ones((3, 3)))
    boxes = [(c.start * TILE, r.start * TILE, min(c.stop * TILE, w), min(r.stop * TILE, h))
             for r, c in ndimage.find_objects(groups)]
    if len(boxes) > REGIONS:
        boxes = [(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))]
    if sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) > WHOLE * w * h:
        return None
    return boxes


def grown(regions, lines, size, margin=8):
    """Regions widened so none cuts a line read before; overlapping ones become one."""
    w, h = size
    boxes = [tuple(r) for r in regions]
    while True:
        out = []
        for box in boxes:
            for line in lines:
                b = line["box"]
                if overlaps(box, b):
                    box = (min(box[0], max(0, b[0] - margin)), min(box[1], max(0, b[1] - margin)),
                           max(box[2], min(w, b[2] + margin)), max(box[3], min(h, b[3] + margin)))
            for other in [o for o in out if overlaps(o, box)]:
                out.remove(other)
                box = (min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3]))
            out.append(box)
        if out == boxes:
            return out
        boxes = out


def text_boxes(heat):
    """Boxes around the inked areas of the detector's heat map, let out to the full letters."""
    import numpy as np
    from scipy import ndimage

    marks, count = ndimage.label(heat > INK)
    if not count:
        return []
    out = []
    scores = ndimage.mean(heat, marks, range(1, count + 1))
    for (rows, cols), score in zip(ndimage.find_objects(marks), np.atleast_1d(scores)):
        h, w = rows.stop - rows.start, cols.stop - cols.start
        if score < BOX_SCORE or h < 3 or w < 3:
            continue
        pad = round(w * h * 1.6 / (2 * (w + h))) + 1
        out.append((max(0, cols.start - pad), max(0, rows.start - pad),
                    min(heat.shape[1], cols.stop + pad), min(heat.shape[0], rows.stop + pad)))
    return out


def decode(output, letters):
    """(text, score) per row of the recogniser's output: the best letter at each step, repeats and blanks dropped."""
    import numpy as np

    out = []
    best, sure = output.argmax(axis=2), output.max(axis=2)
    for picks, scores in zip(best, sure):
        keep = (picks != 0) & np.concatenate(([True], picks[1:] != picks[:-1]))
        text = "".join(letters[i] for i in picks[keep])
        out.append((" ".join(text.split()), float(scores[keep].mean()) if keep.any() else 0.0))
    return out


def icons(image, lines):
    """Small compact shapes that are not text, as boxes."""
    import numpy as np
    from scipy import ndimage

    grey = image.astype(np.int16).mean(axis=2)
    edge = np.zeros(grey.shape, bool)
    edge[:, 1:] |= np.abs(np.diff(grey, axis=1)) > 28
    edge[1:, :] |= np.abs(np.diff(grey, axis=0)) > 28
    for line in lines:
        x0, y0, x1, y1 = line["box"]
        edge[y0:y1, x0:x1] = False
    marks, _ = ndimage.label(ndimage.binary_dilation(edge, np.ones((5, 5))))
    out = []
    for rows, cols in ndimage.find_objects(marks):
        h, w = rows.stop - rows.start - 4, cols.stop - cols.start - 4
        if ICON[0] <= w <= ICON[1] and ICON[0] <= h <= ICON[1] and 0.4 < w / h < 2.5:
            out.append((cols.start + 2, rows.start + 2, cols.stop - 2, rows.stop - 2))
    return out


class Reader:
    """The warm models and the last frame. unload() gives the memory back."""

    def __init__(self, folder=MODELS, gpu=True):
        self.folder, self.gpu, self.loading = Path(folder), gpu, threading.Lock()
        self.det = self.rec = None
        self.letters, self.known = [], {}
        self.forget()

    def forget(self):
        self.frame, self.lines = None, []

    def load(self):
        # A live session loads it beforehand on another thread; a read that comes meanwhile waits for that.
        with self.loading:
            return self if self.det is not None else self._load()

    def _load(self):
        import onnxruntime

        onnxruntime.set_default_logger_severity(3)
        providers = ["CPUExecutionProvider"]
        if self.gpu and hasattr(onnxruntime, "preload_dlls"):
            onnxruntime.preload_dlls(directory="")
        if self.gpu and "CUDAExecutionProvider" in onnxruntime.get_available_providers():
            providers.insert(0, ("CUDAExecutionProvider", {
                "gpu_mem_limit": GPU_BYTES, "arena_extend_strategy": "kSameAsRequested", "cudnn_conv_algo_search": "HEURISTIC"}))
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 4
        self.det, self.rec = (onnxruntime.InferenceSession(str(self.folder / name), options, providers=providers)
                              for name in ("det.onnx", "rec.onnx"))
        self.on_gpu = self.det.get_providers()[0].startswith("CUDA")
        self.letters = ["", *self.rec.get_modelmeta().custom_metadata_map["character"].splitlines(), " "]
        return self

    def unload(self):
        import gc

        self.det = self.rec = None
        self.known = {}
        self.forget()
        gc.collect()

    def detect(self, image):
        import numpy as np

        h, w = image.shape[:2]
        step = 128
        padded = np.full((1, 3, -(-h // step) * step, -(-w // step) * step), -1, np.float32)
        for channel in range(3):
            np.multiply(image[:, :, 2 - channel], np.float32(1 / 127.5), out=padded[0, channel, :h, :w])
            padded[0, channel, :h, :w] -= 1
        heat = self.det.run(None, {"x": padded})[0][0, 0, :h, :w]
        return text_boxes(heat)

    def recognise(self, image, boxes):
        import numpy as np
        from PIL import Image

        texts, todo = {}, []
        for n, (x0, y0, x1, y1) in enumerate(boxes):
            crop = np.ascontiguousarray(image[y0:y1, x0:x1])
            key = (crop.shape, hashlib.blake2b(crop, digest_size=12).digest())
            if key in self.known:
                texts[n] = self.known[key]
                continue
            width = max(8, min(1600, round((x1 - x0) * ROW / (y1 - y0))))
            todo.append((-(-width // 160) * 160, n, key, Image.fromarray(crop).resize((width, ROW), Image.BILINEAR)))
        todo.sort(key=lambda t: t[0])
        while todo:
            wide = todo[0][0]
            batch = [t for t in todo[:BATCH] if t[0] == wide]
            todo = todo[len(batch):]
            block = np.zeros((len(batch), 3, ROW, wide), np.float32)
            for row, (_, _, _, strip) in enumerate(batch):
                pixels = np.asarray(strip, np.float32)[:, :, ::-1]
                block[row, :, :, :pixels.shape[1]] = ((pixels / 255 - 0.5) / 0.5).transpose(2, 0, 1)
            for (_, n, key, _), found in zip(batch, decode(self.rec.run(None, {"x": block})[0], self.letters)):
                if len(self.known) > CACHE:
                    self.known.clear()
                texts[n] = self.known[key] = found
        return [{"text": texts[n][0], "score": round(texts[n][1], 3), "box": box} for n, box in enumerate(boxes)
                if texts[n][0] and texts[n][1] >= TEXT_SCORE]

    def read(self, image):
        """(lines, stats) for a frame. Lines outside what changed since the last frame are kept as they were."""
        started = time.perf_counter()
        self.load()
        h, w = image.shape[:2]
        regions = changed_regions(self.frame, image)
        stats = {"whole": regions is None, "regions": 1 if regions is None else len(regions)}
        regions = [(0, 0, w, h)] if regions is None else grown(regions, self.lines, (w, h))
        kept = [line for line in self.lines if not any(overlaps(line["box"], r) for r in regions)] if not stats["whole"] else []
        fresh = []
        for x0, y0, x1, y1 in regions:
            boxes = [(x0 + a, y0 + b, x0 + c, y0 + d) for a, b, c, d in self.detect(image[y0:y1, x0:x1])]
            fresh += self.recognise(image, boxes)
        self.frame, self.lines = image, sorted(kept + fresh, key=lambda line: (line["box"][1], line["box"][0]))
        stats["read_ms"] = round((time.perf_counter() - started) * 1000, 1)
        stats["read_share"] = round(sum((r[2] - r[0]) * (r[3] - r[1]) for r in regions) / (w * h), 3)
        return self.lines, stats
