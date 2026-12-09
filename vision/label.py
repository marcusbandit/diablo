"""Labels saved room frames with large models, as the reference vision/bench.py scores against.

    python vision/label.py FRAMES REFERENCE.json [--weights DIR]

Runs in a throwaway venv with ultralytics (AGPL-3.0, never a dependency of the service), best on a
box with a GPU: YOLO26x pose and YOLO26x objects at 1280 pixels, keeping everything they score at
0.2 or more, so the bench can tell what they were sure of from what they were not. Frames already
in REFERENCE.json are skipped, so it can be run again as more frames come in. Frames and labels
stay off the repo.
"""

import argparse
import json
import time
from pathlib import Path


def label(model_pose, model_objects, path):
    pose = model_pose.predict(str(path), imgsz=1280, conf=0.2, verbose=False)[0]
    found = model_objects.predict(str(path), imgsz=1280, conf=0.2, verbose=False)[0]
    h, w = pose.orig_shape
    keypoints = pose.keypoints.data.tolist() if pose.keypoints is not None else []
    people = [
        {"box": [round(v, 4) for v in box], "score": round(score, 3),
         "keypoints": [[round(x / w, 4), round(y / h, 4), round(c, 3)] for x, y, c in kp]}
        for box, score, kp in zip(pose.boxes.xyxyn.tolist(), pose.boxes.conf.tolist(), keypoints)
    ]
    objects = [
        {"label": found.names[int(c)], "box": [round(v, 4) for v in box], "score": round(score, 3)}
        for box, score, c in zip(found.boxes.xyxyn.tolist(), found.boxes.conf.tolist(), found.boxes.cls.tolist())
    ]
    return {"people": people, "objects": objects}


def main():
    from ultralytics import YOLO

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("frames")
    parser.add_argument("reference")
    parser.add_argument("--weights", default=".", help="where yolo26x-pose.pt and yolo26x.pt are, or get downloaded")
    args = parser.parse_args()
    out = Path(args.reference)
    labels = json.loads(out.read_text()) if out.exists() else {}
    pose = YOLO(str(Path(args.weights) / "yolo26x-pose.pt"))
    objects = YOLO(str(Path(args.weights) / "yolo26x.pt"))
    todo = [f for f in sorted(Path(args.frames).glob("*.jpg")) if f.name not in labels]
    started = time.monotonic()
    for i, path in enumerate(todo, 1):
        labels[path.name] = label(pose, objects, path)
        if i % 50 == 0 or i == len(todo):
            out.write_text(json.dumps(labels))
            print(f"{i}/{len(todo)}, {(time.monotonic() - started) / i:.2f} s a frame", flush=True)


if __name__ == "__main__":
    main()
