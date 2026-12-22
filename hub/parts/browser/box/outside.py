"""The one way out of the browser's sandbox: a proxy that only connects to public addresses.

The browser has no network of its own (outfit.sh). It hands every connection to this proxy over a unix
socket. A name is looked up here, once, and the connection goes to the address that was looked at, so a
name that points somewhere else a moment later changes nothing. His own networks are refused also where
they have public IPv6 addresses.
"""

import asyncio
import ipaddress
import json
import logging
import os
import re
import subprocess
import time
from urllib.parse import urlsplit

log = logging.getLogger("diablo.browser")

HEAD_BYTES = 64 * 1024
FIRST_S, CONNECT_S, OWN_S = 30, 12, 60
MAIL_PORTS = {25, 465, 587}
HOME_NAMES = (".local", ".lan", ".internal", ".home.arpa", ".localhost", ".ts.net")
HOLDS_V4 = [ipaddress.ip_network(each) for each in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32", "::/96")]


class Refused(Exception):
    """The browser may not go there."""


def own_networks(run=subprocess.run):
    """The networks this box is in. A home gets a /56 of public IPv6 addresses at most sites, so all of that counts. The public address
    the home shares counts too, since its router may answer to it from inside. Tailscale knows that one. When the box
    cannot say which networks it is in, all of IPv6 counts as its own."""
    def asked(*command):
        return json.loads(run(command, capture_output=True, text=True, timeout=5).stdout)

    try:
        listed = asked("ip", "-j", "addr")
    except (OSError, ValueError, subprocess.SubprocessError):
        log.warning("the networks of this box cannot be read, so the browser gets no IPv6")
        listed = [{"addr_info": [{"local": "::", "prefixlen": 0}]}]
    try:
        seen = [str(each).rpartition(":")[0].strip("[]") for each in (asked("tailscale", "status", "--json", "--peers=false").get("Self") or {}).get("Addrs") or []]
        listed.append({"addr_info": [{"local": each, "prefixlen": 128 if ":" in each else 32} for each in seen]})
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    found = []
    for link in listed:
        for each in link.get("addr_info") or []:
            try:
                address = ipaddress.ip_address(each["local"])
                length = int(each["prefixlen"])
            except (KeyError, ValueError):
                continue
            found.append(ipaddress.ip_network((address, min(length, 56) if address.version == 6 else length), strict=False))
    return found


def public(address, own=()):
    address = getattr(address, "ipv4_mapped", None) or address
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if address.version == 6 and any(address in each for each in HOLDS_V4):
        return False
    return not any(address in each for each in own if each.version == address.version)


def literal(host):
    try:
        return bool(ipaddress.ip_address(host.partition("%")[0]))
    except ValueError:
        return False


async def look_up(host, port):
    """Every address of a name, in the order the box would try them. The dot at the end keeps the box from completing it to a name at home."""
    found = await asyncio.get_running_loop().getaddrinfo(host if literal(host) else f"{host}.", port, type=1)
    return list(dict.fromkeys(entry[4][0] for entry in found))


class WayOut:
    """`look_up` is replaced by the tests, which serve their sites on this machine under invented names."""

    def __init__(self, look_up=look_up, connect=asyncio.open_connection, own=None, may=None):
        self.look_up, self.connect = look_up, connect
        self.own = own_networks if own is None else own
        self.may = may or public
        self.server = None
        self.known = None

    async def networks(self):
        now = time.monotonic()
        if self.known is None or now - self.known[0] > OWN_S:
            self.known = now, await asyncio.to_thread(self.own)
        return self.known[1]

    async def address(self, host, port):
        """Where a connection to this name may go: nothing when the name leads nowhere. Raises Refused."""
        name = host.strip("[]").rstrip(".").lower()
        if port in MAIL_PORTS or not name or "." not in name and not literal(name) or name.endswith(HOME_NAMES):
            raise Refused(host)
        try:
            found = [ipaddress.ip_address(each.partition("%")[0]) for each in await self.look_up(name, port)]
        except (OSError, UnicodeError, ValueError):
            return None
        own = await self.networks()
        if not found or not all(self.may(each, own) for each in found):
            raise Refused(host)
        return [str(each) for each in found]

    async def start(self, path):
        if os.path.exists(path):
            os.unlink(path)
        self.server = await asyncio.start_unix_server(self.handle, path, limit=HEAD_BYTES)
        os.chmod(path, 0o600)

    async def stop(self):
        if self.server:
            self.server.close()

    async def handle(self, reader, writer):
        try:
            await self.serve(reader, writer)
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ValueError):
            pass
        finally:
            writer.close()

    async def serve(self, reader, writer):
        """One connection. A plain request that leads nowhere gets no answer at all, whatever the reason: a page would take any answer for one
        of the address it asked, and could tell a machine at home from a name that does not exist."""
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), FIRST_S)
        line, _, rest = head.partition(b"\r\n")
        method, target, version = line.decode("latin-1").split(" ", 2)
        tunnel = method == "CONNECT"
        found = urlsplit(f"//{target}" if tunnel else target)
        host, port = found.hostname or "", found.port or 80
        if not tunnel and found.scheme != "http":
            return await say(writer, 400, "Bad Request")
        try:
            addresses = await self.address(host, port)
        except Refused:
            log.info("refused a connection to an address that is not public")
            return await say(writer, 403, "Forbidden") if tunnel else None
        joined = await self.reach(addresses or [], port)
        if joined is None:
            return await say(writer, 502, "Bad Gateway") if tunnel else None
        far_reader, far_writer = joined
        if tunnel:
            writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
        else:
            path = re.sub(r"^[a-z]+://[^/?#]*", "", target, flags=re.I).partition("#")[0]
            path = path if path.startswith("/") else f"/{path}"
            kept = [each for each in rest.split(b"\r\n") if each and each.split(b":", 1)[0].strip().lower() not in (b"proxy-connection", b"connection", b"proxy-authorization")]
            far_writer.write(b"\r\n".join([f"{method} {path} {version}".encode("latin-1"), *kept, b"Connection: close", b"", b""]))
        await asyncio.gather(carry(reader, far_writer), carry(far_reader, writer))

    async def reach(self, addresses, port):
        for address in addresses:
            try:
                return await asyncio.wait_for(self.connect(address, port), CONNECT_S)
            except (OSError, asyncio.TimeoutError):
                continue
        return None


async def say(writer, code, words):
    writer.write(f"HTTP/1.1 {code} {words}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
    await writer.drain()


async def carry(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()
