"""Scores the detector against reference labels on saved room frames, docs/camera.md "Measuring".

    python -m vision.bench FRAMES REFERENCE.json --pose P.onnx --objects O.onnx [--held-out]

FRAMES is a directory of JPEGs named by their unix time; REFERENCE.json maps each file name to
the people and objects a large model found in it (vision/label.py). Each candidate runs through
the same decoding, thresholds and tracker as diablo-vision. A reference finding scored at
STRONG or more must be found; one between WEAK and STRONG is allowed but not required, so a
candidate is neither paid nor fined for what even the large model was unsure of. Frames and
labels stay on the box the camera hangs on and never go in the repo.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np

from vision import detector, service

STRONG = 0.5
WEAK = 0.2
MATCH_IOU = 0.5
SIGMAS = np.array([0.26, 0.25, 0.25, 0.35, 0.35, 0.79, 0.79, 0.72, 0.72, 0.62, 0.62, 1.07, 1.07, 0.87, 0.87, 0.89, 0.89]) / 10.0
BLOCK_S = 300


def held_out(name):
    """Every third five minute block of frames is held out, so both halves see every hour and light."""
    return int(float(Path(name).stem) // BLOCK_S) % 3 == 0


def box_iou(a, b):
    return float(detector.iou(np.array(a), np.array([b]))[0])


def match(found, reference, same=lambda f, r: True):
    """Greedy matching by IoU: (pairs, misses, false finds) with weak references as don't care."""
    strong = [r for r in reference if r["score"] >= STRONG]
    weak = [r for r in reference if WEAK <= r["score"] < STRONG]
    pairs, used, false = [], set(), 0
    for f in sorted(found, key=lambda f: -f["score"]):
        best, best_iou = None, MATCH_IOU
        for i, r in enumerate(strong):
            if i not in used and same(f, r):
                overlap = box_iou(f["box"], r["box"])
                if overlap >= best_iou:
                    best, best_iou = i, overlap
        if best is not None:
            used.add(best)
            pairs.append((f, strong[best]))
        elif not any(same(f, r) and box_iou(f["box"], r["box"]) >= MATCH_IOU for r in weak):
            false += 1
    return pairs, len(strong) - len(used), false


def oks(found, reference, size):
    """COCO object keypoint similarity of one person against the reference, in pixels of the frame."""
    w, h = size
    kp, ref = np.array(found["keypoints"]), np.array(reference["keypoints"])
    seen = ref[:, 2] >= STRONG
    if not seen.any():
        return None
    x1, y1, x2, y2 = reference["box"]
    area = max((x2 - x1) * w * (y2 - y1) * h, 1.0)
    d2 = ((kp[:, 0] - ref[:, 0]) * w) ** 2 + ((kp[:, 1] - ref[:, 1]) * h) ** 2
    e = d2 / (2 * area * (2 * SIGMAS) ** 2 + 1e-9)
    return float(np.mean(np.exp(-e[seen])))


def hands(person):
    return {side for side in ("left", "right") if detector.hand_up(person["keypoints"], side)}


class Tally:
    def __init__(self):
        self.n = {"people_found": 0, "people_missed": 0, "people_false": 0, "objects_found": 0, "objects_missed": 0,
                  "objects_false": 0, "hands_true": 0, "hands_false": 0, "hands_missed": 0, "frames": 0}
        self.oks = []
        self.ms = []

    def add(self, people, objects, ref, size):
        self.n["frames"] += 1
        pairs, missed, false = match(people, ref["people"])
        self.n["people_found"] += len(pairs)
        self.n["people_missed"] += missed
        self.n["people_false"] += false
        for f, r in pairs:
            score = oks(f, r, size)
            if score is not None:
                self.oks.append(score)
        wanted = {(id(r), side) for r in ref["people"] if r["score"] >= STRONG for side in hands(r)}
        raised = {(id(r), side) for f, r in pairs for side in hands(f)}
        raised |= {(id(f), side) for f in people if all(f is not p for p, _ in pairs) for side in hands(f)}
        self.n["hands_true"] += len(raised & wanted)
        self.n["hands_false"] += len(raised - wanted)
        self.n["hands_missed"] += len(wanted - raised)
        objects = [o for o in objects if o["label"] != "person"]
        refs = [o for o in ref["objects"] if o["label"] != "person"]
        pairs, missed, false = match(objects, refs, lambda f, r: f["label"] == r["label"])
        self.n["objects_found"] += len(pairs)
        self.n["objects_missed"] += missed
        self.n["objects_false"] += false

    def report(self):
        n = self.n

        def ratio(a, b):
            return round(a / b, 3) if b else None

        return {
            "frames": n["frames"],
            "people_recall": ratio(n["people_found"], n["people_found"] + n["people_missed"]),
            "people_precision": ratio(n["people_found"], n["people_found"] + n["people_false"]),
            "keypoint_oks": round(float(np.mean(self.oks)), 3) if self.oks else None,
            "hand_up_false_per_100_frames": round(100 * n["hands_false"] / max(n["frames"], 1), 1),
            "hand_up_missed": n["hands_missed"],
            "objects_recall": ratio(n["objects_found"], n["objects_found"] + n["objects_missed"]),
            "objects_precision": ratio(n["objects_found"], n["objects_found"] + n["objects_false"]),
            "pose_ms": round(float(np.median(self.ms)), 1) if self.ms else None,
            "counts": n,
        }


