"""Which addresses the hub talks to for his connections."""

import ipaddress
import re
import socket
from urllib.parse import parse_qsl, urlsplit

import httpcore

from ... import webline
from .wire import Problem

SHARED = ipaddress.ip_network("100.64.0.0/10")
NUMBERS = re.compile(r"^(0x[0-9a-f]*|\d+)(\.(0x[0-9a-f]*|\d+)){0,3}$")
KEYS = {"pass", "passwd", "pwd", "auth", "authorization", "credential", "credentials", "signature", "sig", "pat", "jwt", "bearer"}
KEY_END = re.compile(r"(?:key|token|secret|password)s?$", re.I)
UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)
WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")


def private_host(host):
    """Whether an address stays on his own network, where it may be plain http."""
    host = (host or "").rstrip(".").lower()
    try:
        address = ipaddress.ip_address(socket.inet_ntoa(socket.inet_aton(host)) if NUMBERS.match(host) else host)
        address = getattr(address, "ipv4_mapped", None) or address
    except (ValueError, OSError):
        if NUMBERS.match(host):
            return False
        return "." not in host or host.endswith((".local", ".lan", ".internal", ".home.arpa", ".localhost", ".ts.net"))
    return address.is_loopback or address.is_private or address in SHARED


def keyed(query):
    """Whether an address carries what looks like a key behind its question mark, also one without a name."""
    for name, value in parse_qsl(query, keep_blank_values=True):
        words = [name.lower(), *(word.lower() for word in WORD.findall(name))]
        if value and (name.lower() == "code" or any(word in KEYS or KEY_END.search(word) for word in words)):
            return True
        if any(len(each) >= 32 and re.fullmatch(r"[A-Za-z0-9_.~+/=-]+", each) and re.search(r"\d", each) and not UUID.match(each) for each in (name, value)):
            return True
    return False


def address(text, his=True):
    """An address as it is kept, when he gave it or else a server. Raises Problem for one no key may be sent to."""
    text = str(text or "").strip()
    try:
        found = urlsplit(text)
        port = found.port
    except ValueError:
        raise Problem("address") from None
    if found.scheme not in ("http", "https") or not found.hostname or found.username or found.password or not text.isascii() or not text.isprintable() or " " in text or len(text) > 2000:
        raise Problem("address")
    if found.scheme == "http" and not private_host(found.hostname):
        raise Problem("open_line")
    if his and keyed(found.query):
        raise Problem("address_key")
    netloc = f"[{found.hostname}]" if ":" in found.hostname else found.hostname
    return found._replace(netloc=f"{netloc}:{port}" if port else netloc, fragment="").geturl()


def resolved(host, deadline):
    """Every address a name stands for now."""
    try:
        return [ipaddress.ip_address(found.partition("%")[0]) for found in webline.found(host, None, deadline.left())]
    except httpcore.ConnectTimeout:
        raise Problem("slow") from None
    except (httpcore.ConnectError, ValueError):
        raise Problem("away") from None


def at_home(server, deadline):
    """Whether a server is on his own network. A name of his tailnet's kind can be anybody's, so there it counts where it leads."""
    host = (urlsplit(server).hostname or "").rstrip(".")
    return private_host(host) and (not host.endswith(".ts.net") or all(private_host(str(each)) for each in resolved(host, deadline)))


def named_by(text, home, deadline):
    """An address that a server named, not he. It is https, and one on his own network only when the server is at home too. Raises Problem."""
    try:
        text = address(text, his=False)
    except Problem:
        raise Problem("strange") from None
    found = urlsplit(text)
    if home:
        return text
    if found.scheme != "https" or private_host(found.hostname) or any(not each.is_global for each in resolved(found.hostname, deadline)):
        raise Problem("strange")
    return text


def origin(text):
    found = urlsplit(text)
    return f"{found.scheme}://{found.netloc}".lower().removesuffix({"https": ":443", "http": ":80"}.get(found.scheme, " "))
