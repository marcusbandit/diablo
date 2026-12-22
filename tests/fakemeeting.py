"""An online meeting for the tests, all invented and served by this process under the name meet.example.com.

The guest's browser reaches it through its real way out. The sound and the pictures are real WebRTC over TCP: Relay is a small TURN
server, and the other people are one page in a second browser that sends a track for each of them. Nothing leaves the machine.
"""

import asyncio
import base64
import contextlib
import hashlib
import hmac
import io
import math
import random
import shutil
import ssl
import struct
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

COOKIE = 0x2112A442
USER, REALM, WORD = "guest", "example.com", "not-a-secret"
PLACE, RELAY = "93.184.215.14", "93.184.215.15"
RATE = 8000
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'"
STRICT = f"{POLICY}; require-trusted-types-for 'script'; trusted-types 'none'"

STYLE = """body { margin: 0; font: 14px sans-serif } #tiles { display: flex; flex-wrap: wrap; list-style: none; margin: 0; padding: 0 }
#tiles li { width: 32%; margin: 2px } video { width: 100%; background: #222 } aside { position: fixed; right: 0; top: 0; bottom: 60px; width: 260px; background: #fff; overflow: auto }
footer { position: fixed; bottom: 0; background: #fff }"""

ROOM = """<!doctype html><html lang=en><meta charset=utf-8><title>Weekly plan</title><link rel=stylesheet href=/style.css>
<main id=before><h1>Ready to join?</h1><label>Your name <input id=name></label> <button id=ask>Ask to join</button></main>
<p id=said role=status></p>
<main id=inside hidden><ul id=tiles aria-label=Tiles></ul>
<aside id=people hidden><h2>People</h2><ul id=names aria-label=Participants></ul></aside>
<aside id=chat hidden><h2>Messages</h2><ul id=lines role=log aria-label="Chat messages"></ul><label>Send a message <input id=line></label> <button id=send>Send a message</button></aside>
<footer><button id=mic>Turn on microphone</button> <button id=showchat>Chat with everyone</button> <button id=showpeople>People</button> <button id=leave>Leave call</button></footer></main>
<script src=/room.js></script>"""

