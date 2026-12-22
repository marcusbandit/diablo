"""The program that is a linked device in his WhatsApp (GOWA), and the calls to it. It runs on this machine alone, behind a password
made anew each time it starts, and keeps no chats on disk."""

import asyncio
import contextlib
import secrets
import shutil
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from ... import files
from ..chats import program
from . import hook

ADDRESS = "https://web.whatsapp.com"
RELEASE = "https://github.com/aldinokemal/go-whatsapp-web-multidevice/releases/download/v10.8.0/whatsapp_10.8.0_linux_"
PROGRAM = program.Program(id="whatsapp", version="10.8.0", takes_mb=60, builds={
    "x86_64": program.Build(RELEASE + "amd64.zip", "4b76d03dc55550dc5ae4e908429457532069bb09c7d68f84135e6ca2d4a4fc6b", "linux-amd64"),
    "aarch64": program.Build(RELEASE + "arm64.zip", "78bcf3662f377238d80b37714d4d83ccd33f2784e2b6fc45771be861e55bdcc0", "linux-arm64"),
})
EVENTS = ("message", "device.paired", "device.logged_out", "device.temporary_ban", "device.disconnected")
DEVICE = "hub"
WAIT_S = 60
STARTS_S = 30
GONE = {"event": "gone"}
transport = None


class Problem(RuntimeError):
    def __init__(self, status, code=""):
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


class Bridge:
    """The program while it runs. `events` gets what it tells, and GONE once it has stopped by itself. `early` holds the messages
    that came before it was known whose number this is."""

    def __init__(self, address, password, data):
        self.http = httpx.AsyncClient(base_url=address, auth=("hub", password), timeout=WAIT_S, transport=transport, follow_redirects=False)
        self.data = data
        self.device = DEVICE
        self.events = asyncio.Queue()
        self.early = []

    async def call(self, method, path, **sent):
        """The `results` of one call, or a Problem."""
        response = await self.http.request(method, path, headers={"X-Device-Id": self.device}, **sent)
        try:
            said = response.json()
        except ValueError:
            said = {}
        said = said if isinstance(said, dict) else {}
        if response.status_code >= 400:
            raise Problem(response.status_code, str(said.get("code") or "")[:60])
        return said.get("results")

    def _own(self, what):
        return f"/devices/{quote(self.device, safe='')}/{what}"

    async def started(self):
        """Waits until it answers, and finds the one device it has here. A linked one has an id of its own after a start, since the
        program keeps the names it was given in memory alone."""
        async with asyncio.timeout(STARTS_S):
            while True:
                try:
                    known = await self.call("GET", "/devices")
                    break
                except (httpx.TransportError, Problem):
                    if not self.events.empty():
                        raise Problem(0, "it stopped")
                    await asyncio.sleep(0.2)
        listed = [each for each in (known or {}).get("data") or [] if isinstance(each, dict) and each.get("id")]
        linked = next((str(each["id"]) for each in listed if each.get("jid")), "")
        if linked:
            self.device = linked
        elif not any(each["id"] == DEVICE for each in listed):
            await self.call("POST", "/devices", json={"device_id": DEVICE})

    async def status(self):
        """(whether it is signed in and connected, whose number it is), as far as it knows by now."""
        known = await self.call("GET", self._own("status")) or {}
        return bool(known.get("is_logged_in") and known.get("is_connected")), str(known.get("jid") or "")

    async def code(self):
        """(the picture of a fresh QR code, how many seconds it is good for)."""
        known = await self.call("GET", self._own("login")) or {}
        picture = await self.http.get(urlsplit(str(known.get("qr_link") or "")).path)
        if picture.status_code != 200 or not picture.content.startswith(b"\x89PNG"):
            raise Problem(picture.status_code, "no code")
        return picture.content, max(5, int(known.get("qr_duration") or 0))

    async def sign_out(self):
        """Takes the hub off the linked devices of the number. Whether that went through: the program says yes even when it is not
        connected, and then the device stays on his phone."""
        on, _ = await self.status()
        if on:
            await self.call("POST", self._own("logout"))
        return on

    async def send(self, kind, phone, name="", data=b"", media_type="", **more):
        """Sends one message and gives its id. kind is message, image, file or audio."""
        if kind == "message":
            sent = {"json": {"phone": phone, **more}}
        else:
            sent = {"data": {"phone": phone, **more}, "files": {kind: (name, data, media_type or "application/octet-stream")}}
        return str((await self.call("POST", f"/send/{kind}", **sent) or {}).get("message_id") or "")

    async def fetch(self, message, phone):
        """The bytes of a picture or a file in a message. What it wrote on disk for that is gone after."""
        known = await self.call("GET", f"/message/{message}/download", params={"phone": phone}) or {}
        return await asyncio.to_thread(taken, self.data, str(known.get("file_path") or ""))


