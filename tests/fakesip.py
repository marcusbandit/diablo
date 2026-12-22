"""A phone company that is all in this process: SIP over UDP, TCP and TLS, and sound over RTP. It reads and writes SIP with code of its own, so a
mistake of the hub's reader is not made twice. It treats a caller as one behind a router: it answers where the caller really came from, and
sends sound only to where sound came from, never to what an SDP says. What a caller does wrong is written down in `wrong`."""

import asyncio
import base64
import contextlib
import hashlib
import os
import re
import socket
import ssl
import struct
import subprocess
import time

from hub.parts.calls.sip import sound, srtp

USER, PASSWORD, CALLER, NUMBER = "alex", "example-password", "+4500000001", "+4512345678"
REALM, NONCE = "phone.example.com", "0a1b2c"


def certificate(folder, name="IP:127.0.0.1"):
    """(certificate, key) of an invented phone company, made on the spot."""
    paths = folder / "cert.pem", folder / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2", "-subj", "/CN=example.com",
                    "-addext", f"subjectAltName=DNS:example.com,{name}", "-out", paths[0], "-keyout", paths[1]], check=True, capture_output=True)
    return paths


class Said:
    """One message, read plainly."""

    LONG = {"v": "via", "f": "from", "t": "to", "i": "call-id", "m": "contact", "l": "content-length", "c": "content-type"}

    def __init__(self, raw):
        head, _, self.body = raw.partition(b"\r\n\r\n")
        self.first, *lines = head.decode().split("\r\n")
        self.headers = {}
        for line in lines:
            name, value = line.split(": ", 1)
            self.headers.setdefault(self.LONG.get(name.lower(), name.lower()), []).append(value)
        self.answer = self.first.startswith("SIP/2.0")
        self.method = "" if self.answer else self.first.split()[0]
        self.uri = "" if self.answer else self.first.split()[1]
        self.status = int(self.first.split()[1]) if self.answer else 0
        self.at = time.monotonic()

    def get(self, name):
        return self.headers.get(name, [""])[0]

    @property
    def number(self):
        return int(self.get("cseq").split()[0])

    @property
    def branch(self):
        return re.search(r"branch=([^;]+)", self.get("via"))[1]


class Link:
    """One caller's way in. `closed` is set when it is gone."""

    def __init__(self, provider, write, where, close):
        self.provider, self.write, self.where, self.close = provider, write, where, close
        self.open = True

    def send(self, text, body=b""):
        if self.open:
            self.write((text + f"Content-Length: {len(body)}\r\n\r\n").encode() + body)


