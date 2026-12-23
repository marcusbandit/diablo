import io
import json
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from camera import server

FAKE_FFMPEG = r"""#!/usr/bin/env python3
import sys, time
out = sys.stdout.buffer
n = 0
while True:
    n += 1
    jpeg = b"\xff\xd8" + str(n).encode() + b"\xff\xd9"
    out.write(b"--ffmpeg\r\nContent-type: image/jpeg\r\nContent-length: %d\r\n\r\n" % len(jpeg) + jpeg + b"\r\n")
    out.flush()
    time.sleep(0.02)
"""


def part(data):
    return b"--ffmpeg\r\nContent-type: image/jpeg\r\nContent-length: %d\r\n\r\n" % len(data) + data + b"\r\n"


class TestPieces(unittest.TestCase):
    def test_reads_each_jpeg_by_length(self):
        tricky = b"\xff\xd8a\r\n--ffmpeg\r\n\xff\xd9"
        stream = io.BytesIO(part(b"\xff\xd8one\xff\xd9") + part(tricky) + part(b"\xff\xd8cut")[:-6])
        self.assertEqual(list(server.read_parts(stream)), [b"\xff\xd8one\xff\xd9", tricky])

    def test_passes_through_unless_turned_or_shrunk(self):
        flat = server.ffmpeg_args(server.Settings({"DIABLO_CAMERA_DEVICE": "/dev/cam", "DIABLO_CAMERA_VIEW": "0"}))
        self.assertIn("copy", flat)
        self.assertNotIn("-vf", flat)
        self.assertEqual(flat[flat.index("-i") + 1], "/dev/cam")
        turned = server.ffmpeg_args(server.Settings({"DIABLO_CAMERA_ROTATE": "180", "DIABLO_CAMERA_VIEW": "1280"}))
        self.assertEqual(turned[turned.index("-vf") + 1], "hflip,vflip")
        side = server.ffmpeg_args(server.Settings({"DIABLO_CAMERA_ROTATE": "-90", "DIABLO_CAMERA_VIEW": "1280"}))
        self.assertEqual(side[side.index("-vf") + 1], "transpose=2")
        self.assertEqual(flat[flat.index("-fps_mode") + 1], "passthrough")

    def test_view_is_shrunk_and_lifted(self):
        plain = server.Settings({})
        self.assertEqual(server.view_size(plain), (960, 540))
        args = server.ffmpeg_args(plain)
        self.assertEqual(args[args.index("-vf") + 1], "scale=960:540")
        side = server.Settings({"DIABLO_CAMERA_ROTATE": "90", "DIABLO_CAMERA_VIEW": "640", "DIABLO_CAMERA_GAMMA": "1.3"})
        self.assertEqual(server.view_size(side), (360, 640))
        args = server.ffmpeg_args(side)
        self.assertEqual(args[args.index("-vf") + 1], "transpose=1,scale=360:640,eq=gamma=1.3")

    def test_camera_controls(self):
        self.assertEqual(server.controls_args(server.Settings({})), [])
        s = server.Settings({"DIABLO_CAMERA_DEVICE": "/dev/cam", "DIABLO_CAMERA_CONTROLS": "brightness=30, focus_automatic_continuous=0,focus_absolute=9"})
        self.assertEqual(server.controls_args(s), [
            ["v4l2-ctl", "-d", "/dev/cam", "-c", "brightness=30"],
            ["v4l2-ctl", "-d", "/dev/cam", "-c", "focus_automatic_continuous=0"],
            ["v4l2-ctl", "-d", "/dev/cam", "-c", "focus_absolute=9"],
        ])

    def test_the_device_group_opens_a_camera_the_seat_let_go(self):
        args, device = ["ffmpeg", "-i", "/dev/a cam"], "/dev/a cam"
        has, group = {"newgrp"}, mock.Mock(gr_mem=["me"], gr_name="video")
        with mock.patch.object(server.os, "stat"), mock.patch.object(server.os, "access", return_value=False) as access, \
                mock.patch.object(server.pwd, "getpwuid", return_value=mock.Mock(pw_name="me")), \
                mock.patch.object(server.grp, "getgrgid", return_value=group), \
                mock.patch.object(server.shutil, "which", side_effect=lambda name: name in has):
            self.assertEqual(server.in_group(args, device), ["newgrp", "-c", "exec ffmpeg -i '/dev/a cam'", "video"])
            has.add("sg")
            self.assertEqual(server.in_group(args, device), ["sg", "video", "-c", "exec ffmpeg -i '/dev/a cam'"])
            has.clear()
            self.assertEqual(server.in_group(args, device), args)
            has.add("sg")
            group.gr_mem = ["someone"]
            self.assertEqual(server.in_group(args, device), args)
            group.gr_mem = ["me"]
            access.return_value = True
            self.assertEqual(server.in_group(args, device), args)

    def test_own_box_only(self):
        self.assertTrue(server.own("127.0.0.1", "100.64.0.7"))
        self.assertTrue(server.own("100.64.0.7", "100.64.0.7"))
        self.assertFalse(server.own("100.64.0.8", "100.64.0.7"))

    def test_odd_rotation_is_refused(self):
        with self.assertRaises(ValueError):
            server.Settings({"DIABLO_CAMERA_ROTATE": "45"})

    def test_tailnet_and_loopback_only(self):
        for ok in ("100.64.0.7", "100.64.0.250", "127.0.0.1", "::1", "::ffff:100.64.0.7"):
            self.assertTrue(server.allowed(ok), ok)
        for no in ("198.51.100.5", "10.0.0.2", "8.8.8.8", "100.128.0.1", "100.63.255.1", "fe80::1%wlan0", "nonsense"):
            self.assertFalse(server.allowed(no), no)