ROOM_JS = """
const by = (id) => document.getElementById(id);
const made = (kind, words) => { const found = document.createElement(kind); found.textContent = words; return found; };
const kind = location.pathname.split('/').pop(), line = new WebSocket(`wss://${location.host}/signal/guest`);
const tell = (what) => line.send(JSON.stringify(what));
let pc = null, me = '', mic = null;
const called = {};
const over = (words) => { by('before').hidden = true; by('inside').hidden = true; by('said').textContent = words; pc?.close(); };
const show = (which) => { for (const each of ['chat', 'people']) by(each).hidden = each !== which || !by(each).hidden; };
const start = async (ice) => {
  pc = new RTCPeerConnection({ iceServers: [ice], iceTransportPolicy: 'relay' });
  pc.onicecandidate = ({ candidate }) => candidate && tell({ kind: 'ice', candidate });
  pc.ontrack = ({ track, streams: [stream] }) => {
    const media = document.createElement(track.kind);
    media.autoplay = true;
    media.srcObject = stream;
    if (track.kind === 'audio') return void document.body.append(media);
    const tile = made('li', '');
    tile.dataset.id = stream.id;
    tile.append(media, made('span', called[stream.id] || ''));
    tile.setAttribute('aria-label', called[stream.id] || '');
    stream.onremovetrack = () => tile.remove();
    by('tiles').append(tile);
  };
  pc.addTrack(mic.getAudioTracks()[0], mic);
  mic.getAudioTracks()[0].enabled = false;
};
const pitched = (context, hertz, to) => { const made = context.createOscillator(); made.frequency.value = hertz; made.connect(to); made.start(); };
const byItself = async () => {
  const context = new AudioContext(), here = new RTCPeerConnection(), there = new RTCPeerConnection();
  pitched(context, 600, context.destination);
  context.createMediaStreamSource(mic).connect(context.createAnalyser());
  here.onicecandidate = ({ candidate }) => candidate && there.addIceCandidate(candidate);
  there.onicecandidate = ({ candidate }) => candidate && here.addIceCandidate(candidate);
  there.ontrack = ({ track }) => { const media = document.createElement('audio'); media.srcObject = new MediaStream([track]); media.play(); };
  here.addTrack(mic.getAudioTracks()[0].clone());
  await here.setLocalDescription(); await there.setRemoteDescription(here.localDescription);
  await there.setLocalDescription(); await here.setRemoteDescription(there.localDescription);
  window.onelement = () => { const out = context.createMediaStreamDestination(), media = document.createElement('audio'); pitched(context, 800, out); media.srcObject = out.stream; media.play(); };
};
line.onmessage = async ({ data }) => {
  const got = JSON.parse(data);
  if (got.kind === 'element') window.onelement();
  if (got.kind === 'wait') { by('before').hidden = true; by('said').textContent = 'Please wait until a meeting host brings you into the call'; }
  if (got.kind === 'in') { by('before').hidden = true; by('said').textContent = ''; by('inside').hidden = false; if (kind === 'itself') return byItself(); await start(got.ice); tell({ kind: 'ready' }); }
  if (got.kind === 'over') over(got.words);
  if (got.kind === 'offer') { await pc.setRemoteDescription(got.told); await pc.setLocalDescription(); tell({ kind: 'answer', told: pc.localDescription }); }
  if (got.kind === 'ice' && pc) pc.addIceCandidate(got.candidate).catch(() => {});
  if (got.kind === 'names') by('names').replaceChildren(...[`${me} (You)`, ...got.names].map((each) => made('li', each)));
  if (got.kind === 'speaking') for (const tile of by('tiles').children) tile.setAttribute('aria-label', called[tile.dataset.id] === got.who ? `${got.who} is speaking` : called[tile.dataset.id]);
  if (got.kind === 'called') called[got.id] = got.name;
  if (got.kind === 'chat') { const each = made('li', ''); each.append(made('b', got.who), ' ', made('time', '10:24'), made('p', got.text)); by('lines').append(each); }
};
by('ask').onclick = async () => {
  me = by('name').value;
  if (!me) return;
  const found = await navigator.mediaDevices.enumerateDevices();
  mic = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
  tell({ kind: 'ask', name: me, devices: found.map((each) => [each.kind, each.label]) });
};
by('mic').onclick = () => { const track = mic.getAudioTracks()[0]; track.enabled = !track.enabled; by('mic').textContent = track.enabled ? 'Turn off microphone' : 'Turn on microphone'; };
by('showchat').onclick = () => show('chat');
by('showpeople').onclick = () => show('people');
by('send').onclick = () => { tell({ kind: 'chat', text: by('line').value }); by('line').value = ''; };
by('leave').onclick = () => { tell({ kind: 'left' }); over('You left the meeting'); };
if (kind === 'away') setTimeout(() => { location.href = 'https://garden.example.org/'; }, 300);
"""

LEAKS = """<iframe src="https://garden.example.org/"></iframe><img src="https://tracker.example.org/x.png">
<script>fetch('https://collector.example.org/', { method: 'POST', mode: 'no-cors', body: 'x' }).catch(() => {}); new WebSocket('wss://socket.example.org/');</script>"""