class Provider:
    """Set what it does before the call; read what it got after it."""

    def __init__(self, transport="tls", srtp=True, cert=None):
        self.transport, self.srtp, self.cert = transport, srtp, cert
        self.got, self.wrong, self.calls, self.links, self.answers = [], [], [], [], []
        self.algorithm, self.challenge, self.stale_once = "MD5", 407, False
        self.no, self.no_lines = None, ""
        self.rings_s, self.answers_s = 0.02, 0.05
        self.deaf = set()
        self.registers = 200
        self.options = 200
        self.password = PASSWORD
        self.public = None
        self.least = 0
        self.session = None
        self.updates = True
        self.lock = "80"
        self.law = sound.A_LAW
        self.keys = 101
        self.plays = b""
        self.speaks = True
        self.loses = lambda n: False
        self.delays = lambda n: 0
        self.record_route = ()
        self.early = False
        self.drops_ack = 0
        self.crosses = False
        self.pongs = True
        self.reply_body = None
        self.only_public = False
        self.forks = ""
        self.forked = []
        self.glares = 0
        self.nonce = 0
        self.port = 0
        self._tasks = set()

    async def __aenter__(self):
        loop = asyncio.get_running_loop()
        self.end = None
        if self.transport == "udp":
            provider = self

            class Ear(asyncio.DatagramProtocol):
                def datagram_received(self, data, where):
                    link = next((each for each in provider.links if each.where == where), None)
                    if link is None:
                        link = Link(provider, lambda raw: provider.end.sendto(raw, where), where, lambda: None)
                        provider.links.append(link)
                    if data.strip():
                        provider.take(link, data)

            self.end, _ = await loop.create_datagram_endpoint(Ear, local_addr=("127.0.0.1", 0))
            self.port = self.end.get_extra_info("sockname")[1]
            return self
        context = None
        if self.transport == "tls":
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*self.cert)
        self.context = context
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", self.port, ssl=context)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        for call in self.calls:
            call.stop()
        self.hang()
        for task in list(self._tasks):
            task.cancel()
        if self.end is not None:
            self.end.close()
        else:
            self.server.close()

    def hang(self):
        """Breaks every connection."""
        for link in self.links:
            link.close()

    def shut(self):
        """Takes no new connection."""
        self.server.close()

    def later(self, work):
        task = asyncio.get_running_loop().create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _serve(self, reader, writer):
        link = Link(self, writer.write, writer.get_extra_info("peername"), writer.close)
        self.links.append(link)
        kept = b""
        with contextlib.suppress(OSError, ssl.SSLError):
            while data := await reader.read(65536):
                kept += data
                while True:
                    while kept.startswith(b"\r\n\r\n"):
                        kept = kept[4:]
                        self.got.append(None)
                        if self.pongs:
                            writer.write(b"\r\n")
                    end = kept.find(b"\r\n\r\n")
                    if end < 0:
                        break
                    whole = end + 4 + int(re.search(rb"Content-Length: (\d+)", kept[:end])[1])
                    if len(kept) < whole:
                        break
                    one, kept = kept[:whole], kept[whole:]
                    self.take(link, one)
        link.open = False
        with contextlib.suppress(OSError):
            writer.close()

    def named(self, method):
        return [each for each in self.got if each is not None and each.method == method]

    def statuses(self):
        return [each.status for each in self.answers]

    def say(self, link, request, status, reason, lines="", body=b"", tag="", contact=True):
        host, port = self.public or link.where
        vias = request.headers["via"]
        top = vias[0].replace(";rport", f";rport={port};received={host}")
        text = f"SIP/2.0 {status} {reason}\r\n" + "".join(f"Via: {via}\r\n" for via in [top, *vias[1:]])
        to = request.get("to") + (f";tag={tag}" if tag and "tag=" not in request.get("to") else "")
        text += f"From: {request.get('from')}\r\nt: {to}\r\ni: {request.get('call-id')}\r\nCSeq: {request.get('cseq')}\r\n"
        if contact:
            text += f"m: <sip:them@127.0.0.1:{self.port};transport={self.transport}>\r\n"
        link.send(text + lines + ("Content-Type: application/sdp\r\n" if body else ""), body)

    def take(self, link, raw):
        said = Said(raw)
        if said.answer:
            self.answers.append(said)
            for call in self.calls:
                call.answered(said)
            return
        if said.method in self.deaf:
            return
        again = next((each for each in self.named(said.method) if each.branch == said.branch and said.method not in ("ACK",)), None)
        self.got.append(said)
        if "alex:example" in raw.decode() or PASSWORD in raw.decode():
            self.wrong.append("the password went over the wire")
        if self.transport != "udp" and ";rport" not in said.get("via"):
            self.wrong.append("no rport")
        if again is not None:
            repeat = getattr(again, "repeat", None)
            if repeat:
                repeat()
            return
        if self.forks and f"tag={self.forks}" in said.get("to"):
            self.forked.append(said.method)
            if said.method != "ACK" and self.allowed(link, said):
                self.say(link, said, 200, "OK")
            return
        call = next((each for each in self.calls if each.id == said.get("call-id")), None)
        if said.method in ("ACK", "CANCEL"):
            if call is not None:
                call.link = link
                getattr(call, said.method.lower())(said)
            return
        if not self.allowed(link, said):
            return
        if call is not None and "tag=" in said.get("to"):
            call.link = link
            call.asked(said)
        elif said.method == "REGISTER":
            self.say(link, said, self.registers, "Whatever", "Min-Expires: 120\r\n" if self.registers == 423 else "")
            if self.registers == 423:
                self.registers = 200
        elif said.method == "OPTIONS":
            self.say(link, said, self.options, "Whatever")
        elif said.method == "INVITE":
            self.invited(link, said)
        else:
            self.say(link, said, 481, "Call/Transaction Does Not Exist")

    def allowed(self, link, said):
        if not self.challenge or said.method == "OPTIONS" and self.options == 200 and self.registers == 200:
            return True
        header, ask = ("proxy-authorization", "Proxy-Authenticate") if self.challenge == 407 else ("authorization", "WWW-Authenticate")
        given = dict(re.findall(r'(\w+)="?([^",]+)"?', said.get(header)))
        nonce = f"{NONCE}{self.nonce}"
        if given and given["nonce"] == nonce:
            if self.stale_once:
                self.stale_once, self.nonce = False, self.nonce + 1
                fresh = f'{ask}: Digest realm="{REALM}", nonce="{NONCE}{self.nonce}", stale=TRUE, qop="auth"\r\n'
                self.say(link, said, self.challenge, "Again", fresh, contact=False)
                return False

            def digest(text):
                return hashlib.new(given["algorithm"].replace("-", "").lower(), text.encode()).hexdigest()

            who, what = digest(f"{USER}:{REALM}:{self.password}"), digest(f"{said.method}:{said.uri}")
            if given["uri"] == said.uri and given["response"] == digest(f"{who}:{nonce}:{given['nc']}:{given['cnonce']}:auth:{what}"):
                return True
        asks = f'{ask}: Digest realm="{REALM}", nonce="{nonce}", algorithm={self.algorithm}, qop="auth,auth-int"\r\n'
        self.say(link, said, self.challenge, "Who are you", asks, contact=False)
        return False

    def invited(self, link, said):
        if self.least and int(said.get("session-expires").split(";")[0]) < self.least:
            return self.say(link, said, 422, "Session Interval Too Small", f"Min-SE: {self.least}\r\n", contact=False)
        if self.only_public and f"c=IN IP4 {self.public[0]}".encode() not in said.body:
            return self.say(link, said, 488, "Private IP in SDP", contact=False)
        call = Called(self, link, said)
        self.calls.append(call)
        self.later(call.ring())


