"""The network under what a stranger answers, a connection or a skill from the web: every read, write, name lookup and handshake ends at one deadline.

httpx counts its timeout anew for each read, so a server that sends one letter at a time would never run into it.
"""

import ipaddress
import socket
import threading
import time

import httpcore
import httpx

_now = threading.local()


class within:
    """Everything this thread sends or reads inside ends at the deadline, and with public it goes nowhere on his own network."""

    def __init__(self, deadline, public=False):
        self.end, self.public = deadline.end, public

    def __enter__(self):
        _now.end, _now.public = self.end, self.public

    def __exit__(self, *_):
        _now.end, _now.public = None, False


def _left(timeout, error):
    end = getattr(_now, "end", None)
    if end is None:
        return timeout
    left = end - time.monotonic()
    if left <= 0:
        raise error("the deadline passed")
    return left if timeout is None else min(timeout, left)


class Stream(httpcore.NetworkStream):
    def __init__(self, stream):
        self.stream = stream

    def read(self, max_bytes, timeout=None):
        return self.stream.read(max_bytes, _left(timeout, httpcore.ReadTimeout))

    def write(self, buffer, timeout=None):
        for at in range(0, len(buffer), 65536):
            self.stream.write(buffer[at:at + 65536], _left(timeout, httpcore.WriteTimeout))

    def close(self):
        self.stream.close()

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        return Stream(self.stream.start_tls(ssl_context, server_hostname, _left(timeout, httpcore.ConnectTimeout)))

    def get_extra_info(self, info):
        return self.stream.get_extra_info(info)


def _found(host, port, timeout):
    """The addresses of a name. The lookup itself cannot be stopped, so a thread is left to it when it takes too long."""
    out = []

    def ask():
        try:
            out.extend(dict.fromkeys(row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
        except (OSError, UnicodeError):
            pass

    asking = threading.Thread(target=ask, daemon=True)
    asking.start()
    asking.join(timeout)
    if asking.is_alive():
        raise httpcore.ConnectTimeout("the name took too long")
    if not out:
        raise httpcore.ConnectError("no such name")
    return out


class Backend(httpcore.NetworkBackend):
    def __init__(self):
        self.under = httpcore.SyncBackend()

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        failed = None
        for address in _found(host, port, _left(timeout, httpcore.ConnectTimeout)):
            if getattr(_now, "public", False) and not ipaddress.ip_address(address.partition("%")[0]).is_global:
                raise httpcore.ConnectError("not a public address")
            try:
                return Stream(self.under.connect_tcp(address, port, _left(timeout, httpcore.ConnectTimeout), local_address, socket_options))
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as error:
                failed = error
        raise failed


class Transport(httpx.HTTPTransport):
    def __init__(self):
        super().__init__(trust_env=False)
        self._pool.close()
        self._pool = httpcore.ConnectionPool(ssl_context=httpx.create_ssl_context(trust_env=False), max_connections=10, keepalive_expiry=30,
                                             network_backend=Backend())