def taken(data, path):
    root = (data / "statics" / "media").resolve()
    place = (data / path).resolve()
    if not place.is_relative_to(root) or not place.is_file():
        raise Problem(404, "no file")
    try:
        if place.stat().st_size > files.FILE_BYTES:
            raise files.FileProblem(413, "too big")
        return place.read_bytes()
    finally:
        place.unlink(missing_ok=True)


def tools(place):
    """A folder with the one other program it needs, for voice notes."""
    from ... import tts

    place.mkdir(exist_ok=True)
    link = place / "ffmpeg"
    link.unlink(missing_ok=True)
    link.symlink_to(Path(tts._ffmpeg()).resolve())
    return place


def clear():
    """Throws away the keys of the linked device alone."""
    shutil.rmtree(program.folder(PROGRAM) / "data", ignore_errors=True)


def forget():
    """Throws away the keys of the linked device and the program."""
    program.forget(PROGRAM)


@contextlib.asynccontextmanager
async def opened(fresh):
    """The bridge while it runs. fresh starts it with no device linked, whatever was there before."""
    program.fits(PROGRAM)
    path = await program.ready(PROGRAM)
    data = path.parent / "data"
    if fresh:
        shutil.rmtree(data, ignore_errors=True)
    data.mkdir(exist_ok=True, mode=0o700)
    shutil.rmtree(data / "statics", ignore_errors=True)
    password, secret, port = secrets.token_urlsafe(24), secrets.token_urlsafe(32), program.port()
    bridge = Bridge(f"http://127.0.0.1:{port}", password, data)
    async with bridge.http, hook.listening(secret, bridge.events.put_nowait) as address:
        env = {
            "PATH": f"{tools(path.parent / 'bin')}:/usr/bin:/bin", "GOMEMLIMIT": "80MiB",
            "APP_HOST": "127.0.0.1", "APP_PORT": str(port), "APP_BASIC_AUTH": f"hub:{password}", "APP_OS": "Diablo",
            "APP_UI_ENABLED": "false", "MCP_ENABLED": "false", "APP_STATICS_REQUIRE_AUTH": "true",
            "CHAT_STORAGE_URI": "file:hubchats?mode=memory&cache=shared", "CHAT_STORAGE_MAX_OPEN_CONNS": "1",
            "WHATSAPP_AUTO_DOWNLOAD_MEDIA": "false", "WHATSAPP_PRESENCE_PULSE_ENABLED": "false",
            "WHATSAPP_WEBHOOK": address, "WHATSAPP_WEBHOOK_SECRET": secret, "WHATSAPP_WEBHOOK_EVENTS": ",".join(EVENTS),
            "WHATSAPP_WEBHOOK_IGNORE_JIDS": "@g.us,@newsletter,status@broadcast",
        }
        async with program.running(path, "rest", env=env, cwd=data) as process:
            ends = asyncio.create_task(process.wait())
            ends.add_done_callback(lambda _: bridge.events.put_nowait(GONE))
            await bridge.started()
            yield bridge