class TestClose(unittest.TestCase):
    def test_a_closed_camera_ends_its_loops_even_with_sleep_patched(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = server.Settings({"DIABLO_CAMERA_DEVICE": str(Path(tmp) / "video0"),
                                        "DIABLO_CAMERA_POWER_FILE": str(Path(tmp) / "power.json")})
            with mock.patch("time.sleep") as sleep:
                camera = server.Camera(settings)
                camera.close()
                for loop in camera.loops:
                    loop.join(5)
            self.assertFalse(any(loop.is_alive() for loop in camera.loops))
            self.assertLess(sleep.call_count, 5)


class TestService(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        fake = self.dir / "ffmpeg"
        fake.write_text(FAKE_FFMPEG)
        fake.chmod(0o755)
        self.device = self.dir / "video0"
        self.device.touch()
        settings = server.Settings({
            "DIABLO_CAMERA_DEVICE": str(self.device),
            "DIABLO_CAMERA_FFMPEG": str(fake),
            "DIABLO_CAMERA_IDLE_S": "0.5",
            "DIABLO_CAMERA_POWER_FILE": str(self.dir / "power.json"),
        })
        self.settings = settings
        self.camera = server.Camera(settings)
        self.addCleanup(self.camera.close)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.handler_for(self.camera))
        httpd.daemon_threads = True
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def get(self, path):
        with urllib.request.urlopen(self.url + path, timeout=10) as response:
            return response.status, dict(response.headers), response.read()

    def test_idle_until_asked_then_frames_then_dark_again(self):
        self.assertEqual(json.loads(self.get("/health")[2])["state"], "idle")
        self.assertIsNone(self.camera.proc)
        status, headers, body = self.get("/frame.jpg")
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"\xff\xd8"))
        first = int(headers["X-Camera-Frame"])
        _, headers, _ = self.get(f"/frame.jpg?after={first}")
        self.assertGreater(int(headers["X-Camera-Frame"]), first)
        self.assertEqual(json.loads(self.get("/health")[2])["state"], "live")
        for _ in range(60):
            if json.loads(self.get("/health")[2])["state"] == "idle":
                break
            threading.Event().wait(0.1)
        self.assertEqual(json.loads(self.get("/health")[2])["state"], "idle")
        self.assertIsNone(self.camera.proc)

    def test_stream_keeps_it_on(self):
        with urllib.request.urlopen(self.url + "/stream.mjpg", timeout=10) as response:
            self.assertIn("multipart/x-mixed-replace", response.headers["Content-Type"])
            chunk = response.read(4096)
            self.assertIn(b"--diablo-frame", chunk)
            threading.Event().wait(1.0)
            self.assertEqual(self.camera.status()["readers"], 1)
            self.assertIsNotNone(self.camera.proc)

    def post(self, path, body):
        request = urllib.request.Request(self.url + path, data=body, method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())

    def test_vision_is_kept_and_rides_on_the_stream(self):
        self.assertEqual(json.loads(self.get("/vision")[2]), {"state": "none"})
        status, out = self.post("/vision", json.dumps({"people": [{"id": 1}], "gestures": []}).encode())
        self.assertEqual((status, out["seq"]), (200, 1))
        seen = json.loads(self.get("/vision")[2])
        self.assertEqual((seen["state"], seen["seq"], seen["people"]), ("seen", 1, [{"id": 1}]))
        self.assertEqual(json.loads(self.get("/vision?after=1&wait=0.2")[2]), {"state": "none"})
        with urllib.request.urlopen(self.url + "/stream.mjpg", timeout=10) as response:
            parts = []
            for _ in range(3):
                head = b""
                while not head.endswith(b"\r\n\r\n"):
                    head += response.read(1)
                lines = dict(l.split(": ", 1) for l in head.decode().strip().split("\r\n")[1:])
                response.read(int(lines["Content-Length"]) + 2)
                parts.append(lines)
        self.assertEqual(json.loads(parts[0]["X-Vision"])["people"], [{"id": 1}])
        self.assertNotIn("X-Vision", parts[1])
        self.assertLess(int(parts[0]["X-Camera-Frame"]), int(parts[1]["X-Camera-Frame"]))
        self.assertIsNotNone(json.loads(self.get("/health")[2])["vision_age_s"])

    def test_vision_refuses_junk(self):
        for body in (b"[1, 2]", b"not json", b"x" * (server.VISION_MAX_BYTES + 1)):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post("/vision", body)
            self.assertEqual(caught.exception.code, 400)

    def test_stream_keeps_to_its_rate(self):
        with urllib.request.urlopen(self.url + "/stream.mjpg?fps=5", timeout=10) as response:
            response.read(1)
            t0 = time.monotonic()
            got = 0
            while time.monotonic() - t0 < 1.0:
                if b"X-Camera-Frame" in response.readline():
                    got += 1
        self.assertLessEqual(got, 7)
        self.assertGreaterEqual(got, 3)

    def test_unplugged_says_so(self):
        self.device.unlink()
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/frame.jpg?wait=4")
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(json.loads(caught.exception.read())["state"], "no_camera")

    def test_turned_off_lets_the_device_go_and_stays_dark_until_on(self):
        with urllib.request.urlopen(self.url + "/stream.mjpg", timeout=10) as stream:
            self.assertIn(b"--diablo-frame", stream.read(4096))
            self.post("/vision", json.dumps({"people": [{"id": 1}]}).encode())
            status, out = self.post("/power", b'{"on": false}')
            self.assertEqual((status, out["state"], out["on"]), (200, "off", False))
            for _ in range(40):
                if self.camera.proc is None:
                    break
                threading.Event().wait(0.1)
            self.assertIsNone(self.camera.proc)
        self.assertEqual(json.loads(self.get("/vision")[2]), {"state": "none"})
        for path in ("/stream.mjpg", "/frame.jpg?wait=2"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.get(path)
            self.assertEqual(caught.exception.code, 503)
            self.assertEqual(json.loads(caught.exception.read())["state"], "off")
        threading.Event().wait(1.2)
        self.assertIsNone(self.camera.proc)
        self.assertEqual(json.loads((self.dir / "power.json").read_text())["on"], False)
        again = server.Camera(self.settings)
        self.addCleanup(again.close)
        self.assertEqual(again.status()["state"], "off")
        status, out = self.post("/power", b'{"on": true}')
        self.assertEqual((out["state"], out["on"]), ("idle", True))
        status, _, body = self.get("/frame.jpg?wait=8")
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"\xff\xd8"))

    def test_power_wants_a_yes_or_no(self):
        for body in (b'{"on": "no"}', b"[]", b"junk"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post("/power", body)
            self.assertEqual(caught.exception.code, 400)
        self.assertEqual(self.camera.status()["on"], True)

    def test_a_broken_capture_is_tried_again(self):
        real = server.read_parts
        calls = []

        def breaks_once(stream):
            calls.append(1)
            if len(calls) == 1:
                raise ValueError("odd part")
            return real(stream)

        with mock.patch.object(server, "read_parts", breaks_once):
            status, _, body = self.get("/frame.jpg?wait=8")
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"\xff\xd8"))
        self.assertGreaterEqual(len(calls), 2)

    def test_a_capture_that_breaks_late_is_still_tried_again(self):
        real = server.read_parts
        calls = []

        def breaks_late_once(stream):
            calls.append(1)
            if len(calls) == 1:
                time.sleep(1.5)
                raise ValueError("odd part")
            return real(stream)

        with mock.patch.object(server, "read_parts", breaks_late_once):
            status, _, body = self.get("/frame.jpg?wait=8")
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"\xff\xd8"))

    def test_a_break_from_before_an_idle_spell_does_not_count(self):
        real = server.read_parts
        calls = []

        def breaks_twice(stream):
            calls.append(1)
            if len(calls) <= 2:
                time.sleep(1.5)
                raise ValueError("odd part")
            return real(stream)

        with mock.patch.object(server, "read_parts", breaks_twice):
            self.assertIsNone(self.camera.frame(timeout=1.2))
            time.sleep(3)
            self.assertEqual(len(calls), 1)
            self.assertIsNotNone(self.camera.frame(timeout=8))

    def test_the_retry_keeps_saying_what_broke(self):
        self.settings.idle_s = 0.05
        calls = []
        answered = threading.Event()
        self.addCleanup(answered.set)

        def held_second(stream):
            calls.append(1)
            if len(calls) > 1:
                answered.wait(10)
            raise ValueError("odd part")

        with mock.patch.object(server, "read_parts", held_second):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.get("/frame.jpg?wait=4")
        told = json.loads(caught.exception.read())
        self.assertEqual(told["state"], "starting")
        self.assertIn("odd part", told["detail"])

    def test_a_capture_that_keeps_breaking_is_given_up_on(self):
        with mock.patch.object(server, "read_parts", side_effect=ValueError("odd part")):
            began = time.monotonic()
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.get("/frame.jpg?wait=9")
            took = time.monotonic() - began
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(json.loads(caught.exception.read())["state"], "failed")
        self.assertLess(took, 8)


if __name__ == "__main__":
    unittest.main()
