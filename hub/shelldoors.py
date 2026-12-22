"""The two sockets his shut-in shell (hub/sandbox.py) may use, each a small door of the hub's own in front of the real one.

ssh: an agent holds his keys and signs with them. The door lets a client list the keys and sign, and nothing else, so no session can
take the keys out of it for the others. It signs a login only when ssh has said which box it is for, with that box's own word for it
(session-bind, OpenSSH 8.9 and later), and never for the box the hub is on: that login would lead out of the shell.

tailscale: the door answers what is there and pings it. The user of the hub may be tailscale's operator, who can change it and
serve files, so the real socket is not for a shell.
"""

import logging
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

FAILURE, SUCCESS = b"\x05", b"\x06"
LIST, SIGN, EXTENSION, LOGIN = 11, 13, 27, 50
BIND = b"session-bind@openssh.com"
MESSAGE_MAX = 256 * 1024
AGENT_S = 10
HOST_KEYS = Path("/etc/ssh")
TAILSCALE = Path("/run/tailscale/tailscaled.sock")
LOOKS = re.compile(rb"^(?:GET /localapi/v0/(?:status|whois|serve-config)|POST /localapi/v0/ping)(?:\?[^ ]*)? HTTP/1\.[01]\r\n")
ODD = re.compile(rb"\r\n(?:transfer-encoding|upgrade|expect)[ \t]*:|(?<!\r)\n|\r(?!\n)", re.I)
REFUSED = b"this shell may look at the tailnet and not change it"


def exactly(stream, size):
    got = b""
    while len(got) < size:
        more = stream.recv(size - len(got))
        if not more:
            raise EOFError
        got += more
    return got


def message(stream):
    size = struct.unpack(">I", exactly(stream, 4))[0]
    if not 0 < size <= MESSAGE_MAX:
        raise EOFError
    return exactly(stream, size)


def framed(body):
    return struct.pack(">I", len(body)) + body


def string(body, at):
    size = struct.unpack_from(">I", body, at)[0]
    end = at + 4 + size
    if end > len(body):
        raise ValueError("cut short")
    return body[at + 4:end], end


def own_keys():
    """The keys this box shows to who comes in over ssh."""
    import base64

    found = set()
    for path in HOST_KEYS.glob("ssh_host_*.pub"):
        try:
            found.add(base64.b64decode(path.read_text().split()[1]))
        except (OSError, ValueError, IndexError):
            continue
    return found


class Signer:
    """One client of the door to the agent, and what ssh has said on it so far."""

    def __init__(self, own):
        self.own, self.boxes = own, {}

    def passes(self, body):
        """Whether the agent hears this at all."""
        try:
            return self.right(body)
        except (ValueError, struct.error, IndexError):
            return False

    def right(self, body):
        kind = body[0]
        if kind == LIST:
            return True
        if kind == EXTENSION:
            return string(body, 1)[0] == BIND
        if kind != SIGN:
            return False
        _, at = string(body, 1)
        data, _ = string(body, at)
        if data.startswith(b"SSHSIG"):
            return True
        login, at = string(data, 0)
        return bool(self.own) and data[at:at + 1] == bytes([LOGIN]) and login in self.boxes and self.boxes[login] not in self.own

    def heard(self, body, answer):
        """The agent has checked a binding against the box's own signature, so only one it took counts."""
        if body[0] == EXTENSION and answer[:1] == SUCCESS:
            box, at = string(body, string(body, 1)[1])
            self.boxes[string(body, at)[0]] = box


def sign_for(client, real, own):
    signer = Signer(own)
    with client, socket.socket(socket.AF_UNIX) as agent:
        agent.connect(str(real))
        while True:
            body = message(client)
            if not signer.passes(body):
                client.sendall(framed(FAILURE))
                continue
            agent.sendall(framed(body))
            answer = message(agent)
            signer.heard(body, answer)
            client.sendall(framed(answer))


def look_for(client, real):
    with client:
        client.settimeout(AGENT_S)
        head = b""
        while b"\r\n\r\n" not in head:
            more = client.recv(8192)
            if not more or len(head) > 32768:
                return
            head += more
        head, _, rest = head.partition(b"\r\n\r\n")
        said = re.search(rb"\r\ncontent-length[ \t]*:[ \t]*(\d{1,5})[ \t]*(?:\r\n|$)", head, re.I)
        twice = len(re.findall(rb"\r\ncontent-length", head, re.I)) > 1
        if not LOOKS.match(head + b"\r\n") or ODD.search(head) or twice or len(rest) > int(said.group(1) if said else 0):
            client.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(REFUSED), REFUSED))
            return
        head = re.sub(rb"\r\nconnection[ \t]*:[^\r\n]*", b"", head, flags=re.I) + b"\r\nConnection: close"
        with socket.socket(socket.AF_UNIX) as there:
            there.settimeout(60)
            there.connect(str(real))
            there.sendall(head + b"\r\n\r\n" + rest + exactly(client, int(said.group(1) if said else 0) - len(rest)))
            while True:
                more = there.recv(65536)
                if not more:
                    return
                client.sendall(more)


class Door:
    """A socket at a place, answered by a thread for each who comes."""

    def __init__(self, at, answer):
        self.at, self.answer = Path(at), answer
        self.at.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.at.unlink(missing_ok=True)
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.bind(str(self.at))
        self.socket.listen(16)
        threading.Thread(target=self.stand, name=f"door {self.at.name}", daemon=True).start()

    def stand(self):
        while True:
            try:
                client, _ = self.socket.accept()
            except OSError:
                return
            threading.Thread(target=self.one, args=(client,), name=f"door {self.at.name}", daemon=True).start()

    def one(self, client):
        try:
            self.answer(client)
        except (EOFError, OSError, struct.error, ValueError):
            client.close()

    def open(self):
        return self.socket.fileno() >= 0 and self.at.exists()

    def close(self):
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()
        self.at.unlink(missing_ok=True)


def agent(at, keys):
    """An ssh agent of the hub with these keys. The process, or nothing when there is none to be had."""
    if not shutil.which("ssh-agent"):
        return None
    at.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    at.unlink(missing_ok=True)
    try:
        proc = subprocess.Popen(["ssh-agent", "-D", "-a", str(at)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if at.exists() or proc.poll() is not None:
                break
            threading.Event().wait(0.02)
        for each in keys:
            added = subprocess.run(["ssh-add", "-q", each], env={**os.environ, "SSH_AUTH_SOCK": str(at), "SSH_ASKPASS_REQUIRE": "never"}, stdin=subprocess.DEVNULL,
                                   capture_output=True, text=True, timeout=AGENT_S)
            if added.returncode:
                logger.warning("the ssh agent did not take a key: %s", added.stderr.strip()[-200:])
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning("no ssh agent for his shell: %s", error)
        return None
    return proc
