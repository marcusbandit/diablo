import asyncio
import gzip
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response, StreamingResponse

from hub import lighter

ROWS = {"messages": [{"id": n, "text": f"Example line {n} about the garden table."} for n in range(200)]}


def make():
    app = FastAPI()
    app.add_middleware(lighter.Lighter)

    @app.get("/big")
    def big():
        return ROWS

    @app.post("/big")
    def posted():
        return ROWS

    @app.get("/small")
    def small():
        return {"ok": True}

    @app.get("/wrong")
    def wrong():
        return JSONResponse({"detail": "no " * 600}, status_code=404)

    @app.get("/secret")
    def secret():
        return JSONResponse(ROWS, headers={"Cache-Control": "no-store"})

    @app.get("/page")
    def page():
        return Response("<p>example</p>" * 200, media_type="text/html", headers={"ETag": '"abc"', "Vary": "Origin"})

    @app.get("/stream/{kind}")
    def stream(kind: str):
        async def lines():
            for n in range(3):
                yield json.dumps({"n": n, "pad": "x" * 2000}) + "\n"

        return StreamingResponse(lines(), media_type={"lines": "application/x-ndjson", "events": "text/event-stream", "json": "application/json"}[kind])

    return app


class TestLighter(unittest.TestCase):
    def setUp(self):
        self.app = make()

    def ask(self, path, method="GET", **headers):
        """(status, headers, the pieces of the body as the server got them)."""
        got = []

        async def send(message):
            got.append(message)

        asked = []

        async def receive():
            if asked:
                await asyncio.Event().wait()
            asked.append(True)
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path, "raw_path": path.encode(), "root_path": "",
                 "scheme": "http", "query_string": b"", "client": ("198.51.100.7", 1), "server": ("hub.example.com", 80),
                 "headers": [(name.replace("_", "-").encode(), value.encode()) for name, value in headers.items()]}
        asyncio.run(self.app(scope, receive, send))
        head = {name.decode().lower(): value.decode() for name, value in got[0]["headers"]}
        return got[0]["status"], head, [each["body"] for each in got[1:] if each.get("body")]

    def test_a_client_that_asks_for_nothing_gets_the_same_bytes(self):
        status, head, body = self.ask("/big")
        self.assertEqual((status, json.loads(b"".join(body))), (200, ROWS))
        self.assertNotIn("content-encoding", head)
        self.assertEqual(int(head["content-length"]), len(b"".join(body)))

    def test_one_that_takes_gzip_gets_a_tenth(self):
        for method in ("GET", "POST"):
            _, head, body = self.ask("/big", method, accept_encoding="br, gzip")
            body = b"".join(body)
            self.assertEqual((head["content-encoding"], int(head["content-length"])), ("gzip", len(body)))
            self.assertEqual(json.loads(gzip.decompress(body)), ROWS)
            self.assertLess(len(body) * 5, len(json.dumps(ROWS)))
        self.assertNotIn("content-encoding", self.ask("/big", accept_encoding="gzip;q=0")[1])
        self.assertNotIn("content-encoding", self.ask("/small", accept_encoding="gzip")[1])

    def test_an_answer_it_still_has_is_not_sent_again(self):
        _, head, _ = self.ask("/big", accept_encoding="gzip")
        status, again, body = self.ask("/big", accept_encoding="gzip", if_none_match=head["etag"])
        self.assertEqual((status, body, again["etag"]), (304, [], head["etag"]))
        ROWS["messages"].append({"id": 999, "text": "One more."})
        try:
            self.assertEqual(self.ask("/big", if_none_match=head["etag"])[0], 200)
        finally:
            ROWS["messages"].pop()
        self.assertEqual(self.ask("/big", "POST", if_none_match=head["etag"])[0], 200)

    def test_a_page_keeps_its_own_tag_and_headers(self):
        _, head, _ = self.ask("/page", accept_encoding="gzip")
        self.assertEqual((head["etag"], head["vary"], head["content-encoding"]), ('W/"abc"', "Origin, Accept-Encoding", "gzip"))
        self.assertEqual(self.ask("/page", if_none_match='"abc"')[0], 304)

    def test_a_refusal_and_what_must_not_be_kept_get_no_tag(self):
        self.assertNotIn("etag", self.ask("/wrong", accept_encoding="gzip")[1])
        self.assertNotIn("etag", self.ask("/secret", accept_encoding="gzip")[1])

    def test_a_stream_goes_out_piece_by_piece(self):
        for kind in ("lines", "events", "json"):
            _, head, body = self.ask(f"/stream/{kind}", accept_encoding="gzip")
            self.assertEqual(len(body), 3, kind)
            self.assertNotIn("content-encoding", head)


if __name__ == "__main__":
    unittest.main()
