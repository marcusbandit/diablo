"""A Discord that is all in this process: its API as an httpx transport, and its gateway as a websocket on loopback."""

import asyncio
import contextlib
import json
import re
from email.parser import BytesParser

import httpx

TOKEN = "discord-example-token"
ME, APP, HIM, STRANGER, DM, CHANNEL, SERVER = "900", "800", "100", "200", "300", "400", "500"
NAMES = {HIM: "Alex Example", STRANGER: "Robin Example", ME: "Diablo"}


class Discord:
    def __init__(self):
        self.calls = []
        self.sent = []
        self.files = {"https://cdn.discordapp.com/lamp.png": b"\x89PNG lamp"}
        self.broken = {}
        self.bot = True
        self.got = []
        self.socket = None
        self.closes = []
        self.ids = 1000
        self.address = "wss://gateway.example.com"
        self.resumes = True
        self.greets = True

    def __call__(self, request):
        url = str(request.url)
        if request.url.host != "discord.com":
            assert "authorization" not in request.headers
            return httpx.Response(200 if url in self.files else 404, content=self.files.get(url, b""))
        method, path = request.method, request.url.path.removeprefix("/api/v10")
        body, files = read(request)
        self.calls.append((method, path, body))
        if (method, path) in self.broken:
            return httpx.Response(self.broken[method, path], json={"code": 0})
        mine = not re.match(r"/(interactions|webhooks)/", path)
        assert mine == ("authorization" in request.headers), path
        if mine and request.headers["authorization"] != f"Bot {TOKEN}":
            return httpx.Response(401, json={"message": "401: Unauthorized", "code": 0})
        if method == "POST" and path.endswith("/messages"):
            self.ids += 1
            self.sent.append({"id": str(self.ids), "channel": path.split("/")[2], "files": files, **body})
            return httpx.Response(200, json={"id": str(self.ids)})
        answer = {
            "/users/@me": {"id": ME, "username": "diablo", "bot": self.bot},
            "/applications/@me": {"id": APP},
            "/gateway/bot": {"url": self.address},
        }.get(path)
        return httpx.Response(200, json=answer) if answer else httpx.Response(204)

    def named(self, method, ending):
        return [body for how, path, body in self.calls if how == method and path.endswith(ending)]

    @contextlib.asynccontextmanager
    async def line(self):
        """The gateway the hub connects to. says() puts something on it."""
        from websockets.asyncio.server import serve
        from websockets.exceptions import ConnectionClosed

        async def serves(socket):
            self.socket = socket
            if self.greets:
                await socket.send(json.dumps({"op": 10, "d": {"heartbeat_interval": 40000}}))
            with contextlib.suppress(ConnectionClosed):
                async for raw in socket:
                    frame = json.loads(raw)
                    self.got.append(frame)
                    if frame["op"] == 1:
                        await socket.send(json.dumps({"op": 11}))
                    elif frame["op"] == 2:
                        await self.says("READY", {"session_id": "s1", "resume_gateway_url": self.address, "user": {"id": ME}})
                    elif frame["op"] == 6:
                        await (self.says("RESUMED", {}) if self.resumes else socket.send(json.dumps({"op": 9, "d": False})))
            self.closes.append(socket.close_code)

        async with serve(serves, "127.0.0.1", 0) as server:
            self.address = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            yield self

    async def says(self, kind, given, seq=1):
        await self.socket.send(json.dumps({"op": 0, "t": kind, "s": seq, "d": given}))

    async def until(self, true, seconds=3):
        async with asyncio.timeout(seconds):
            while not true():
                await asyncio.sleep(0.01)


def read(request):
    """(the body, {file name: bytes}) of a call, sent as JSON or with files."""
    kind = request.headers.get("content-type", "")
    if "json" in kind:
        return json.loads(request.content), {}
    if "multipart" not in kind:
        return {}, {}
    whole = BytesParser().parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + request.content)
    body, files = {}, {}
    for part in whole.get_payload():
        if part.get_filename():
            files[part.get_filename()] = part.get_payload(decode=True)
        else:
            body = json.loads(part.get_payload(decode=True))
    return body, files


def message(text, user=HIM, id="5001", **more):
    return {"id": id, "type": 0, "channel_id": DM, "content": text, "author": {"id": user, "username": "someone", "global_name": NAMES[user]}, "mentions": [], **more}


def mention(text, user=HIM, id="6001", **more):
    return message(f"<@{ME}> {text}", user, id, channel_id=CHANNEL, guild_id=SERVER, mentions=[{"id": ME, "username": "diablo"}], **more)


def tap(data, user=HIM):
    return {"id": "7001", "token": "tap-token", "application_id": APP, "type": 3, "channel_id": DM, "user": {"id": user}, "data": {"custom_id": data}}


def command(name, user=HIM):
    return {"id": "7002", "token": "command-token", "application_id": APP, "type": 2, "channel_id": CHANNEL, "guild_id": SERVER, "member": {"user": {"id": user}},
            "data": {"name": name}}