PEOPLE = """<!doctype html><meta charset=utf-8><title>The others</title><script>
const line = new WebSocket(`wss://${location.host}/signal/people`), tell = (what) => line.send(JSON.stringify(what));
const context = new AudioContext({ sampleRate: 48000 }), all = new Map();
let pc = null, busy = Promise.resolve();
const offer = () => busy = busy.then(async () => {
  if (!pc) return;
  await pc.setLocalDescription();
  const answered = new Promise((done) => { pc.answered = done; });
  tell({ kind: 'offer', told: pc.localDescription });
  await answered;
});
window.come = async (name, height) => {
  const out = context.createMediaStreamDestination(), stream = out.stream, floor = context.createConstantSource();
  floor.offset.value = 0; floor.connect(out); floor.start();
  if (height) {
    const canvas = document.createElement('canvas'), pen = canvas.getContext('2d');
    canvas.width = height * 16 / 9; canvas.height = height;
    let at = 0;
    setInterval(() => { at += 3; pen.fillStyle = `hsl(${at} 60% 50%)`; pen.fillRect(0, 0, canvas.width, canvas.height);
      for (let n = 0; n < 60; n++) { pen.fillStyle = `hsl(${n * 40 + at} 80% 60%)`; pen.fillRect((n * 97 + at) % canvas.width, (n * 53 + at / 2) % canvas.height, 40, 30); } }, 40);
    stream.addTrack(canvas.captureStream(25).getVideoTracks()[0]);
  }
  all.set(name, { out, stream, name, senders: [] });
  if (pc) { add(all.get(name)); await offer(); }
};
const add = (who) => {
  tell({ kind: 'called', id: who.stream.id, name: who.name });
  who.senders = who.stream.getTracks().map((track) => pc.addTransceiver(track, { direction: 'sendonly', streams: [who.stream] }));
};
window.go = async (name) => {
  const who = all.get(name);
  all.delete(name);
  for (const each of who.senders) each.stop();
  if (pc) await offer();
};
window.say = async (name, sound) => {
  const held = await context.decodeAudioData(Uint8Array.from(atob(sound), (each) => each.charCodeAt(0)).buffer);
  const node = context.createBufferSource();
  node.buffer = held;
  node.connect(all.get(name).out);
  const at = context.currentTime + 0.05;
  node.start(at);
  return performance.timeOrigin + performance.now() + (at - context.currentTime) * 1000;
};
window.numbers = async () => {
  const found = [...(await pc.getStats()).values()].filter((each) => each.type === 'outbound-rtp' && each.kind === 'video');
  return { asked: found.reduce((sum, each) => sum + each.pliCount + each.firCount, 0), keys: found.reduce((sum, each) => sum + each.keyFramesEncoded, 0), heights: found.map((each) => each.frameHeight), bytes: found.reduce((sum, each) => sum + each.bytesSent, 0) };
};
const listen = async (track) => {
  const held = new AudioContext({ sampleRate: 8000 }), out = held.createMediaStreamDestination();
  const holder = new Audio(); holder.muted = true; holder.srcObject = new MediaStream([track]); holder.play();
  held.createMediaStreamSource(new MediaStream([track])).connect(out);
  const reader = new MediaStreamTrackProcessor({ track: out.stream.getAudioTracks()[0] }).readable.getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    const got = new Float32Array(value.numberOfFrames);
    value.copyTo(got, { planeIndex: 0, format: 'f32-planar' });
    value.close();
    const small = Int16Array.from(got, (each) => Math.max(-32768, Math.min(32767, Math.round(each * 32768))));
    window.heard(btoa(String.fromCharCode(...new Uint8Array(small.buffer))));
  }
};
line.onmessage = async ({ data }) => {
  const got = JSON.parse(data);
  if (got.kind === 'ready') {
    pc?.close();
    pc = new RTCPeerConnection({ iceServers: [got.ice], iceTransportPolicy: 'relay' });
    pc.onicecandidate = ({ candidate }) => candidate && tell({ kind: 'ice', candidate });
    pc.ontrack = ({ track }) => listen(track);
    pc.addTransceiver('audio', { direction: 'recvonly' });
    for (const who of all.values()) add(who);
    await offer();
  }
  if (got.kind === 'answer') { await pc.setRemoteDescription(got.told); pc.answered(); }
  if (got.kind === 'ice') pc.addIceCandidate(got.candidate).catch(() => {});
};
</script>"""


