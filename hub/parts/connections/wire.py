"""Speaks to an MCP server: over HTTP (streamable HTTP, answers as JSON or as an event stream) or to a program on this box.

What a server says is only ever data. The hub offers it nothing in return, no sampling, no files and no questions
to him, and drops the instructions a server gives about itself. A redirect is refused, so a key goes to the address
it was typed for and nowhere else. Every call has one deadline for all of it, and an answer has a size.
"""

import itertools
import json
import os
import queue
import signal
import subprocess
import threading
import time
from pathlib import Path

import httpx

PROTOCOL = "2025-06-18"
ANSWER_BYTES = 4 * 1024 * 1024
PAGES = 20
ME = {"name": "diablo", "version": "1"}


class Problem(Exception):
    """Why a server could not be used, by a code words.py has the words for. It never carries what the server said."""

    def __init__(self, code, answer=None):
        super().__init__(code)
        self.code = code
        self.answer = answer


class Gone(Exception):
    """The server no longer knows this session. Nothing ran."""


class Deadline:
    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def left(self):
        left = self.end - time.monotonic()
        if left <= 0:
            raise Problem("slow")
        return left


def result_of(message):
    if not isinstance(message, dict):
        raise Problem("strange")
    if message.get("error") is not None:
        error = message["error"]
        raise Problem("refused", str(error.get("message") or "") if isinstance(error, dict) else "")
    found = message.get("result")
    if not isinstance(found, dict):
        raise Problem("strange")
    return found


class Link:
    """One server. `ask` and `tell` are what the two kinds do differently."""

    def __init__(self):
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        self.open = False
        self.used = time.monotonic()

    def start(self, deadline):
        if not self.lock.acquire(timeout=deadline.left()):
            raise Problem("slow")
        try:
            if self.open:
                return
            self.begin(deadline)
            said = self.ask("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": ME}, deadline)
            self.agreed(str(said.get("protocolVersion") or PROTOCOL))
            self.tell("notifications/initialized", deadline)
            self.open = True
        finally:
            self.lock.release()

    def begin(self, deadline):
        """Makes ready for a first word."""

    def agreed(self, version):
        """Takes the version both speak."""

    def call(self, method, params, deadline):
        self.used = time.monotonic()
        self.start(deadline)
        try:
            return self.ask(method, params, deadline)
        except Gone:
            self.close()
            self.start(deadline)
            try:
                return self.ask(method, params, deadline)
            except Gone:
                raise Problem("strange") from None

    def tools(self, deadline):
        found, cursor = [], None
        for _ in range(PAGES):
            page = self.call("tools/list", {"cursor": cursor} if cursor else {}, deadline)
            listed = page.get("tools")
            if not isinstance(listed, list):
                raise Problem("strange")
            found += [tool for tool in listed if isinstance(tool, dict) and isinstance(tool.get("name"), str) and tool["name"]]
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return found

    def close(self):
        self.open = False