class Called:
    """The phone that rings, and the one who picks it up."""

    def __init__(self, provider, link, invite):
        self.provider, self.link, self.invite = provider, link, invite
        self.id = invite.get("call-id")
        self.tag = "t" + os.urandom(4).hex()
        self.version = 0
        self.last = invite.number
        self.mine = 100
        self.cancelled = self.acked = self.over = False
        self.ended_by = ""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        self.sock.bind(("127.0.0.1", 0))
        self.where = None
        self.arrived, self.events, self.strip = [], [], bytearray()
        self.first_stamp = None
        self.locks = {}
        self.secrets = {"80": os.urandom(30), "32": os.urandom(30)}
        self.way = "sendrecv"
        self.expires = None
        self.waiting = {}
        self.sent = 0
        self.speaking = False
        self.read(invite.body)

    def read(self, body):
        """What the caller says about its sound."""
        text = body.decode()
        self.their_sdp = text
        self.their_version = int(re.search(r"o=- \d+ (\d+)", text)[1])
        self.unlock = None
        keys = {suite[-2:]: (tag, base64.b64decode(key)) for tag, suite, key in re.findall(r"a=crypto:(\d+) (\S+) inline:(\S+)", text)}
        if self.provider.srtp:
            if "RTP/SAVP" not in text:
                self.provider.wrong.append("no lock offered")
            self.their_keys = keys
        elif keys:
            self.provider.wrong.append("a key in the clear")

    def sdp(self, way=None):
        provider = self.provider
        self.version += 1
        port = self.sock.getsockname()[1]
        kinds = str(provider.law) + (f" {provider.keys}" if provider.keys else "")
        lines = ["v=0", f"o=- 7 {self.version} IN IP4 127.0.0.1", "s=-", "c=IN IP4 127.0.0.1", "t=0 0",
                 f"m=audio {port} {'RTP/SAVP' if provider.srtp and provider.lock else 'RTP/AVP'} {kinds}", f"a={way or self.way}"]
        if provider.keys:
            lines.append(f"a=rtpmap:{provider.keys} telephone-event/8000")
        if provider.srtp and provider.lock:
            tag, theirs = self.their_keys[provider.lock]
            suite = f"AES_CM_128_HMAC_SHA1_{provider.lock}"
            lines.append(f"a=crypto:{tag} {suite} inline:{base64.b64encode(self.secrets[provider.lock]).decode()}|2^31")
            if self.locks.get("keys") != (self.secrets[provider.lock], theirs):
                self.locks = {"keys": (self.secrets[provider.lock], theirs), "out": srtp.Lock(self.secrets[provider.lock], suite), "in": srtp.Unlock(theirs, suite)}
        return ("\r\n".join(lines) + "\r\n").encode()

    def say(self, request, status, reason, lines="", body=b""):
        self.provider.say(self.link, request, status, reason, lines, body, self.tag)

    async def ring(self):
        provider = self.provider
        self.say(self.invite, 100, "Trying")
        if provider.no and provider.no[0] is None:
            return
        await asyncio.sleep(provider.rings_s)
        if provider.no:
            self.say(self.invite, *provider.no, provider.no_lines)
            self.invite.repeat = lambda: self.say(self.invite, *provider.no, provider.no_lines)
            return
        body = self.sdp() if provider.early else b""
        self.say(self.invite, 183 if provider.early else 180, "Ringing", body=body)
        if provider.answers_s is None:
            return
        await asyncio.sleep(provider.answers_s)
        if not self.cancelled:
            await self.pick_up()

    async def pick_up(self):
        provider = self.provider
        session = provider.session or self.invite.get("session-expires")
        lines = "".join(f"Record-Route: {each}\r\n" for each in provider.record_route)
        lines += f"Allow: INVITE, ACK, BYE{', UPDATE' if provider.updates else ''}\r\n" + (f"Session-Expires: {session}\r\nRequire: timer\r\n" if session else "")
        body = provider.reply_body if provider.reply_body is not None else self.sdp()

        def yes():
            self.say(self.invite, 200, "OK", lines, body)

        self.invite.repeat = yes
        self.alive(session)
        provider.later(self.listen())
        yes()
        if provider.forks:
            provider.say(self.link, self.invite, 200, "OK", body=body, tag=provider.forks)
        for _ in range(8):
            await asyncio.sleep(0.05)
            if self.acked or self.over:
                return
            yes()
        provider.wrong.append("no ACK for the yes")

    def alive(self, session):
        """The call ends here when the caller is not heard of again within the time it asked for."""
        if self.expires is not None:
            self.expires.cancel()
        if session:
            self.expires = asyncio.get_running_loop().call_later(int(session.split(";")[0]), self.end, "time")

    def end(self, by):
        self.over = True
        self.ended_by = self.ended_by or by
        self.stop()

    def stop(self):
        self.speaking = False
        if self.expires is not None:
            self.expires.cancel()
        if self.sock.fileno() >= 0:
            asyncio.get_running_loop().remove_reader(self.sock.fileno())
            self.sock.close()

    def ack(self, said):
        if said.number != self.invite.number:
            waiting = self.waiting.pop(said.number, None)
            if waiting is not None and not waiting.done():
                waiting.set_result(said)
            return
        if self.provider.drops_ack:
            self.provider.drops_ack -= 1
            return
        if not self.provider.no and self.provider.challenge == 407 and not said.get("proxy-authorization"):
            self.provider.wrong.append("an ACK without the password")
        self.acked = True

    def cancel(self, said):
        if said.branch != self.invite.branch or said.uri != self.invite.uri or said.number != self.invite.number:
            self.provider.wrong.append("a CANCEL that fits nothing")
        self.cancelled = not self.provider.crosses
        self.say(said, 200, "OK")
        if self.provider.crosses:
            self.provider.later(self.pick_up())
        else:
            self.say(self.invite, 487, "Request Terminated")

    def asked(self, said):
        if self.tag not in said.get("to") or said.uri != f"sip:them@127.0.0.1:{self.provider.port};transport={self.provider.transport}":
            self.provider.wrong.append(f"a {said.method} to nobody")
        if said.headers.get("route", []) != list(reversed(self.provider.record_route)):
            self.provider.wrong.append(f"a {said.method} on another way")
        if said.number <= self.last:
            self.provider.wrong.append("a number that went back")
        self.last = said.number
        if self.provider.glares and said.method != "BYE":
            self.provider.glares -= 1
            return self.say(said, 491, "Request Pending")
        if self.over:
            return self.say(said, 481, "Call/Transaction Does Not Exist")
        if said.method == "BYE":
            self.say(said, 200, "OK")
            return self.end("caller")
        if said.method == "UPDATE" and not self.provider.updates:
            return self.say(said, 405, "Method Not Allowed")
        session = said.get("session-expires")
        self.alive(session)
        body = b""
        if said.body:
            before = self.their_sdp, self.their_version
            self.read(said.body)
            if self.their_version != before[1] + (self.their_sdp != before[0]):
                self.provider.wrong.append("a version that does not fit")
            body = self.sdp()
        self.say(said, 200, "OK", f"Session-Expires: {session}\r\n" if session else "", body)

    def answered(self, said):
        waiting = self.waiting.get((said.number, said.get("cseq").split()[1]))
        if said.get("call-id") == self.id and waiting is not None and not waiting.done():
            waiting.set_result(said)

    async def ask(self, method, lines="", body=b"", number=None, branch=None):
        """A request of the one who picked up, and what the caller answers. Asks once more when nothing comes, as UDP needs it."""
        self.mine += 1
        number = number or self.mine
        contact = re.search(r"<([^>]+)>", self.invite.get("contact"))[1]
        branch = branch or "z9hG4bK" + os.urandom(4).hex()
        text = (f"{method} {contact} SIP/2.0\r\nv: SIP/2.0/{self.provider.transport.upper()} 127.0.0.1:{self.provider.port};\r\n branch={branch}\r\n"
                f"From: {self.invite.get('to')};tag={self.tag}\r\nTo: {self.invite.get('from')}\r\nCall-ID: {self.id}\r\nCSeq: {number} {method}\r\nMax-Forwards: 70\r\n"
                f"Contact: <sip:them@127.0.0.1:{self.provider.port};transport={self.provider.transport}>\r\n{lines}" + ("Content-Type: application/sdp\r\n" if body else ""))
        self.waiting[number, method] = done = asyncio.get_running_loop().create_future()
        self.link.send(text, body)
        said = await asyncio.wait_for(done, 3)
        if method == "INVITE":
            self.link.send(text.replace("INVITE", "ACK").replace("Content-Type: application/sdp\r\n", ""))
        return said

    async def hang_up(self):
        said = await self.ask("BYE")
        self.end("them")
        return said

    async def move(self, way="sendrecv"):
        """Goes on with the sound from another place, and says so in a new INVITE."""
        old, self.sock = self.sock, socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        asyncio.get_running_loop().remove_reader(old.fileno())
        old.close()
        self.sock.setblocking(False)
        self.sock.bind(("127.0.0.1", 0))
        self.where = None
        asyncio.get_running_loop().add_reader(self.sock.fileno(), self.hear)
        self.way = way
        return await self.ask("INVITE", body=self.sdp())

    async def listen(self):
        """Hears what the caller says from now on, and speaks to where it came from."""
        loop = asyncio.get_running_loop()
        loop.add_reader(self.sock.fileno(), self.hear)
        start, number, stamp, self.speaking = None, 65500, sound.AROUND - 4000, True
        while self.speaking:
            if self.where is None or not self.provider.speaks:
                await asyncio.sleep(0.002)
                continue
            start = start or loop.time() - self.sent * 0.02
            at = self.sent * 320
            pcm = self.provider.plays[at:at + 320].ljust(320, b"\0")
            law, stamped = self.provider.law, (stamp + self.sent * 160) % sound.AROUND
            raw = sound.Packet(law, (number + self.sent) % 65536, stamped, 0x1234, sound.encode(law, pcm)).write()
            if "out" in self.locks:
                raw = self.locks["out"](raw)
            if not self.provider.loses(self.sent):
                loop.call_later(self.provider.delays(self.sent), self.throw, raw)
            self.sent += 1
            await asyncio.sleep(max(0, start + self.sent * 0.02 - loop.time()))

    def throw(self, raw):
        if self.sock.fileno() >= 0 and self.where is not None:
            self.sock.sendto(raw, self.where)

    def hear(self):
        with contextlib.suppress(OSError):
            while True:
                raw, where = self.sock.recvfrom(4096)
                if "in" in self.locks:
                    raw = self.locks["in"](raw)
                    if raw is None:
                        self.provider.wrong.append("sound under a wrong lock")
                        continue
                packet = sound.read(raw)
                self.where = where
                self.arrived.append((time.monotonic(), packet))
                if packet.kind == self.provider.keys:
                    self.events.append((packet.stamp, packet.marked, *struct.unpack("!BBH", packet.data)))
                    continue
                if packet.kind != self.provider.law:
                    self.provider.wrong.append("a code nobody agreed to")
                    continue
                self.first_stamp = packet.stamp if self.first_stamp is None else self.first_stamp
                at = (packet.stamp - self.first_stamp) % sound.AROUND * 2
                self.strip.extend(bytes(max(0, at + 320 - len(self.strip))))
                self.strip[at:at + 320] = sound.decode(packet.kind, packet.data)