class Relay:
    """A TURN server over TCP with just what two browsers need. A relayed address is only a name here: what one side sends to the
    other's goes straight to its connection."""

    def __init__(self):
        self.held, self.next, self.joined, self.bytes = {}, 40000, 0, 0
        self.key = hashlib.md5(f"{USER}:{REALM}:{WORD}".encode()).digest()
        self.server = None

    async def start(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    def stop(self):
        self.server.close()

    @staticmethod
    def told(kind, value):
        return struct.pack("!HH", kind, len(value)) + value + bytes(-len(value) % 4)

    @staticmethod
    def spot(port):
        """The relayed address with this port, as STUN writes one."""
        return struct.pack("!BBHI", 0, 1, port ^ (COOKIE >> 16), (198 << 24 | 51 << 16 | 100 << 8 | 7) ^ COOKIE)

    def answer(self, kind, mark, *parts, signed=True):
        body = b"".join(parts)
        if signed:
            head = struct.pack("!HHI", kind, len(body) + 24, COOKIE) + mark
            body += self.told(8, hmac.new(self.key, head + body, hashlib.sha1).digest())
        return struct.pack("!HHI", kind, len(body), COOKIE) + mark + body

    async def handle(self, reader, writer):
        self.joined += 1
        mine = {"port": 0, "channels": {}, "back": {}, "writer": writer}
        with contextlib.suppress(OSError, asyncio.IncompleteReadError):
            while True:
                head = await reader.readexactly(4)
                kind, size = struct.unpack("!HH", head)
                if kind & 0xC000:
                    data = (await reader.readexactly(size + -size % 4))[:size]
                    self.bytes += size
                    self.pass_on(mine, mine["channels"].get(kind), data)
                else:
                    rest = await reader.readexactly(size + 16)
                    self.asked(mine, kind, rest[4:16], self.parts(rest[16:]))
        self.held.pop(mine["port"], None)
        writer.close()

    @staticmethod
    def parts(body):
        found, at = {}, 0
        while at + 4 <= len(body):
            kind, size = struct.unpack_from("!HH", body, at)
            found.setdefault(kind, body[at + 4:at + 4 + size])
            at += 4 + size + -size % 4
        return found

    def pass_on(self, mine, port, data):
        other = self.held.get(port)
        if other is None or other["writer"].is_closing():
            return
        channel = other["back"].get(mine["port"])
        if channel:
            other["writer"].write(struct.pack("!HH", channel, len(data)) + data + bytes(-len(data) % 4))
        else:
            other["writer"].write(self.answer(0x0017, bytes(12), self.told(0x12, self.spot(mine["port"])), self.told(0x13, data), signed=False))

    def asked(self, mine, kind, mark, parts):
        writer = mine["writer"]
        port = struct.unpack_from("!H", parts[0x12], 2)[0] ^ (COOKIE >> 16) if 0x12 in parts else 0
        if kind == 0x0016:
            return self.pass_on(mine, port, parts.get(0x13, b""))
        if kind == 0x0001:
            return writer.write(self.answer(0x0101, mark, self.told(0x20, self.spot(9)), signed=False))
        if 8 not in parts:
            return writer.write(self.answer(kind | 0x0110, mark, self.told(9, b"\0\0\x04\x01Unauthorized"), self.told(0x14, REALM.encode()), self.told(0x15, b"once"), signed=False))
        out = []
        if kind == 0x0003:
            self.next += 1
            mine["port"] = self.next
            self.held[self.next] = mine
            out = [self.told(0x16, self.spot(self.next)), self.told(0x20, self.spot(9)), self.told(0x0D, struct.pack("!I", 600))]
        elif kind == 0x0004:
            out = [self.told(0x0D, parts.get(0x0D, struct.pack("!I", 600)))]
        elif kind == 0x0009:
            channel = struct.unpack_from("!H", parts[0x0C])[0]
            mine["channels"][channel], mine["back"][port] = port, channel
        writer.write(self.answer(kind | 0x0100, mark, *out))


class Meeting:
    """The meeting itself: who waits, who is in it, what was written, and what the others hear of the guest."""

    def __init__(self):
        self.guest = self.people = None
        self.asked, self.wrote, self.names, self.devices = [], [], [], []
        self.left = self.waits = False
        self.pcm, self.pieces = bytearray(), []
        self.relay = Relay()
        self.looked = set()
        self.app = Starlette(routes=[
            Route("/room/{kind}", self.room), Route("/people", lambda _: Response(PEOPLE, media_type="text/html")),
            Route("/signin", lambda _: Response("<!doctype html><title>Sign in</title><h1>Sign in to continue</h1><label>Email <input></label>", media_type="text/html")),
            Route("/room.js", lambda _: Response(ROOM_JS, media_type="text/javascript")), Route("/style.css", lambda _: Response(STYLE, media_type="text/css")),
            WebSocketRoute("/signal/{who}", self.signal)])

    @property
    def ice(self):
        return {"urls": "turn:turn.example.com:443?transport=tcp", "username": USER, "credential": WORD}

    async def start(self):
        self.folder = tempfile.TemporaryDirectory(prefix="meet-")
        key, seal = f"{self.folder.name}/key.pem", f"{self.folder.name}/cert.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2", "-subj", "/CN=meet.example.com",
                        "-keyout", key, "-out", seal], check=True, capture_output=True)
        await self.relay.start()
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=0, ssl_keyfile=key, ssl_certfile=seal, log_level="error", lifespan="off", timeout_graceful_shutdown=1, ssl_version=ssl.PROTOCOL_TLS_SERVER))
        self.serving = asyncio.create_task(self.server.serve())
        while not self.server.started:
            await asyncio.sleep(0.01)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]

    async def stop(self):
        self.server.should_exit = True
        self.relay.stop()
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self.serving, 5)
        self.folder.cleanup()

    async def room(self, request):
        kind = request.path_params["kind"]
        self.asked.append(kind)
        if kind == "member":
            return RedirectResponse("https://accounts.example.com/signin")
        if kind == "puzzle":
            return Response("<!doctype html><title>Check</title><h1>Verify you're human</h1><div role=checkbox aria-checked=false>I'm not a robot</div>", media_type="text/html")
        self.waits = kind == "waiting"
        if kind == "leaks":
            return Response(ROOM + LEAKS, media_type="text/html")
        return Response(ROOM.replace("<button id=showchat>", "<button id=showchat hidden>") if kind == "chatless" else ROOM, media_type="text/html",
                        headers={"Content-Security-Policy": POLICY if kind == "pictures" else STRICT})

    async def signal(self, socket):
        who = socket.path_params["who"]
        await socket.accept()
        setattr(self, who, socket)
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            while True:
                got = await socket.receive_json()
                kind = got["kind"]
                if kind == "ask":
                    self.name, self.devices = got["name"], got["devices"]
                    await (self.tell("wait") if self.waits else self.let_in())
                elif kind == "ready":
                    await self.tell("names", names=self.names)
                    if self.people:
                        await self.people.send_json({"kind": "ready", "ice": {**self.ice, "urls": f"turn:127.0.0.1:{self.relay.port}?transport=tcp"}})
                elif kind == "chat":
                    self.wrote.append(got["text"])
                    await self.tell("chat", who=self.name, text=got["text"])
                elif kind == "left":
                    self.left = True
                elif kind in ("offer", "answer", "ice", "called"):
                    other = self.people if who == "guest" else self.guest
                    if other:
                        await other.send_json(got)
        if getattr(self, who) is socket:
            setattr(self, who, None)

    async def tell(self, kind, **what):
        if self.guest:
            await self.guest.send_json({"kind": kind, **what})

    async def let_in(self):
        await self.tell("in", ice=self.ice)

    async def over(self, words):
        await self.tell("over", words=words)

    def heard(self, _, sound):
        got = base64.b64decode(sound)
        self.pieces.append((time.time(), len(self.pcm)))
        self.pcm += got

    async def look_up(self, host, port):
        self.looked.add(host)
        if host == "turn.example.com":
            return [RELAY]
        if host == "meet.example.com":
            return [PLACE]
        raise OSError("no such name")

    async def connect(self, address, port):
        """What the way out opens instead of the public address."""
        if address not in (PLACE, RELAY) or port != 443:
            raise AssertionError(f"the browser got out to {address}:{port}")
        return await asyncio.open_connection("127.0.0.1", self.relay.port if address == RELAY else self.port)


