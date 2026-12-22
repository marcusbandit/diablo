"""The program that is a linked device in his Signal (signal-cli), and the calls to it. They go over its own input and output, so no
port is open and nothing else on this machine can write in his name through it."""

import asyncio
import contextlib
import itertools
import json
import shutil
import time
from pathlib import Path

from ... import files
from ..chats import program

ADDRESS = "https://signal.org"
PROGRAM = program.Program(id="signal", version="0.14.11", takes_mb=280, disk_mb=600, builds={
    "x86_64": program.Build("https://github.com/AsamK/signal-cli/releases/download/v0.14.11/signal-cli-0.14.11-Linux-native.tar.gz",
                            "ec27e647a24fc308fa538bdedc5e47bb3029d4736993f3a067e5ffa3b834310a", "signal-cli"),
    "aarch64": program.Build("https://packaging.gitlab.io/signal-cli/pool/main/s/signal-cli-native/signal-cli-native_0.14.11+morph027+1_arm64.deb",
                             "72c1abaccc54b490f984938c1227cd766ee14c43998f088384c07ee893361a04", "./usr/bin/signal-cli-native"),
})
WAIT_S = 60
OLD_S = 600
LOOK_IN_S = 2
GONE = {"method": "gone"}
LOOK = {"method": "look"}
HINTS = (b"DeviceDeregisteredException", b"AuthorizationFailedException", b"NotRegisteredException")


class Problem(RuntimeError):
    def __init__(self, code):
        super().__init__(str(code))
        self.code = code


class Bridge:
    """The program while it runs. `events` gets what comes in, LOOK when it complains of something that may mean the account is gone,
    and GONE once it stopped. `out` is whether it said at its start that his Signal does not know this device any more."""

    def __init__(self, process, data):
        self.process = process
        self.data = data
        self.events = asyncio.Queue()
        self.out = False
        self._ids = itertools.count(1)
        self._asked = {}

    async def call(self, method, wait_s=WAIT_S, **given):
        """The result of one call, or a Problem."""
        number, answer = str(next(self._ids)), asyncio.get_running_loop().create_future()
        self._asked[number] = answer
        try:
            async with asyncio.timeout(wait_s):
                self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": given}).encode() + b"\n")
                await self.process.stdin.drain()
                return await answer
        except (ConnectionError, TimeoutError) as error:
            raise Problem(type(error).__name__)
        finally:
            self._asked.pop(number, None)

    async def hears(self):
        """Takes each line it says, until it stops."""
        try:
            while line := await self.process.stdout.readline():
                self.takes(line)
        finally:
            for answer in self._asked.values():
                if not answer.done():
                    answer.set_exception(Problem("it stopped"))
            self.events.put_nowait(GONE)

    def takes(self, line):
        """One line: the answer to a call, or something that came in."""
        try:
            said = json.loads(line)
        except ValueError:
            return
        if not isinstance(said, dict):
            return
        answer = self._asked.get(str(said.get("id")))
        if answer is not None and not answer.done():
            if "error" in said:
                answer.set_exception(Problem((said["error"] or {}).get("code")))
            else:
                answer.set_result(said.get("result"))
        elif said.get("method"):
            self.events.put_nowait(said)

    async def complains(self):
        """Reads its errors, which are never kept: they can hold what somebody wrote. The same words stand there when all is well, so
        they only make the hub look, a moment later since the program lets go of an account after it says so."""
        while line := await self.process.stderr.readline():
            if b"Ignoring " in line and line.rstrip().endswith(b"(NotRegisteredException)"):
                self.out = True
            elif any(each in line for each in HINTS):
                asyncio.get_running_loop().call_later(LOOK_IN_S, self.events.put_nowait, LOOK)

    async def accounts(self):
        """The number of each account it has open, by the account's id. An account can be without one."""
        return {str(each["aci"]): str(each.get("number") or "") for each in await self.call("listAccounts") or [] if isinstance(each, dict) and each.get("aci")}

    async def fetch(self, attachment):
        return await asyncio.to_thread(taken, self.data, attachment)

    def drop(self, attachments):
        """Deletes what came with a message nobody reads."""
        for each in attachments:
            with contextlib.suppress(Problem):
                kept(self.data, each).unlink(missing_ok=True)
                kept(self.data, f"{each}.preview").unlink(missing_ok=True)

    def sweep(self):
        """Deletes every file that came in some minutes ago and that nobody took."""
        with contextlib.suppress(FileNotFoundError):
            for each in (self.data / "attachments").iterdir():
                if each.is_file() and time.time() - each.stat().st_mtime > OLD_S:
                    each.unlink(missing_ok=True)


def kept(data, attachment):
    """Where the program put a file that came in."""
    root = (data / "attachments").resolve()
    place = (root / str(attachment)).resolve()
    if place.parent != root:
        raise Problem("no file")
    return place


def taken(data, attachment):
    place = kept(data, attachment)
    if not place.is_file():
        raise Problem("no file")
    try:
        if place.stat().st_size > files.FILE_BYTES:
            raise files.FileProblem(413, "too big")
        return place.read_bytes()
    finally:
        place.unlink(missing_ok=True)


def clear():
    """Throws away the keys of the linked device alone."""
    shutil.rmtree(program.folder(PROGRAM) / "data", ignore_errors=True)


def forget():
    """Throws away the keys of the linked device and the program."""
    program.forget(PROGRAM)


@contextlib.asynccontextmanager
async def opened(fresh):
    """The bridge while it runs. fresh starts it with no device linked, whatever was there before."""
    program.fits(PROGRAM)
    path = await program.ready(PROGRAM)
    data = path.parent / "data"
    if fresh:
        shutil.rmtree(data, ignore_errors=True)
    data.mkdir(exist_ok=True, mode=0o700)
    shutil.rmtree(data / "attachments", ignore_errors=True)
    async with program.running(path, "--config", str(data), "jsonRpc", "--ignore-stories", "--ignore-avatars", "--ignore-stickers", cwd=data, piped=True) as process:
        bridge = Bridge(process, data)
        ears = [asyncio.create_task(bridge.hears()), asyncio.create_task(bridge.complains())]
        try:
            yield bridge
        finally:
            for each in ears:
                each.cancel()
            await asyncio.gather(*ears, return_exceptions=True)


def file_name(path):
    return Path(str(path or "file")).name
