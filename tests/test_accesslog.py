import logging
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import accesslog, devices, server

LINE = '%s - "%s %s HTTP/%s" %d'
TOKEN = "made-up-token-0123456789abcdef0123456789"


class TestAccessLog(unittest.TestCase):
    def said(self, path):
        with self.assertLogs("uvicorn.access", "INFO") as held:
            logging.getLogger("uvicorn.access").info(LINE, "192.0.2.1:5", "GET", path, "1.1", 200)
        return held.records[0].getMessage()

    def test_a_token_in_an_address_stays_out(self):
        for path in (f"/app/?token={TOKEN}", f"/app/?x=1&token={TOKEN}&y=2", f"/app/?TOKEN={TOKEN}", f"/app/%3Ftoken%3D{TOKEN}"):
            self.assertNotIn(TOKEN, self.said(path), path)
        self.assertIn("/app/?x=1&token=...&y=2", self.said(f"/app/?x=1&token={TOKEN}&y=2"))

    def test_other_addresses_are_told_as_they_are(self):
        self.assertIn("/v1/history?limit=5&q=token ", self.said("/v1/history?limit=5&q=token"))

    def test_the_filter_is_put_on_once(self):
        accesslog.keep()
        self.assertEqual(sum(isinstance(each, accesslog.Unsaid) for each in logging.getLogger("uvicorn.access").filters), 1)

    def test_the_stream_takes_the_token_in_the_header_alone(self):
        with mock.patch.object(devices, "authorized", side_effect=lambda token: {"master": True} if token == TOKEN else None):
            self.assertEqual(TestClient(server.app).get(f"/v1/events?token={TOKEN}").status_code, 403)


if __name__ == "__main__":
    unittest.main()
