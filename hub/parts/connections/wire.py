"""Speaks to an MCP server: over HTTP (streamable HTTP, answers as JSON or as an event stream) or to a program on this box.

What a server says is only ever data. The hub offers it nothing in return, no sampling, no files and no questions
to him, and drops the instructions a server gives about itself. A redirect is refused, so a key goes to the address
it was typed for and nowhere else. Every call has one deadline for all of it, and an answer has a size.
"""

import contextlib
import itertools
import json
import logging
import math
import os
import queue
import selectors
import signal
import subprocess
import threading
import time
from pathlib import Path

import httpx

from ... import webline

logging.getLogger("httpx").setLevel(logging.WARNING)

PROTOCOL = "2025-06-18"
ANSWER_BYTES = 4 * 1024 * 1024
PAGES = 20
NESTED = 100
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
    """The time and the room everything of one call shares."""

    def __init__(self, seconds):
        self.end = time.monotonic() + seconds
        self.room = ANSWER_BYTES

    def left(self):
        left = self.end - time.monotonic()
        if left <= 0:
            raise Problem("slow")
        return left

    def took(self, size):
        self.room -= size
        if self.room < 0:
            raise Problem("large")


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("no such number")
    return value


def _none(word):
    raise ValueError(f"{word} is no JSON")


def _nested(value):
    """How deep the lists and objects of a value go."""
    depth, level = 0, [value]
    while level := [each for held in level if isinstance(held, (dict, list)) for each in (held.values() if isinstance(held, dict) else held)]:
        depth += 1
        if depth > NESTED:
            raise ValueError("nested too deep")


def read(raw):
    """What a server sent as JSON, of nothing but what the hub can keep and pass on. Raises ValueError."""
    text = raw.decode("utf-8", "replace")
    try:
        found = json.loads(text, parse_constant=_none, parse_float=_number)
        _nested(found)
        if "\\ud" in text.lower():
            whole = json.dumps(found, ensure_ascii=False).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
            found = json.loads(whole)
    except RecursionError:
        raise ValueError("nested too deep") from None
    return found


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
        self.finished = False
        self.used = time.monotonic()

    def start(self, deadline):
        if not self.lock.acquire(timeout=deadline.left()):
            raise Problem("slow")
        try:
            self.still()
            if self.open:
                return
            self.begin(deadline)
            self.still()
            said = self.ask("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": ME}, deadline)
            self.agreed(str(said.get("protocolVersion") or PROTOCOL))
            self.tell("notifications/initialized", deadline)
            self.open = True
        finally:
            self.lock.release()

    def still(self):
        """Raises Problem once the link is finished, and leaves nothing of it running."""
        if self.finished:
            self.close()
            raise Problem("off")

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
        """Ends the session. The next call opens another."""
        self.open = False

    def finish(self):
        """Ends the link for good, also for a call that waits to start it."""
        self.finished = True
        self.close()

    def retire(self):
        """Another link takes its place."""
        self.finish()


