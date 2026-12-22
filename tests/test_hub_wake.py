import hashlib
import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import devices
from hub.parts.phone import wakepack
from tests.test_hub_api import HEADERS, ApiCase


class WakeCase(ApiCase):
    def setUp(self):
        super().setUp()
        place = mock.patch.object(wakepack, "DIR", Path(self.tmp.name) / "wake")
        place.start()
        self.addCleanup(place.stop)

    def put(self, name, data, headers=HEADERS):
        return self.client.put(f"/v1/wake/{name}", headers=headers, content=data)


class TestWakePack(WakeCase):
    def test_empty_until_the_ears_send_models(self):
        out = self.client.get("/v1/wake", headers=HEADERS).json()
        self.assertEqual(out, {"ready": False, "files": {}, "words": {}})

    def test_ready_with_features_and_one_trained_name(self):
        for name in wakepack.FEATURES:
            self.assertEqual(self.put(name, b"model " + name.encode()).status_code, 200)
        self.assertFalse(self.client.get("/v1/wake", headers=HEADERS).json()["ready"])
        self.put("diablo.onnx", b"diablo model")
        self.put("diablo.json", json.dumps({"threshold": 0.97, "patience": 5, "recordings": 63}).encode())
        out = self.client.get("/v1/wake", headers=HEADERS).json()
        self.assertTrue(out["ready"])
        self.assertEqual(out["words"], {"diablo": {"file": "diablo.onnx", "threshold": 0.97, "patience": 5}})
        self.assertEqual(out["files"]["diablo.onnx"]["sha256"], hashlib.sha256(b"diablo model").hexdigest())
        self.assertNotIn("diablo.json", out["files"])
        got = self.client.get("/v1/wake/diablo.onnx", headers=HEADERS)
        self.assertEqual(got.content, b"diablo model")

    def test_a_name_without_a_threshold_is_not_offered(self):
        self.put("milim.onnx", b"milim model")
        self.put("milim.json", json.dumps({"threshold": "no"}).encode())
        self.assertEqual(self.client.get("/v1/wake", headers=HEADERS).json()["words"], {})

    def test_only_the_hub_token_may_upload(self):
        with mock.patch.object(devices, "device_for", return_value={"id": 1, "name": "phone"}):
            response = self.put("diablo.onnx", b"x", headers={"X-Diablo-Token": "a-phone"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse((wakepack.DIR / "diablo.onnx").exists())

    def test_names_outside_the_pack_are_refused(self):
        for name in ("..%2Fconfig.toml", "Diablo.onnx", "diablo.wav", "x.onnx"):
            self.assertIn(self.put(name, b"x").status_code, (400, 404, 405))
        self.assertEqual(self.client.get("/v1/wake/config.toml", headers=HEADERS).status_code, 404)

    def test_json_must_parse(self):
        self.assertEqual(self.put("diablo.json", b"{not json").status_code, 400)

    def test_reading_needs_a_token(self):
        self.assertEqual(self.client.get("/v1/wake").status_code, 403)
