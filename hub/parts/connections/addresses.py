"""Which addresses the hub talks to for his connections."""

import ipaddress
import socket
from urllib.parse import urlsplit

from .wire import Problem

SHARED = ipaddress.ip_network("100.64.0.0/10")


def private_host(host):
    """Whether an address stays on his own network, where it may be plain http."""
    host = (host or "").rstrip(".").lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith((".local", ".lan", ".internal", ".home.arpa", ".localhost", ".ts.net"))
    return address.is_loopback or address.is_private or address in SHARED


def address(text):
    """An address as it is kept. Raises Problem for one no key may be sent to."""
    text = str(text or "").strip()
    try:
        found = urlsplit(text)
        port = found.port
    except ValueError:
        raise Problem("address") from None
    if found.scheme not in ("http", "https") or not found.hostname or found.username or found.password or any(c.isspace() for c in text) or len(text) > 2000:
        raise Problem("address")
    if found.scheme == "http" and not private_host(found.hostname):
        raise Problem("open_line")
    netloc = f"[{found.hostname}]" if ":" in found.hostname else found.hostname
    return found._replace(netloc=f"{netloc}:{port}" if port else netloc, fragment="").geturl()


def resolved(host):
    """Every address a name stands for now."""
    try:
        return [ipaddress.ip_address(found[4][0].partition("%")[0]) for found in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    except (OSError, ValueError):
        raise Problem("away") from None


def named_by(server, text):
    """An address that a server named, not he. It is https, and one on his own network only when the server is there too. Raises Problem."""
    try:
        text = address(text)
    except Problem:
        raise Problem("strange") from None
    found, home = urlsplit(text), private_host(urlsplit(server).hostname)
    if home:
        return text
    if found.scheme != "https" or private_host(found.hostname) or any(not each.is_global for each in resolved(found.hostname)):
        raise Problem("strange")
    return text


def origin(text):
    found = urlsplit(text)
    return f"{found.scheme}://{found.netloc}".lower()
