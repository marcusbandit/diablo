"""Less on the wire: answers squeezed with gzip for a client that takes it, and not sent again when it still has them.

A JSON answer to a GET carries an ETag of its bytes. A client that sends it back in If-None-Match gets an empty 304 while the answer
is the same, which is most of what the apps read on every round. A browser does that by itself. Without either header a
client gets the very bytes it always got.

Only whole answers are touched. A stream (the events, a turn's lines, pictures, sound) passes through piece by piece as
it is written, since it would stand still in a compressor.
"""

import asyncio
import collections
import gzip
import hashlib

SMALL = 900
LARGE = 8 * 1024 * 1024
IN_LINE = 32 * 1024
LEVEL = 6
KEPT = 24
JSON = "application/json"
TEXT = (JSON, "application/manifest+json", "text/javascript", "application/javascript", "text/css", "text/html", "image/svg+xml")
VARY = "Accept-Encoding"


def takes_gzip(asked):
    """Whether Accept-Encoding names gzip, and not to turn it down."""
    for each in str(asked or "").lower().split(","):
        name, _, more = each.partition(";")
        if name.strip() in ("gzip", "*"):
            return more.replace(" ", "") not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


def same(asked, tag):
    """Whether If-None-Match names this very answer."""
    bare = tag.removeprefix("W/")
    return any(each.strip().removeprefix("W/") == bare or each.strip() == "*" for each in str(asked or "").split(","))


class Lighter:
    def __init__(self, app):
        self.app = app
        self.squeezed = collections.OrderedDict()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        asked = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope.get("headers") or ()}
        reads = scope["method"] == "GET"
        zipped = takes_gzip(asked.get("accept-encoding")) and "range" not in asked
        held = {"start": None, "body": []}

        async def pass_on(message):
            if message["type"] == "http.response.start":
                if self.whole(message, scope["method"]):
                    held["start"] = message
                    return
            elif message["type"] == "http.response.body" and held["start"] is not None:
                held["body"].append(message.get("body") or b"")
                if message.get("more_body"):
                    return
                start, held["start"] = held["start"], None
                await self.finish(start, b"".join(held["body"]), asked.get("if-none-match") if reads else None, reads, zipped, send)
                return
            await send(message)

        await self.app(scope, receive, pass_on)

    @staticmethod
    def whole(message, method):
        """Whether this answer is one to make lighter: all of it there at once, words, and not made small already."""
        headers = {name.lower(): value for name, value in message.get("headers") or ()}
        kind = headers.get(b"content-type", b"").decode("latin-1").partition(";")[0].strip().lower()
        length = headers.get(b"content-length", b"")
        return method != "HEAD" and message["status"] == 200 and kind in TEXT and b"content-encoding" not in headers \
            and length.isdigit() and int(length) <= LARGE

    async def finish(self, start, body, known, reads, zipped, send):
        headers = [(name, value) for name, value in start["headers"] if name.lower() not in (b"content-length", b"vary", b"etag")]
        given = {name.lower(): value.decode("latin-1") for name, value in start["headers"]}
        tag = given.get("etag".encode())
        if tag is None and reads and given.get(b"content-type", "").startswith(JSON) and "no-store" not in given.get(b"cache-control", ""):
            tag = f'W/"{hashlib.blake2b(body, digest_size=12).hexdigest()}"'
            if b"cache-control" not in given:
                headers.append((b"cache-control", b"private, no-cache"))
        vary = [each.strip() for each in given.get(b"vary", "").split(",") if each.strip()]
        headers.append((b"vary", ", ".join([*vary, *([] if VARY in vary else [VARY])]).encode("latin-1")))
        if tag and known and same(known, tag):
            await send({"type": "http.response.start", "status": 304, "headers": [*[each for each in headers if each[0].lower() != b"content-type"], (b"etag", tag.encode("latin-1"))]})
            await send({"type": "http.response.body", "body": b""})
            return
        if zipped and len(body) >= SMALL:
            body = await self.squeeze(body, tag)
            headers.append((b"content-encoding", b"gzip"))
            tag = tag if tag is None or tag.startswith("W/") else "W/" + tag
        if tag:
            headers.append((b"etag", tag.encode("latin-1")))
        headers.append((b"content-length", str(len(body)).encode()))
        await send({**start, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def squeeze(self, body, tag):
        """The bytes gzipped. The last few big ones are kept by their tag, so a page that is read again costs nothing."""
        if len(body) <= IN_LINE:
            return gzip.compress(body, LEVEL, mtime=0)
        key = tag and (tag, len(body))
        if key and key in self.squeezed:
            self.squeezed.move_to_end(key)
            return self.squeezed[key]
        small = await asyncio.to_thread(gzip.compress, body, LEVEL, mtime=0)
        if key:
            self.squeezed[key] = small
            while len(self.squeezed) > KEPT:
                self.squeezed.popitem(last=False)
        return small