def session(path, threads):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def run(frames, reference, pose, objects, threads=2, held=None, pose_threshold=0.45, object_threshold=0.4, keypoints=0.4):
    labels = json.loads(Path(reference).read_text())
    names = sorted(n for n in labels if (Path(frames) / n).exists() and (held is None or held_out(n) == held))
    pose_s = session(pose, threads)
    objects_s = session(objects, threads) if objects else None
    tally = Tally()
    for name in names:
        jpeg = (Path(frames) / name).read_bytes()
        tensor, box, size = service.decode(jpeg, service.Models.size(pose_s))
        started = time.perf_counter()
        people = detector.decode_pose(service.Models.run(pose_s, tensor), box, size, threshold=pose_threshold, keypoints=keypoints)
        tally.ms.append((time.perf_counter() - started) * 1000)
        found = []
        if objects_s is not None:
            if service.Models.size(objects_s) != service.Models.size(pose_s):
                tensor, box, size = service.decode(jpeg, service.Models.size(objects_s))
            found = detector.decode_objects(service.Models.run(objects_s, tensor), box, size, threshold=object_threshold)
        tally.add(people, found, labels[name], size)
    return tally.report()


def steadiness(frames, pose, threads=2, pose_threshold=0.45, keypoints=0.4, tracker=None):
    """Runs the tracker over a clip of consecutive frames, as diablo-vision does live.

    Counts what flickers: frames where the number of people differs from the clip's usual number,
    new person ids after the first, gestures that fired, and how far the keypoints the model is
    sure of move between frames (jitter_px, in pixels of the frame). On a clip of someone sitting
    still with their hands down, the first three should be zero and the jitter small.
    """
    names = sorted(Path(frames).glob("*.jpg"), key=lambda p: float(p.stem))
    pose_s = session(pose, threads)
    tracker = tracker or detector.Tracker()
    counts, ids, fired, moves, before = [], set(), {}, [], {}
    for path in names:
        jpeg = path.read_bytes()
        tensor, box, size = service.decode(jpeg, service.Models.size(pose_s))
        people = detector.decode_pose(service.Models.run(pose_s, tensor), box, size, threshold=pose_threshold, keypoints=keypoints)
        people = tracker.step(people, float(path.stem))
        counts.append(len(people))
        ids |= {p["id"] for p in people}
        for p in people:
            kp = np.array(p["keypoints"])
            if p["id"] in before:
                old = before[p["id"]]
                sure = (kp[:, 2] >= STRONG) & (old[:, 2] >= STRONG)
                if sure.any():
                    moves.append(float(np.mean(np.hypot((kp[sure, 0] - old[sure, 0]) * size[0], (kp[sure, 1] - old[sure, 1]) * size[1]))))
            before[p["id"]] = kp
        for p in people:
            for g in p["gestures"]:
                fired[g] = fired.get(g, 0) + 1
    usual = max(set(counts), key=counts.count) if counts else 0
    return {"frames": len(counts), "usual_people": usual, "frames_off": sum(c != usual for c in counts),
            "new_ids": max(len(ids) - usual, 0), "gesture_frames": fired,
            "jitter_px": round(float(np.median(moves)), 2) if moves else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("frames")
    parser.add_argument("reference")
    parser.add_argument("--pose", required=True)
    parser.add_argument("--objects")
    parser.add_argument("--threads", type=int, default=2)
    split = parser.add_mutually_exclusive_group()
    split.add_argument("--held-out", action="store_true", help="only the held out frames")
    split.add_argument("--train", action="store_true", help="only the frames that are not held out")
    parser.add_argument("--pose-threshold", type=float, default=0.45)
    parser.add_argument("--object-threshold", type=float, default=0.4)
    parser.add_argument("--keypoints", type=float, default=0.4, help="drop people whose keypoints average under this confidence")
    parser.add_argument("--clip", action="store_true", help="FRAMES is a clip of consecutive frames: measure what flickers")
    args = parser.parse_args()
    if args.clip:
        print(json.dumps(steadiness(args.frames, args.pose, args.threads, args.pose_threshold, args.keypoints), indent=1))
        return
    held = True if args.held_out else False if args.train else None
    out = run(args.frames, args.reference, args.pose, args.objects, args.threads, held, args.pose_threshold, args.object_threshold, args.keypoints)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
