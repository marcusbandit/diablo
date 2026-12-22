import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import tools
from hub.parts.camera import camera
from tests.test_hub_api import HEADERS, ApiCase

JPEG = b"\xff\xd8fake\xff\xd9"


def transport(handler):
    return mock.patch.object(camera, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))


class CameraCase(ApiCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict("os.environ", {"DIABLO_CAMERA_URL": "http://camerabox.example.com:8759/"})
        env.start()
        self.addCleanup(env.stop)

    def test_needs_the_token(self):
        self.assertEqual(self.client.get("/v1/camera").status_code, 403)
        self.assertEqual(self.client.get("/v1/camera/frame").status_code, 403)

    def test_status_passes_through_with_the_host(self):
        def handler(request):
            self.assertEqual(str(request.url), "http://camerabox.example.com:8759/health")
            return httpx.Response(200, json={"state": "idle", "rotate": 180})

        with transport(handler):
            out = self.client.get("/v1/camera", headers=HEADERS).json()
        self.assertEqual(out, {"state": "idle", "rotate": 180, "host": "camerabox"})

    def test_a_box_that_does_not_answer_is_away(self):
        def handler(request):
            raise httpx.ConnectError("refused", request=request)

        with transport(handler):
            out = self.client.get("/v1/camera", headers=HEADERS).json()
        self.assertEqual(out["state"], "away")
        self.assertEqual(out["host"], "camerabox")

    def test_frame_is_the_jpeg(self):
        def handler(request):
            self.assertEqual(request.url.params.get("after"), "7")
            return httpx.Response(200, content=JPEG, headers={"Content-Type": "image/jpeg", "X-Camera-Frame": "8"})

        with transport(handler):
            response = self.client.get("/v1/camera/frame?after=7", headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, JPEG)
        self.assertEqual(response.headers["x-camera-frame"], "8")
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_no_frame_says_why(self):
        def handler(request):
            return httpx.Response(503, json={"state": "no_camera", "detail": "unplugged"})

        with transport(handler):
            response = self.client.get("/v1/camera/frame", headers=HEADERS)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["state"], "no_camera")

    def test_an_answer_that_is_not_a_status_is_a_failure(self):
        def handler(request):
            return httpx.Response(403, json={"detail": "tailnet only"})

        with transport(handler):
            response = self.client.get("/v1/camera/frame", headers=HEADERS)
            status = self.client.get("/v1/camera", headers=HEADERS)
        self.assertEqual(response.json()["state"], "failed")
        self.assertEqual(response.json()["detail"], "the camera answered 403")
        self.assertEqual(status.json()["state"], "away")

    def test_frame_from_an_away_box(self):
        def handler(request):
            raise httpx.ConnectTimeout("slow", request=request)

        with transport(handler):
            response = self.client.get("/v1/camera/frame", headers=HEADERS)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["state"], "away")


    def test_stream_relays_frames_with_what_was_seen(self):
        vision = json.dumps({"seq": 1, "people": [{"id": 1}]}, separators=(",", ":"))
        body = upstream_part(b"\xff\xd8one\xff\xd9", 7, vision) + upstream_part(b"\xff\xd8two\xff\xd9", 8)

        def handler(request):
            self.assertEqual(request.url.path, "/stream.mjpg")
            self.assertEqual(request.url.params.get("fps"), "12")
            return httpx.Response(200, content=body, headers={"Content-Type": "multipart/x-mixed-replace; boundary=diablo-frame"})

        with transport(handler):
            response = self.client.get("/v1/camera/stream?fps=12", headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("multipart/x-mixed-replace"))
        got = asyncio.run(collect(response.content))
        self.assertEqual(got[-1][1], b"\xff\xd8two\xff\xd9")
        self.assertEqual(got[-1][0]["x-camera-frame"], "8")
        self.assertEqual(json.loads(got[0][0]["x-vision"])["people"], [{"id": 1}])
        self.assertEqual(sum("x-vision" in headers for headers, _ in got), 1)

    def test_stream_without_a_camera_says_why(self):
        calls = []

        def handler(request):
            calls.append(request.url.path)
            if request.url.path == "/stream.mjpg":
                return httpx.Response(200, content=b"", headers={"Content-Type": "multipart/x-mixed-replace; boundary=diablo-frame"})
            return httpx.Response(200, json={"state": "no_camera", "detail": "unplugged"})

        with transport(handler):
            response = self.client.get("/v1/camera/stream", headers=HEADERS)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["state"], "no_camera")
        self.assertEqual(calls, ["/stream.mjpg", "/health"])

    def test_stream_from_an_away_box(self):
        def handler(request):
            raise httpx.ConnectError("refused", request=request)

        with transport(handler):
            response = self.client.get("/v1/camera/stream", headers=HEADERS)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["state"], "away")

    def test_power_goes_to_the_camera_box(self):
        def handler(request):
            self.assertEqual((request.method, str(request.url)), ("POST", "http://camerabox.example.com:8759/power"))
            self.assertEqual(json.loads(request.content), {"on": False})
            return httpx.Response(200, json={"state": "off", "on": False})

        with transport(handler):
            response = self.client.post("/v1/camera/power", headers=HEADERS, json={"on": False})
        self.assertEqual(response.json(), {"state": "off", "on": False, "host": "camerabox"})
        self.assertEqual(self.client.post("/v1/camera/power", json={"on": False}).status_code, 403)
        with transport(handler):
            self.assertEqual(self.client.post("/v1/camera/power", headers=HEADERS, json={"on": "no"}).status_code, 422)

    def test_power_from_an_away_box(self):
        def handler(request):
            raise httpx.ConnectError("refused", request=request)

        with transport(handler):
            out = self.client.post("/v1/camera/power", headers=HEADERS, json={"on": True}).json()
        self.assertEqual(out["state"], "away")

    def test_vision_passes_through(self):
        def handler(request):
            self.assertEqual(request.url.path, "/vision")
            self.assertEqual(request.url.params.get("after"), "3")
            self.assertEqual(request.url.params.get("wait"), "15")
            return httpx.Response(200, json={"state": "seen", "seq": 4, "gestures": [{"person": 1, "name": "wave_left"}]})

        with transport(handler):
            out = self.client.get("/v1/camera/vision?after=3&wait=99", headers=HEADERS).json()
        self.assertEqual(out["gestures"], [{"person": 1, "name": "wave_left"}])
        self.assertEqual(out["host"], "camerabox")
        self.assertEqual(self.client.get("/v1/camera/vision").status_code, 403)