class Http(Link):
    def __init__(self, address, headers=None, transport=None):
        super().__init__()
        self.address = address
        self.client = httpx.Client(headers=headers or {}, follow_redirects=False, trust_env=False, transport=transport or webline.Transport())
        self.session = {}

    def begin(self, deadline):
        self.session = {}

    def agreed(self, version):
        self.session["MCP-Protocol-Version"] = version

    def close(self):
        super().close()
        self.session = {}

    def finish(self):
        super().finish()
        self.client.close()

    def retire(self):
        """Another link takes its place, as with a renewed token. The calls under way end by themselves."""

    def tell(self, method, deadline):
        self._send({"jsonrpc": "2.0", "method": method}, None, deadline)

    def ask(self, method, params, deadline):
        number = next(self.ids)
        return result_of(self._send({"jsonrpc": "2.0", "id": number, "method": method, "params": params}, number, deadline))

    def _send(self, message, number, deadline):
        left = deadline.left()
        headers = {"Accept": "application/json, text/event-stream", "Accept-Encoding": "identity", **self.session}
        try:
            with webline.within(deadline), self.client.stream("POST", self.address, json=message, headers=headers, timeout=httpx.Timeout(left, connect=min(left, 6))) as reply:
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
        except RuntimeError:
            self.still()
            raise

    def _check(self, reply):
        status = reply.status_code
        if status in (401, 403):
            raise Problem("key" if status == 401 else "not_allowed", reply.headers.get("www-authenticate", ""))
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
        if reply.headers.get("content-encoding", "identity").strip().lower() != "identity":
            raise Problem("strange")

    def _bytes(self, reply, deadline):
        for chunk in reply.iter_raw():
            deadline.took(len(chunk))
            deadline.left()
            yield chunk

    def _whole(self, reply, deadline):
        try:
            return read(b"".join(self._bytes(reply, deadline)))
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
                        message = read(b"\n".join(data))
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
        self.running = None

    def begin(self, deadline):
        self.close()
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        env = {"PATH": f"{Path.home() / '.local' / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}", "HOME": str(self.folder), "LANG": "C.UTF-8", **self.variables}
        try:
            self.running = Run(self.command, self.folder, env)
        except (OSError, ValueError):
            raise Problem("no_program") from None

    def call(self, method, params, deadline):
        if self.running is None or self.running.ended():
            self.open = False
        return super().call(method, params, deadline)

    def _run(self):
        running = self.running
        if running is None:
            raise Problem("stopped")
        return running

    def tell(self, method, deadline):
        self._run().write({"jsonrpc": "2.0", "method": method}, deadline)

    def ask(self, method, params, deadline):
        return result_of(self._run().ask({"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params}, deadline))

    def close(self):
        super().close()
        running, self.running = self.running, None
        if running is not None:
            running.end()


class Run:
    """One start of a program, with the calls that wait for its answers."""

    def __init__(self, command, folder, env):
        self.proc = subprocess.Popen(command, cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        os.set_blocking(self.proc.stdin.fileno(), False)
        self.waiting = {}
        self.over = False
        self.heard = time.monotonic()
        self.ending, self.writing = threading.Lock(), threading.Lock()
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        try:
            while line := self.proc.stdout.readline(ANSWER_BYTES + 1):
                self.heard = time.monotonic()
                if len(line) > ANSWER_BYTES:
                    break
                try:
                    message = read(line)
                except ValueError:
                    continue
                number = message.get("id") if isinstance(message, dict) and "method" not in message else None
                waits = self.waiting.get(number) if type(number) is int else None
                if waits is not None:
                    waits.put((message, len(line)))
        finally:
            self.end()
            for each in list(self.waiting.values()):
                each.put((None, 0))

    def ended(self):
        """Whether it is over, also when something it started still holds its output open."""
        return self.over or self.proc.poll() is not None

    def write(self, message, deadline):
        """Hands it a whole message. One that stops reading halfway is ended, since no other message could follow."""
        line = memoryview(json.dumps(message).encode() + b"\n")
        if not self.writing.acquire(timeout=deadline.left()):
            raise Problem("slow")
        sent = 0
        try:
            with selectors.DefaultSelector() as ready:
                ready.register(self.proc.stdin, selectors.EVENT_WRITE)
                while sent < len(line):
                    if self.ended():
                        raise Problem("stopped")
                    if ready.select(min(deadline.left(), 0.5)):
                        with contextlib.suppress(BlockingIOError):
                            sent += os.write(self.proc.stdin.fileno(), line[sent:sent + 65536])
        except (OSError, ValueError):
            self.end()
            raise Problem("stopped") from None
        finally:
            self.writing.release()
            if 0 < sent < len(line):
                self.end()

    def ask(self, message, deadline):
        number, began = message["id"], time.monotonic()
        waits = self.waiting[number] = queue.Queue()
        try:
            self.write(message, deadline)
            answer, size = self._answer(waits, deadline)
        except Problem as problem:
            self.waiting.pop(number, None)
            if problem.code == "slow" and self.heard < began and not self.waiting:
                self.end()
            raise
        finally:
            self.waiting.pop(number, None)
        if answer is None:
            raise Problem("stopped")
        deadline.took(size)
        return answer

    def _answer(self, waits, deadline):
        while True:
            gone = self.ended()
            try:
                return waits.get(timeout=min(deadline.left(), 0.5))
            except queue.Empty:
                if gone:
                    self.end()
                    raise Problem("stopped") from None

    def end(self):
        """Ends the program and everything it started, once."""
        with self.ending:
            if self.over:
                return
            self.over = True
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except OSError:
                pass
            self.proc.wait()