class Others:
    """The other people, in a browser of their own."""

    def __init__(self, meeting, browser):
        self.meeting, self.browser = meeting, browser

    async def start(self):
        self.context = await self.browser.new_context(ignore_https_errors=True)
        self.page = await self.context.new_page()
        await self.page.expose_binding("heard", self.meeting.heard)
        await self.page.goto(f"https://127.0.0.1:{self.meeting.port}/people")
        await self.page.wait_for_function("line.readyState === 1")

    async def stop(self):
        await self.context.close()

    async def come(self, name, height=0):
        self.meeting.names.append(name)
        await self.page.evaluate("([name, height]) => come(name, height)", [name, height])
        await self.meeting.tell("names", names=self.meeting.names)

    async def go(self, name):
        self.meeting.names.remove(name)
        await self.page.evaluate("(name) => go(name)", name)
        await self.meeting.tell("names", names=self.meeting.names)

    async def say(self, name, pcm):
        """Has somebody say this. When it starts, in seconds of time.time()."""
        await self.meeting.tell("speaking", who=name)
        return await self.page.evaluate("([name, sound]) => say(name, sound)", [name, base64.b64encode(wav(pcm)).decode()]) / 1000

    async def numbers(self):
        return await self.page.evaluate("numbers()")


def others_flags():
    return ["--autoplay-policy=no-user-gesture-required", "--disable-dev-shm-usage", "--disable-gpu"]


