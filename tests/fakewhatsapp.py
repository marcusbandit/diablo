"""The WhatsApp bridge in this process: its API as an httpx transport, and what it tells as real calls to the hub's listener."""

import asyncio
import base64
import contextlib
import json
from email.parser import BytesParser

import httpx

ME, HIM, STRANGER = "4520000001@s.whatsapp.net", "4520000002@s.whatsapp.net", "4520000003@s.whatsapp.net"
PNG = b"\x89PNG a code"


class Process:
    def __init__(self):
        self.ended = asyncio.Event()

    async def wait(self):
        await self.ended.wait()
        return 0


class Bridge:
    def __init__(self, linked=False):
        self.linked = linked
        self.calls = []
        self.sent = []
        self.media = {}
        self.env = {}
        self.data = None
        self.process = None
        self.starts = 0
        self.device = ""
        self.online = True
        self.good_s = 20

    def __call__(self, request):
        path = request.url.path
        assert base64.b64decode(request.headers["authorization"].split()[1]).decode() == self.env["APP_BASIC_AUTH"]
        if request.method == "GET" and path == "/statics/code.png":
            return httpx.Response(200, content=PNG)
        fields, files = read(request)
        self.calls.append((request.method, path, fields))
        if path == "/send/chat-presence":
            return answer({})
        if path.startswith("/send/"):
            self.sent.append({"kind": path.removeprefix("/send/"), "files": files, **fields})
            return answer({"message_id": f"OUT{len(self.sent)}"})
        if path.endswith("/download"):
            name = path.split("/")[2]
            if name not in self.media:
                return httpx.Response(404, json={"code": "NOT_FOUND"})
            place = self.data / "statics" / "media" / f"{name}.bin"
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(self.media[name])
            return answer({"file_path": f"statics/media/{name}.bin"})
        if (request.method, path) == ("POST", "/devices"):
            if self.device:
                return httpx.Response(409, json={"code": "ALREADY_EXISTS"})
            self.device = fields["device_id"]
        if path.startswith("/devices/") and (path.split("/")[2] != self.device or request.headers["x-device-id"] != self.device):
            return httpx.Response(404, json={"code": "DEVICE_NOT_FOUND"})
        if path.endswith("/logout") and self.online:
            self.linked = False
        jid, up = ME if self.linked else "", self.linked and self.online
        return answer({"devices": {"data": [{"id": self.device, "state": "disconnected", "jid": jid}] if self.device else []},
                       "login": {"qr_link": "http://127.0.0.1/statics/code.png", "qr_duration": self.good_s},
                       "status": {"is_connected": up, "is_logged_in": up, "jid": jid}}.get(path.split("/")[-1]))

    @contextlib.asynccontextmanager
    async def running(self, path, *args, env=None, cwd=None):
        self.starts += 1
        self.device = ME.replace("@", ":7@") if self.linked else ""
        self.env, self.data, self.process = env, cwd, Process()
        yield self.process

    async def tells(self, event, given=None, secret=None):
        """What the bridge says of its own accord. The hub's answer to it."""
        from hub.parts.whatsapp import hook

        body = json.dumps({"event": event, "device_id": "hub", "payload": given or {}}).encode()
        async with httpx.AsyncClient() as http:
            return (await http.post(self.env["WHATSAPP_WEBHOOK"], content=body, headers={hook.SIGNED: hook.signature(secret or self.env["WHATSAPP_WEBHOOK_SECRET"], body)})).status_code

    async def scans(self):
        self.linked = True
        await self.tells("device.paired")

    async def until(self, true, seconds=5):
        async with asyncio.timeout(seconds):
            while not true():
                await asyncio.sleep(0.01)


def answer(results):
    return httpx.Response(200, json={"code": "SUCCESS", "message": "ok", "results": results})


def read(request):
    """(the fields, the files by their name) of a request."""
    kind = request.headers.get("content-type", "")
    if kind.startswith("application/json"):
        return json.loads(request.content), {}
    if not kind.startswith("multipart/"):
        return dict(request.url.params), {}
    fields, files = {}, {}
    for part in BytesParser().parsebytes(b"content-type: " + kind.encode() + b"\r\n\r\n" + request.content).get_payload():
        name, filename = part.get_param("name", header="content-disposition"), part.get_filename()
        if filename:
            files[name] = (filename, part.get_payload(decode=True))
        else:
            fields[name] = part.get_payload(decode=True).decode()
    return fields, files


def message(text="", chat=HIM, sender=HIM, mine=False, id="IN1", **more):
    return {"id": id, "chat_id": chat, "from": sender, "from_name": "Alex Example", "is_from_me": mine, "body": text, **more}
