"""Everything the wizard does to the machine and the network goes through here, so tests and the dry
run can swap it out: commands, HTTP, the microphone, the Hue bridge, file copies."""

import array
import getpass
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Ran:
    code: int
    out: str = ""
    err: str = ""

    @property
    def ok(self):
        return self.code == 0


@dataclass
class Reply:
    status: int | None
    data: object = None
    error: str = ""

    @property
    def ok(self):
        return self.status is not None and 200 <= self.status < 300


def level(pcm):
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return 0.0, 0.0
    peak = max(abs(value) for value in samples) / 32768
    rms = (sum(value * value for value in samples) / len(samples)) ** 0.5 / 32768
    return rms, peak


class System:
    dry = False

    def __init__(self, say=None):
        self.say = say or (lambda text: None)

    def which(self, name):
        return shutil.which(name)

    def lan_ip(self):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(("192.0.2.1", 9))
                address = probe.getsockname()[0]
        except OSError:
            return ""
        return "" if address.startswith("127.") else address

    def run(self, argv, *, input=None, timeout=900, env=None, cwd=None, interactive=False):
        argv = [str(part) for part in argv]
        environ = {**os.environ, **env} if env else None
        try:
            if interactive:
                return Ran(subprocess.call(argv, cwd=cwd, env=environ, timeout=timeout))
            done = subprocess.run(argv, input=input, capture_output=True, text=True, timeout=timeout,
                                  env=environ, cwd=cwd)
            return Ran(done.returncode, done.stdout, done.stderr)
        except FileNotFoundError:
            return Ran(127, "", f"{argv[0]} is not installed")
        except subprocess.TimeoutExpired:
            return Ran(124, "", "timed out")
        except OSError as problem:
            return Ran(126, "", str(problem))

    def http(self, method, url, *, headers=None, body=None, timeout=10):
        data = json.dumps(body).encode() if body is not None else None
        sent = {"Accept": "application/json", **(headers or {})}
        if data is not None:
            sent["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, method=method, headers=sent)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as problem:
            status, raw = problem.code, problem.read()
        except (OSError, ValueError) as problem:
            return Reply(None, None, str(getattr(problem, "reason", problem)))
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = raw.decode(errors="replace")
        return Reply(status, parsed)

    def download(self, url, target, timeout=600):
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response, open(partial, "wb") as out:
                shutil.copyfileobj(response, out)
        except (OSError, ValueError):
            partial.unlink(missing_ok=True)
            return False
        os.replace(partial, target)
        return True

    def sleep(self, seconds):
        time.sleep(seconds)

    def hostname(self):
        return socket.gethostname().split(".")[0]

    def user(self):
        return getpass.getuser()

    def timezone(self):
        if os.environ.get("TZ", "").strip(":"):
            return os.environ["TZ"].strip(":")
        try:
            target = os.readlink("/etc/localtime")
        except OSError:
            target = ""
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
        ran = self.run(["timedatectl", "show", "-p", "Timezone", "--value"], timeout=5)
        return ran.out.strip() if ran.ok else ""

    def language(self):
        raw = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
        code = raw.split(".")[0].split("@")[0]
        return "" if code in ("", "C", "POSIX") else code.replace("_", "-")

    def graphical(self):
        return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))

    def cameras(self):
        return sorted(str(path) for path in Path("/dev/v4l/by-id").glob("*-video-index0"))

    def record(self, seconds):
        tool = self.which("pw-record") or self.which("parecord")
        if not tool:
            return None
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="diablo-mic-")
        os.close(fd)
        try:
            if tool.endswith("pw-record"):
                argv = [tool, "--rate", "16000", "--channels", "1", "--format", "s16", path]
            else:
                argv = [tool, "--rate=16000", "--channels=1", "--format=s16le", "--file-format=wav", path]
            self.run(["timeout", "-s", "INT", str(seconds), *argv], timeout=seconds + 10)
            try:
                with wave.open(path, "rb") as clip:
                    return clip.readframes(clip.getnframes())
            except (wave.Error, EOFError, OSError):
                raw = Path(path).read_bytes()
                return raw[44:] if len(raw) > 44 else None
        finally:
            Path(path).unlink(missing_ok=True)

    def _room(self):
        source = str(ROOT / "room")
        if source not in sys.path:
            sys.path.insert(0, source)
        from room import hue

        return hue

    def hue_discover(self):
        try:
            return self._room().discover()
        except ModuleNotFoundError:
            return []

    def hue_pair(self, host):
        try:
            hue = self._room()
        except ModuleNotFoundError:
            return None, "the folder room/ is not in this checkout"
        try:
            return hue.pair(host, devicetype=f"diablo#{self.hostname()[:18]}"), ""
        except hue.LinkButtonNotPressed:
            return None, "button"
        except hue.BridgeError as problem:
            return None, str(problem)

    def copytree(self, source, target, delete=False):
        source, target = Path(source), Path(target)
        if delete and target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules"))

    def copy(self, source, target):
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    def link(self, source, target):
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.exists():
            if target.is_symlink() and Path(os.readlink(target)) == Path(source):
                return "same"
            if not target.is_symlink():
                return "taken"
            target.unlink()
        target.symlink_to(source)
        return "made"


class DryRun(System):
    """Says what it would do and does none of it: no command, no request, no microphone. Files
    under the dry run's own home are still written, so the walk through is complete."""

    dry = True

    def which(self, name):
        return f"/usr/bin/{name}"

    def lan_ip(self):
        return ""

    def run(self, argv, *, input=None, timeout=900, env=None, cwd=None, interactive=False):
        self.say("would run: " + " ".join(str(part) for part in argv))
        return Ran(0)

    def http(self, method, url, *, headers=None, body=None, timeout=10):
        self.say(f"would ask: {method} {re.sub(r'/bot[^/]+/', '/bot(hidden)/', url)}")
        return Reply(None, None, "dry run")

    def download(self, url, target, timeout=600):
        self.say(f"would fetch: {url}")
        return True

    def sleep(self, seconds):
        return None

    def hostname(self):
        return ""

    def timezone(self):
        return ""

    def language(self):
        return ""

    def graphical(self):
        return False

    def user(self):
        return "you"

    def cameras(self):
        return []

    def record(self, seconds):
        self.say(f"would record {seconds} seconds from the microphone")
        return None

    def hue_discover(self):
        self.say("would look for a Hue bridge")
        return []

    def hue_pair(self, host):
        return None, "dry run"
