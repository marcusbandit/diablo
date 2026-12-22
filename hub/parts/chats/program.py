"""A program an app needs beside the hub, such as the one that is a linked device in WhatsApp. It is fetched when he sets the app up,
from one address and with one checksum, runs only while the app is on, and answers on this machine alone."""

import asyncio
import contextlib
import hashlib
import io
import logging
import os
import platform
import shlex
import shutil
import socket
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

SPARE_MB = 300
DISK_MB = 1000
MOST = 200 * 1024 * 1024
LINE_MOST = 32 * 1024 * 1024
STOP_S = 8
transport = None


class Missing(RuntimeError):
    """The program could not be fetched, or there is none for this kind of machine."""


class Full(RuntimeError):
    """This machine has too little memory free for it."""


@dataclass(frozen=True)
class Build:
    """One file to fetch: a zip, a tar or a Debian package. `member` is the program inside it, or nothing for the first file there is."""

    url: str
    sha256: str
    member: str = ""


@dataclass(frozen=True)
class Program:
    """`builds` holds a Build for each kind of machine, by the name platform.machine() has for it. `takes_mb` is what it was
    measured to take while it is idle, and `disk_mb` what it needs on the disk while it is fetched."""

    id: str
    version: str
    takes_mb: int
    builds: dict
    disk_mb: int = 100


def home():
    """The folder over those of every program."""
    return Path(os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))).resolve().parent / "bridges"


def folders():
    """The folder his shell does not see at all where it is shut in (hub/sandbox.py)."""
    return [home()]


def hook_entry():
    """The PreToolUse entry that keeps a claude session from coming across the keys of a linked device, which are the whole account.
    It is no wall, since a session is the same user (hub/parts/connections/keyring.py)."""
    known = r"(^|[^A-Za-z0-9_-])bridges/|/bridges([^A-Za-z0-9_-]|$)"
    return {"matcher": "*", "hooks": [{"type": "command", "command":
            f"if grep -qE {shlex.quote(known)}; then echo 'refused: the keys of his chat apps are for the hub alone' >&2; exit 2; fi; exit 0"}]}


def folder(program):
    """Where it keeps what it knows, such as the keys of the linked device. Nobody else on this machine can read it."""
    base = home()
    place = base / program.id
    place.mkdir(parents=True, exist_ok=True)
    for each in (base, place):
        each.chmod(0o700)
    return place


def forget(program):
    """Throws away what it knows and the program itself."""
    shutil.rmtree(home() / program.id, ignore_errors=True)


def room():
    """The memory this machine has free, in MB, or None where that cannot be read."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None


def fits(program):
    free = room()
    if free is not None and free < program.takes_mb + SPARE_MB:
        raise Full(f"{free} MB free")


async def ready(program):
    """The path of the program, fetched first when it is not here yet."""
    build = program.builds.get(platform.machine())
    if build is None:
        raise Missing(f"no {program.id} for {platform.machine()}")
    place = folder(program) / f"program-{program.version}"
    if not place.exists():
        if shutil.disk_usage(place.parent).free < (program.disk_mb + DISK_MB) * 1024 * 1024:
            raise Missing("too little room on the disk")
        archive = place.with_suffix(".part")
        try:
            await fetch(build, archive)
            await asyncio.to_thread(unpack, build, archive, place)
        finally:
            archive.unlink(missing_ok=True)
        for old in place.parent.glob("program-*"):
            if old != place:
                old.unlink(missing_ok=True)
    return place


async def fetch(build, target):
    """Writes the file at the address, or raises Missing when it is not the one that was looked at when this was written."""
    known, size = hashlib.sha256(), 0
    try:
        async with httpx.AsyncClient(timeout=60, transport=transport, follow_redirects=True) as http, http.stream("GET", build.url) as response:
            if response.status_code != 200:
                raise Missing(f"http {response.status_code}")
            with target.open("wb") as out:
                async for chunk in response.aiter_bytes():
                    known.update(chunk)
                    size += len(chunk)
                    if size > MOST:
                        raise Missing("too big")
                    out.write(chunk)
    except httpx.HTTPError as error:
        raise Missing(type(error).__name__)
    if known.hexdigest() != build.sha256:
        raise Missing("another file than expected")


def unpack(build, archive, target):
    """Takes the one program out of the archive and leaves the rest."""
    made = target.with_suffix(".new")
    try:
        if zipfile.is_zipfile(archive):
            with zipfile.ZipFile(archive) as held:
                name = build.member or next(each.filename for each in held.infolist() if not each.is_dir())
                with held.open(name) as source, made.open("wb") as out:
                    shutil.copyfileobj(source, out)
        else:
            with inner(archive) as source, tarfile.open(fileobj=source) as held:
                name = build.member or next(each.name for each in held if each.isfile())
                with held.extractfile(name) as source, made.open("wb") as out:
                    shutil.copyfileobj(source, out)
        made.chmod(0o700)
        made.replace(target)
    except (KeyError, StopIteration, OSError, tarfile.TarError, zipfile.BadZipFile) as error:
        raise Missing(type(error).__name__)
    finally:
        made.unlink(missing_ok=True)


@contextlib.contextmanager
def inner(archive):
    """The file at the start of its tar, which in a Debian package (an ar archive) is one of the files in it."""
    with archive.open("rb") as source:
        if source.read(8) == b"!<arch>\n":
            while len(head := source.read(60)) == 60:
                size = int(head[48:58])
                if head[:16].strip().rstrip(b"/").startswith(b"data.tar"):
                    break
                source.seek(size + size % 2, os.SEEK_CUR)
            else:
                raise KeyError("no data in the package")
            yield Part(source, source.tell(), size)
        else:
            source.seek(0)
            yield source


class Part(io.RawIOBase):
    """A stretch of a file, as a file."""

    def __init__(self, source, start, size):
        self.source, self.start, self.size, self.at = source, start, size, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, to, whence=os.SEEK_SET):
        self.at = to + {os.SEEK_SET: 0, os.SEEK_CUR: self.at, os.SEEK_END: self.size}[whence]
        return self.at

    def readinto(self, into):
        self.source.seek(self.start + self.at)
        got = self.source.read(min(len(into), max(0, self.size - self.at)))
        into[:len(got)] = got
        self.at += len(got)
        return len(got)


def port():
    """A port of this machine nothing uses."""
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        return held.getsockname()[1]


@contextlib.asynccontextmanager
async def running(path, *args, env=None, cwd=None, piped=False):
    """The program while it runs, with its input and output to talk over when it is piped. It is the first to go when this machine runs out of memory, never the hub."""
    how = asyncio.subprocess.PIPE if piped else asyncio.subprocess.DEVNULL
    proc = await asyncio.create_subprocess_exec(
        "/bin/sh", "-c", 'echo 900 > /proc/self/oom_score_adj 2>/dev/null; exec "$@"', "sh", str(path), *map(str, args),
        cwd=cwd or path.parent, env={"HOME": str(path.parent), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", **(env or {})},
        stdin=how, stdout=how, stderr=how, start_new_session=True, limit=LINE_MOST)
    try:
        yield proc
    finally:
        await asyncio.shield(stopped(proc))


async def stopped(proc):
    if proc.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), STOP_S)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
