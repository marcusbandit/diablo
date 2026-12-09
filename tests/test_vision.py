import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from vision import detector

W, H = 960, 540
BOX = (640 / 960, 0, 12)


def standing(cx=0.5, left_up=False, right_up=False, left_dx=0.0, right_dx=0.0):
    """Keypoints of a person facing the camera, as fractions; their left is on the picture's right."""
    kp = [[0.0, 0.0, 0.0] for _ in range(17)]

    def put(name, x, y):
        kp[detector.K[name]] = [cx + x, y, 0.9]

    put("nose", 0.0, 0.2)
    put("left_shoulder", 0.05, 0.3)
    put("right_shoulder", -0.05, 0.3)
    put("left_hip", 0.04, 0.55)
    put("right_hip", -0.04, 0.55)
    put("left_elbow", 0.08, 0.25 if left_up else 0.42)
    put("right_elbow", -0.08, 0.25 if right_up else 0.42)
    put("left_wrist", 0.08 + left_dx, 0.15 if left_up else 0.52)
    put("right_wrist", -0.08 + right_dx, 0.15 if right_up else 0.52)
    return kp


def raw_pose(people):
    """A (1, 56, N) pose output with one row per person in model pixels, the rest empty."""
    n = 8
    out = np.zeros((1, 56, n), dtype=np.float32)
    scale, px, py = BOX
    for i, (box, score, kp) in enumerate(people):
        x1, y1, x2, y2 = (box[0] * W * scale + px, box[1] * H * scale + py, box[2] * W * scale + px, box[3] * H * scale + py)
        out[0, :4, i] = [(x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1]
        out[0, 4, i] = score
        for k, (x, y, c) in enumerate(kp):
            out[0, 5 + 3 * k:8 + 3 * k, i] = [x * W * scale + px, y * H * scale + py, c]
    return out


class TestDecode(unittest.TestCase):
    def test_letterbox_fits_and_pads(self):
        image = np.zeros((540, 960, 3), dtype=np.uint8)
        tensor, (scale, px, py) = detector.letterbox(image, 640, 384)
        self.assertEqual(tensor.shape, (1, 3, 384, 640))
        self.assertAlmostEqual(scale, 640 / 960)
        self.assertEqual((px, py), (0, 12))
        self.assertAlmostEqual(float(tensor[0, 0, 0, 0]), 114 / 255, places=5)
        self.assertEqual(float(tensor[0, 0, 100, 100]), 0.0)

    def test_people_come_back_as_fractions(self):
        kp = standing(0.3)
        out = raw_pose([((0.2, 0.1, 0.4, 0.9), 0.9, kp), ((0.21, 0.1, 0.41, 0.9), 0.6, kp), ((0.7, 0.2, 0.9, 0.8), 0.2, kp)])
        people = detector.decode_pose(out, BOX, (W, H))
        self.assertEqual(len(people), 1)
        self.assertEqual([round(v, 3) for v in people[0]["box"]], [0.2, 0.1, 0.4, 0.9])
        nose = people[0]["keypoints"][detector.K["nose"]]
        self.assertAlmostEqual(nose[0], 0.3, places=3)
        self.assertAlmostEqual(nose[1], 0.2, places=3)

    def test_objects_leave_people_out(self):
        out = np.zeros((1, 84, 4), dtype=np.float32)
        out[0, :4, 0] = [320, 192, 100, 100]
        out[0, 4 + detector.LABELS.index("cup"), 0] = 0.8
        out[0, :4, 1] = [100, 100, 50, 80]
        out[0, 4 + detector.LABELS.index("person"), 1] = 0.9
        found = detector.decode_objects(out, BOX, (W, H))
        self.assertEqual([o["label"] for o in found], ["cup"])
        self.assertAlmostEqual(found[0]["score"], 0.8, places=5)

    def test_nothing_seen(self):
        self.assertEqual(detector.decode_pose(np.zeros((1, 56, 5), dtype=np.float32), BOX, (W, H)), [])
        self.assertEqual(detector.decode_objects(np.zeros((1, 84, 5), dtype=np.float32), BOX, (W, H)), [])


class TestSettings(unittest.TestCase):
    def test_fps_stays_in_reason(self):
        from vision import service

        self.assertEqual(service.Settings({"DIABLO_VISION_FPS": "0"}).fps, 0.5)
        self.assertEqual(service.Settings({"DIABLO_VISION_FPS": "500"}).fps, 30.0)
        self.assertEqual(service.Settings({}).fps, 8.0)


class TestGestures(unittest.TestCase):
    def person(self, kp, box=(0.4, 0.1, 0.6, 0.9)):
        return {"box": list(box), "score": 0.9, "keypoints": kp}

    def test_hand_up_by_the_persons_own_side(self):
        self.assertTrue(detector.hand_up(standing(left_up=True), "left"))
        self.assertFalse(detector.hand_up(standing(left_up=True), "right"))
        self.assertFalse(detector.hand_up(standing(), "left"))

    def test_unseen_joints_are_no_gesture(self):
        kp = standing(left_up=True)
        kp[detector.K["left_wrist"]][2] = 0.1
        self.assertFalse(detector.hand_up(kp, "left"))

    def test_a_raised_hand_has_to_hold(self):
        tracker = detector.Tracker()
        first = tracker.step([self.person(standing(right_up=True))], 0.0)
        self.assertEqual(first[0]["gestures"], [])
        later = tracker.step([self.person(standing(right_up=True))], 0.3)
        self.assertEqual(later[0]["gestures"], ["hand_up_right"])
        both = tracker.step([self.person(standing(left_up=True, right_up=True))], 0.6)
        self.assertIn("hand_up_right", both[0]["gestures"])
        self.assertNotIn("both_hands_up", both[0]["gestures"])
        both = tracker.step([self.person(standing(left_up=True, right_up=True))], 0.9)
        self.assertEqual(both[0]["gestures"], ["both_hands_up", "hand_up_left", "hand_up_right"])
        down = tracker.step([self.person(standing())], 1.0)
        self.assertEqual(down[0]["gestures"], [])

    def test_wave(self):
        tracker = detector.Tracker()
        t, out = 0.0, None
        for dx in (0.0, 0.04, 0.0, -0.04, 0.0, 0.04, 0.0, -0.04):
            out = tracker.step([self.person(standing(left_up=True, left_dx=dx))], t)
            t += 0.125
        self.assertIn("wave_left", out[0]["gestures"])
        still = detector.Tracker()
        for i in range(8):
            out = still.step([self.person(standing(left_up=True))], i * 0.125)
        self.assertNotIn("wave_left", out[0]["gestures"])

    def test_ids_follow_people_and_are_forgotten(self):
        tracker = detector.Tracker(forget_s=1.0)
        a, b = self.person(standing(0.2), (0.1, 0.1, 0.3, 0.9)), self.person(standing(0.7), (0.6, 0.1, 0.8, 0.9))
        ids = [p["id"] for p in tracker.step([a, b], 0.0)]
        moved = self.person(standing(0.72), (0.62, 0.1, 0.82, 0.9))
        again = {tuple(p["box"]): p["id"] for p in tracker.step([moved, a], 0.1)}
        self.assertEqual(again[(0.1, 0.1, 0.3, 0.9)], ids[0])
        self.assertEqual(again[(0.62, 0.1, 0.82, 0.9)], ids[1])
        tracker.step([], 2.0)
        self.assertNotIn(ids[0], [p["id"] for p in tracker.step([a], 2.1)])

    def test_rounding_keeps_the_shape(self):
        self.assertEqual(detector.rounded({"a": [0.123456, {"b": 1.98765}], "c": 3}), {"a": [0.123, {"b": 1.988}], "c": 3})


if __name__ == "__main__":
    unittest.main()