def upstream_part(jpeg, frame, vision=None):
    head = f"--diablo-frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\nX-Camera-Frame: {frame}\r\n"
    if vision:
        head += f"X-Vision: {vision}\r\n"
    return head.encode() + b"\r\n" + jpeg + b"\r\n"


async def collect(data):
    async def chunks():
        for i in range(0, len(data), 5):
            yield data[i:i + 5]

    return [item async for item in camera.parts(chunks())]


class TestAddress(unittest.TestCase):
    def test_defaults_to_the_standby_box(self):
        env = {"DIABLO_CAMERA_URL": "", "DIABLO_STANDBY_URL": "http://standby.example.com:8755"}
        with mock.patch.dict("os.environ", env):
            self.assertEqual(camera.base(), "http://standby.example.com:8759")
            self.assertEqual(camera.host(), "standby")

    def test_no_address_is_away(self):
        import asyncio
        with mock.patch.dict("os.environ", {"DIABLO_CAMERA_URL": "", "DIABLO_STANDBY_URL": ""}):
            self.assertEqual(camera.base(), "")
            self.assertEqual(asyncio.run(camera.status())["state"], "away")
            jpeg, out = asyncio.run(camera.frame())
        self.assertIsNone(jpeg)
        self.assertEqual(out["detail"], "no camera address")


class TestHost(unittest.TestCase):
    def test_short_name_or_address(self):
        with mock.patch.dict("os.environ", {"DIABLO_CAMERA_URL": "http://100.64.0.2:8759"}):
            self.assertEqual(camera.host(), "100.64.0.2")
        with mock.patch.dict("os.environ", {"DIABLO_CAMERA_URL": "http://box.tailnet.example:8759"}):
            self.assertEqual(camera.host(), "box")



class RoomCameraTool(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict("os.environ", {"DIABLO_CAMERA_URL": "http://camerabox.example.com:8759"})
        env.start()
        self.addCleanup(env.stop)

    def run_tool(self, action, answer):
        calls = []

        def handler(request):
            calls.append((request.method, request.url.path, request.content))
            return answer(request)

        real = httpx.Client
        with mock.patch.object(camera.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)):
            return camera.room_camera(action), calls

    def test_off_and_on_and_status(self):
        said, calls = self.run_tool("off", lambda r: httpx.Response(200, json={"state": "off", "on": False}))
        self.assertIn("off", said)
        self.assertEqual(calls, [("POST", "/power", b'{"on":false}')])
        said, calls = self.run_tool("on", lambda r: httpx.Response(200, json={"state": "idle", "on": True}))
        self.assertEqual(said, "the room camera is on, waiting for a viewer")
        said, calls = self.run_tool("status", lambda r: httpx.Response(200, json={"state": "live", "on": True}))
        self.assertEqual((said, calls[0][:2]), ("the room camera is on and streaming", ("GET", "/health")))

    def test_refusals_and_an_away_box(self):
        self.assertEqual(camera.room_camera("explode"), "action must be on, off or status")

        def down(request):
            raise httpx.ConnectError("refused", request=request)

        said, _ = self.run_tool("off", down)
        self.assertIn("did not answer", said)

    def test_it_is_a_house_tool(self):
        from hub import agent, mcp_server
        self.assertIn("room_camera", tools.names("api"))
        self.assertIn("room_camera", [t["name"] for t in mcp_server.tools()])


if __name__ == "__main__":
    unittest.main()