def wav(pcm, rate=RATE):
    out = io.BytesIO()
    with wave.open(out, "wb") as held:
        held.setnchannels(1)
        held.setsampwidth(2)
        held.setframerate(rate)
        held.writeframes(pcm)
    return out.getvalue()


def tone(hertz, seconds, loud=0.4):
    """A sound of one pitch that comes and goes softly."""
    count = int(RATE * seconds)
    return struct.pack(f"<{count}h", *(int(32767 * loud * min(1, at / 80, (count - at) / 80) * math.sin(2 * math.pi * hertz * at / RATE)) for at in range(count)))


def voice(words, speed=150, who="en"):
    """Somebody saying these words: a computer voice where the machine has one, else noise with the rhythm of speech."""
    program = shutil.which("espeak-ng")
    if program:
        made = subprocess.run([program, "--stdout", "-v", who, "-s", str(speed), words], capture_output=True, check=True).stdout
        rate, sound = struct.unpack_from("<I", made, 24)[0], made[44:]
        held = struct.unpack(f"<{len(sound) // 2}h", sound[:len(sound) // 2 * 2])
        step = rate / RATE
        return struct.pack(f"<{int(len(held) / step)}h", *(int(sum(held[int(at * step):int((at + 1) * step)]) / max(1, int((at + 1) * step) - int(at * step))) for at in range(int(len(held) / step))))
    dice, out = random.Random(words), []
    for word in words.split():
        pitch, count = dice.uniform(110, 190), int(RATE * (0.08 + 0.05 * len(word)))
        for at in range(count):
            shape = math.sin(math.pi * at / count)
            out.append(int(9000 * shape * (sum(math.sin(2 * math.pi * pitch * n * at / RATE) / n for n in range(1, 8)) / 2 + dice.uniform(-0.3, 0.3))))
        out += [0] * int(RATE * 0.06)
    return struct.pack(f"<{len(out)}h", *out)


def power(pcm, hertz):
    """How strong one pitch is in a sound, 1 when it is all there is."""
    found = struct.unpack(f"<{len(pcm) // 2}h", pcm[:len(pcm) // 2 * 2])
    if not any(found):
        return 0.0
    real = sum(each * math.cos(2 * math.pi * hertz * at / RATE) for at, each in enumerate(found))
    side = sum(each * math.sin(2 * math.pi * hertz * at / RATE) for at, each in enumerate(found))
    return 2 * (real * real + side * side) / len(found) / sum(each * each for each in found)


def shape(pcm, step=80):
    """How loud a sound is, every ten milliseconds."""
    found = struct.unpack(f"<{len(pcm) // 2}h", pcm[:len(pcm) // 2 * 2])
    return [math.sqrt(sum(each * each for each in found[at:at + step]) / step) for at in range(0, len(found) - step + 1, step)]


def alike(said, heard):
    """How much what was heard is like what was said, 1 at most, and after how many seconds of it that begins."""
    small, large = shape(said), shape(heard)
    best = (0.0, 0.0)
    mean = sum(small) / len(small)
    flat = [each - mean for each in small]
    own = math.sqrt(sum(each * each for each in flat))
    for at in range(max(1, len(large) - len(small) + 1)):
        part = large[at:at + len(small)]
        middle = sum(part) / len(small)
        other = math.sqrt(sum((each - middle) ** 2 for each in part))
        if other:
            best = max(best, (sum(a * (b - middle) for a, b in zip(flat, part)) / own / other, at / 100))
    return best


def begins(pcm, loud=600):
    """The sample at which a sound first gets loud, or nothing."""
    found = struct.unpack(f"<{len(pcm) // 2}h", pcm[:len(pcm) // 2 * 2])
    return next((at for at, each in enumerate(found) if abs(each) > loud), None)
