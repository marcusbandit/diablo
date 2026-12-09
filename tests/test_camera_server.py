import io
import json
import sys
import tempfile
import threading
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

    def test_passes_through_unless_turned(self):
        flat = server.ffmpeg_args(server.Settings({"DIABLO_CAMERA_DEVICE": "/dev/cam"}))
        self.assertIn("copy", flat)
        self.assertNotIn("-vf", flat)
        self.assertEqual(flat[flat.index("-i") + 1], "/dev/cam")
        turned = server.ffmpeg_args(server.Settings({"DIABLO_CAMERA_ROTATE": "180"}))
        self.assertEqual(turned[turned.index("-vf") + 1], "hflip,vflip")
        side = server.ffmpeg_args(server.Settings({"DIABLO_CAMERA_ROTATE": "-90"}))
        self.assertEqual(side[side.index("-vf") + 1], "transpose=2")

    def test_odd_rotation_is_refused(self):
        with self.assertRaises(ValueError):
            server.Settings({"DIABLO_CAMERA_ROTATE": "45"})

    def test_tailnet_and_loopback_only(self):
        for ok in ("100.64.0.7", "100.64.0.250", "127.0.0.1", "::1", "::ffff:100.64.0.7"):
            self.assertTrue(server.allowed(ok), ok)
        for no in ("198.51.100.5", "10.0.0.2", "8.8.8.8", "100.128.0.1", "100.63.255.1", "fe80::1%wlan0", "nonsense"):
            self.assertFalse(server.allowed(no), no)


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
        })
        self.camera = server.Camera(settings)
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

    def test_unplugged_says_so(self):
        self.device.unlink()
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get("/frame.jpg?wait=4")
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(json.loads(caught.exception.read())["state"], "no_camera")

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


if __name__ == "__main__":
    unittest.main()
