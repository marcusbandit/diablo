"""One line at a time to a process on this box: a unix socket beside a named pipe.

A mailbox is a path, such as ~/.local/state/diablo/think.in. Whoever listens there answers the socket at
`<path>.sock` and the named pipe at the path itself, which the hub (over ssh) and scripts still write to. A writer
tries the socket and falls back to the pipe, so either end may be the older one.
"""

import logging
import os
import select
import socket
import threading
import time
from pathlib import Path

log = logging.getLogger("diablo.platform")

SEND_S = 5.0
RETRY_S = 2.0
WAITING = 16


def socket_path(path):
    return Path(f"{path}.sock")


class Writer:
    """An open way to one listener. Use it as a context manager; line() sends one line."""

    def __init__(self, write, close):
        self._write = write
        self.close = close

    def line(self, text):
        self._write(text.rstrip("\n").encode() + b"\n")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def reach(path):
    """A Writer to whoever listens at path. Raises OSError when nobody does."""
    link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    link.settimeout(SEND_S)
    try:
        link.connect(str(socket_path(path)))
        return Writer(link.sendall, link.close)
    except OSError:
        link.close()
    fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
    return Writer(lambda data: os.write(fd, data), lambda: os.close(fd))


class Listener:
    """Reads both ends of a mailbox on one thread and puts every line that says something in sink."""

    def __init__(self, path, sink, name):
        self.path = Path(path)
        self.sink = sink
        self.name = name
        self.pipe = None
        self.server = None
        self.buffers = {}

    def start(self):
        thread = threading.Thread(target=self.loop, name=f"mailbox-{self.name}", daemon=True)
        thread.start()
        return thread

    def _open_pipe(self):
        while self.pipe is None:
            try:
                if not self.path.exists():
                    os.mkfifo(self.path)
                self.pipe = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
                self.buffers[self.pipe] = b""
            except OSError as error:
                log.warning("%s: fifo open failed, retrying: %s", self.name, error)
                time.sleep(RETRY_S)

    def _open_socket(self):
        """Without a socket, such as in a folder with too long a name, the pipe does it alone."""
        where = socket_path(self.path)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            where.unlink(missing_ok=True)
            server.bind(str(where))
            os.chmod(where, 0o600)
            server.listen(WAITING)
            server.setblocking(False)
        except OSError as error:
            log.warning("%s: no socket, the fifo only: %s", self.name, error)
            server.close()
            return
        self.server = server

    def _take(self, key, chunk):
        *lines, self.buffers[key] = (self.buffers[key] + chunk).split(b"\n")
        for raw in lines:
            line = raw.decode("utf-8", errors="replace")
            if line.strip():
                self.sink.put(line)

    def _read_pipe(self):
        try:
            self._take(self.pipe, os.read(self.pipe, 65536))
        except BlockingIOError:
            return
        except OSError as error:
            log.warning("%s: fifo read failed, reopening: %s", self.name, error)
            self.buffers.pop(self.pipe, None)
            try:
                os.close(self.pipe)
            except OSError:
                pass
            self.pipe = None
            self._open_pipe()

    def _read_link(self, link):
        try:
            chunk = link.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            chunk = b""
        if chunk:
            self._take(link, chunk)
            return
        self._take(link, b"\n")
        self.buffers.pop(link)
        link.close()

    def _accept(self):
        try:
            link, _ = self.server.accept()
        except OSError:
            return
        link.setblocking(False)
        self.buffers[link] = b""

    def loop(self):
        self._open_pipe()
        self._open_socket()
        while True:
            links = [key for key in self.buffers if key is not self.pipe]
            ready, _, _ = select.select([self.pipe, *([self.server] if self.server else []), *links], [], [], 1.0)
            for key in ready:
                if key is self.server:
                    self._accept()
                elif key is self.pipe:
                    self._read_pipe()
                else:
                    self._read_link(key)


def listen(path, sink, name=""):
    return Listener(path, sink, name or Path(path).name).start()
