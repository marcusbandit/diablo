"""A Slack that is all in this process: its web API as an httpx transport, and its line as a websocket on loopback."""

import asyncio
import contextlib
import json
from urllib.parse import parse_qs

import httpx

APP_TOKEN, BOT_TOKEN = "-".join(("xapp", "1", "A0EXAMPLE", "1", "abc")), "xoxb-1-2-example"
ME, HIM, STRANGER, DM, CHANNEL = "U0BOT", "U0HIM", "U0EVE", "D0HIS", "C0TEAM"


class Slack:
    def __init__(self):
        self.calls = []
        self.uploads = {}
        self.files = {"https://files.slack.com/lamp.png": (b"\x89PNG lamp", "image/png")}
        self.broken = {}
        self.app = "A0EXAMPLE"
        self.sent = 0
        self.socket = None
        self.acks = []
        self.address = "wss://slack.example.com/line"

    def named(self, method):
        return [body for name, body in self.calls if name == method]

    def __call__(self, request):
        host, path = request.url.host, request.url.path
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if host == "files.slack.com" and request.method == "GET":
            data, kind = self.files.get(str(request.url), (b"", "text/html"))
            return httpx.Response(200 if token == BOT_TOKEN and data else 403, content=data, headers={"content-type": kind})
        if host == "files.slack.com":
            self.uploads[path.rsplit("/", 1)[-1]] = request.content
            return httpx.Response(200, text="OK")
        method = path.removeprefix("/api/")
        body = json.loads(request.content or b"{}") if "json" in request.headers.get("content-type", "") else {
            key: value[0] for key, value in parse_qs(request.content.decode()).items()}
        self.calls.append((method, body))
        if method in self.broken:
            return httpx.Response(200, json={"ok": False, "error": self.broken[method]})
        if token != (APP_TOKEN if method == "apps.connections.open" else BOT_TOKEN):
            return httpx.Response(200, json={"ok": False, "error": "invalid_auth"})
        return httpx.Response(200, json={"ok": True, **self.answer(method, body)})

    def answer(self, method, body):
        self.sent += 1
        return {
            "apps.connections.open": lambda: {"url": self.address},
            "auth.test": lambda: {"team": "Example", "team_id": "T0EXAMPLE", "user": "diablo", "user_id": ME, "bot_id": "B0EXAMPLE"},
            "users.info": lambda: {"user": {"real_name": {HIM: "Alex Example", STRANGER: "Robin Example"}.get(body.get("user"), "")}},
            "bots.info": lambda: {"bot": {"app_id": self.app}},
            "chat.postMessage": lambda: {"ts": f"1700000000.{self.sent:06d}", "channel": body.get("channel")},
            "files.getUploadURLExternal": lambda: {"upload_url": f"https://files.slack.com/upload/F{self.sent}", "file_id": f"F{self.sent}"},
        }.get(method, dict)()

    @contextlib.asynccontextmanager
    async def line(self):
        """The websocket the hub connects to. says() puts something on it."""
        from websockets.asyncio.server import serve

        async def serves(socket):
            self.socket = socket
            await socket.send(json.dumps({"type": "hello"}))
            async for raw in socket:
                self.acks.append(json.loads(raw)["envelope_id"])

        async with serve(serves, "127.0.0.1", 0) as server:
            self.address = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            yield self

    async def says(self, kind, payload, envelope="e1"):
        await self.socket.send(json.dumps({"type": kind, "envelope_id": envelope, "payload": payload}))

    async def until(self, true, seconds=3):
        async with asyncio.timeout(seconds):
            while not true():
                await asyncio.sleep(0.01)


def message(text, user=HIM, ts="1700000100.000001", **more):
    return {"event": {"type": "message", "channel_type": "im", "channel": DM, "user": user, "text": text, "ts": ts, **more}}


def mention(text, user=HIM, ts="1700000200.000001", **more):
    return {"event": {"type": "app_mention", "channel": CHANNEL, "user": user, "text": f"<@{ME}> {text}", "ts": ts, **more}}