class Http(Link):
    def __init__(self, address, headers=None, transport=None):
        super().__init__()
        self.address = address
        self.client = httpx.Client(headers=headers or {}, follow_redirects=False, trust_env=False, transport=transport)
        self.session = {}

    def begin(self, deadline):
        self.session = {}

    def agreed(self, version):
        self.session["MCP-Protocol-Version"] = version

    def close(self):
        super().close()
        self.session = {}

    def tell(self, method, deadline):
        self._send({"jsonrpc": "2.0", "method": method}, None, deadline)

    def ask(self, method, params, deadline):
        number = next(self.ids)
        return result_of(self._send({"jsonrpc": "2.0", "id": number, "method": method, "params": params}, number, deadline))

    def _send(self, message, number, deadline):
        left = deadline.left()
        headers = {"Accept": "application/json, text/event-stream", **self.session}
        try:
            with self.client.stream("POST", self.address, json=message, headers=headers, timeout=httpx.Timeout(left, connect=min(left, 6))) as reply:
                self._check(reply)
                if message["method"] == "initialize" and reply.headers.get("mcp-session-id"):
                    self.session["Mcp-Session-Id"] = reply.headers["mcp-session-id"]
                if number is None:
                    return None
                kind = reply.headers.get("content-type", "").partition(";")[0].strip().lower()
                return self._stream(reply, number, deadline) if kind == "text/event-stream" else self._whole(reply, deadline)
        except httpx.TimeoutException:
            raise Problem("slow") from None
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            raise Problem("away") from None

    def _check(self, reply):
        status = reply.status_code
        if status in (401, 403):
            raise Problem("key", reply.headers.get("www-authenticate", ""))
        if 300 <= status < 400:
            raise Problem("moved")
        if status == 404 and self.session.get("Mcp-Session-Id"):
            raise Gone()
        if status in (404, 405):
            raise Problem("no_server")
        if status == 429:
            raise Problem("busy")
        if status >= 400:
            raise Problem("away" if status >= 500 else "strange")

    def _bytes(self, reply, deadline):
        size = 0
        for chunk in reply.iter_bytes():
            size += len(chunk)
            if size > ANSWER_BYTES:
                raise Problem("large")
            deadline.left()
            yield chunk

    def _whole(self, reply, deadline):
        try:
            return json.loads(b"".join(self._bytes(reply, deadline)))
        except ValueError:
            raise Problem("no_server") from None

    def _stream(self, reply, number, deadline):
        waiting, data = b"", []
        for chunk in self._bytes(reply, deadline):
            *lines, waiting = (waiting + chunk).split(b"\n")
            for line in lines:
                line = line.rstrip(b"\r")
                if line.startswith(b"data:"):
                    data.append(line[5:].removeprefix(b" "))
                elif not line and data:
                    try:
                        message = json.loads(b"\n".join(data))
                    except ValueError:
                        message = None
                    data = []
                    if isinstance(message, dict) and message.get("id") == number and "method" not in message:
                        return message
        raise Problem("strange")


class Program(Link):
    """A server that is a program on this box. It gets a folder of its own as its home and none of the hub's own variables."""

    def __init__(self, command, folder, variables=None):
        super().__init__()
        self.command, self.folder, self.variables = list(command), Path(folder), variables or {}
        self.proc = None
        self.waiting = {}

    def begin(self, deadline):
        self.stop()
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        env = {"PATH": f"{Path.home() / '.local' / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}", "HOME": str(self.folder), "LANG": "C.UTF-8", **self.variables}
        try:
            self.proc = subprocess.Popen(self.command, cwd=self.folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
        except (OSError, ValueError):
            raise Problem("no_program") from None
        self.waiting = {}
        threading.Thread(target=self._listen, args=(self.proc, self.waiting), daemon=True).start()

    def call(self, method, params, deadline):
        if self.proc is None or self.proc.poll() is not None:
            self.open = False
        return super().call(method, params, deadline)

    def _listen(self, proc, waiting):
        while line := proc.stdout.readline(ANSWER_BYTES + 1):
            if len(line) > ANSWER_BYTES:
                break
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and "method" not in message and message.get("id") in waiting:
                waiting[message["id"]].put(message)
        _end(proc)
        for each in list(waiting.values()):
            each.put(None)

    def _write(self, message):
        try:
            self.proc.stdin.write(json.dumps(message).encode() + b"\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            raise Problem("stopped") from None

    def tell(self, method, deadline):
        self._write({"jsonrpc": "2.0", "method": method})

    def ask(self, method, params, deadline):
        number, waiting = next(self.ids), self.waiting
        waiting[number] = queue.Queue()
        try:
            self._write({"jsonrpc": "2.0", "id": number, "method": method, "params": params})
            if self.proc.poll() is not None:
                raise Problem("stopped")
            message = waiting[number].get(timeout=deadline.left())
        except queue.Empty:
            raise Problem("slow") from None
        finally:
            waiting.pop(number, None)
        if message is None:
            raise Problem("stopped")
        return result_of(message)

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            _end(proc)

    def close(self):
        super().close()
        self.stop()


def _end(proc):
    """Ends the program and everything it started, once."""
    if getattr(proc, "ended", False):
        return
    proc.ended = True
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    proc.wait()
