"""Claude's sign-in on the hub.

Every claude process the hub starts reads its login from here: a one-year token from `claude setup-token`
kept in a private file, or, without one, whatever `claude auth login` left in ~/.claude. When a run fails
because that login ran out, the hub marks Claude as needing a sign-in, answers on Gemini meanwhile, and the
app offers a sign-in button that drives `claude setup-token` through the endpoints in server.py.
"""

import logging
import os
import re
import select
import subprocess
import threading
import time
from pathlib import Path

from . import events, models, settings

logger = logging.getLogger(__name__)

AUTH_FAILURE = re.compile(
    r"failed to authenticate|login reached its time limit|oauth token (?:has )?expired"
    r"|invalid bearer token|please run /login|authentication_error",
    re.I,
)
# The line the CLI itself writes when its login is spent; a reply that merely talks about logins never starts so.
CLI_LOGIN_ERROR = re.compile(r"\s*(?:failed to authenticate|oauth token (?:has )?expired|invalid bearer token)", re.I)
TOKEN_START = re.compile(r"sk-ant-oat\d+-[A-Za-z0-9_\-]+")
TOKEN_PIECE = re.compile(r"[A-Za-z0-9_\-]+")
TOKEN_MIN = 40
LINK = re.compile(rb"\x1b\]8;[^;]*;(https://[^\x1b\x07]+)")
BARE_LINK = re.compile(r"https://claude\.ai/oauth/authorize\?\S+?(?=https://|\s|$)")
ESCAPE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[A-Za-z]|\x1b[>=<()][0-9A-Za-z]?")
BROKEN_KEY = "claude.auth.broken_since"
TOLD_KEY = "claude.auth.told_at"
TELL_EVERY_S = 30 * 60
URL_WAIT_S = 25
TOKEN_WAIT_S = 60
LOGIN_TTL_S = 15 * 60


def token_path():
    return Path(os.environ.get("DIABLO_CLAUDE_TOKEN_FILE") or Path.home() / ".config" / "diablo" / "claude-token")


def token():
    try:
        return token_path().read_text().strip()
    except OSError:
        return ""


def save_token(value):
    path = token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(value.strip() + "\n")
    tmp.replace(path)


def env(base=None):
    """The environment a claude process starts with: the saved token, when there is one, wins over ~/.claude,
    and Opus where Claude Code would pick a smaller model by itself (hub/models.py)."""
    out = {**(os.environ if base is None else base), **models.ENV}
    saved = token()
    if saved:
        out["CLAUDE_CODE_OAUTH_TOKEN"] = saved
    return out


def is_auth_error(text):
    return bool(text) and bool(AUTH_FAILURE.search(str(text)))


def needed():
    return bool(settings.get(BROKEN_KEY))


def broken(reason=""):
    """A claude run failed on its login. The first one of an outage tells every client."""
    if needed():
        return
    settings.set_setting(BROKEN_KEY, str(time.time()))
    logger.warning("claude needs a new sign-in: %s", str(reason)[:200])
    events.publish({"kind": "claude_auth", "needed": True})


def fixed():
    if not needed():
        return
    settings.set_setting(BROKEN_KEY, "")
    settings.set_setting(TOLD_KEY, "")
    logger.info("claude is signed in again")
    events.publish({"kind": "claude_auth", "needed": False})


def should_tell(now=None):
    """True at most once every half hour of an outage: the answer then says Claude needs a sign-in."""
    now = time.time() if now is None else now
    try:
        told = float(settings.get(TOLD_KEY) or 0)
    except ValueError:
        told = 0.0
    if now - told < TELL_EVERY_S:
        return False
    settings.set_setting(TOLD_KEY, str(now))
    return True


def plain(raw):
    return ESCAPE.sub("", raw.decode(errors="replace"))


def find_token(text):
    """The token setup-token printed. A narrow terminal may wrap it, so lines made only of token characters
    right after it are joined on; the line of prose after it never is."""
    lines = [line.strip() for line in re.split(r"\r*\n", text)]
    for at, line in enumerate(lines):
        found = TOKEN_START.search(line)
        if not found:
            continue
        value = found.group(0)
        if found.end() == len(line):
            for more in lines[at + 1:]:
                if not more or not TOKEN_PIECE.fullmatch(more):
                    break
                value += more
        if len(value) >= TOKEN_MIN:
            return value
    return ""


class Busy(RuntimeError):
    """Another sign-in step is running on the hub."""


class Login:
    """One `claude setup-token` held in a pty: start() hands out the sign-in link, finish() types the code back."""

    def __init__(self):
        self.proc = None
        self.master = None
        self.buf = b""
        self.url = ""
        self.started = 0.0
        self.lock = threading.Lock()
        self.step = threading.Lock()
        self.reader = None

    def active(self):
        return (self.proc is not None and self.proc.poll() is None
                and time.time() - self.started < LOGIN_TTL_S)

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        if self.master is not None:
            try:
                os.close(self.master)
            except OSError:
                pass
            self.master = None
        self.url = ""
        self.buf = b""

    def _read(self, proc, master):
        while proc.poll() is None:
            try:
                ready, _, _ = select.select([master], [], [], 0.5)
            except (OSError, ValueError):
                return
            if not ready:
                continue
            try:
                chunk = os.read(master, 65536)
            except OSError:
                return
            if not chunk:
                return
            with self.lock:
                self.buf += chunk
                if not self.url:
                    found = LINK.search(self.buf)
                    if found:
                        self.url = found.group(1).decode()
                    else:
                        bare = BARE_LINK.search(plain(self.buf))
                        if bare:
                            self.url = bare.group(0)

    def start(self, binary):
        """The sign-in link, from a running setup-token or a fresh one."""
        if not self.step.acquire(blocking=False):
            raise Busy("a sign-in step is already running")
        try:
            return self._start(binary)
        finally:
            self.step.release()

    def finish(self, code):
        """Types the code from the sign-in page and gives back the token claude prints."""
        if not self.step.acquire(blocking=False):
            raise Busy("a sign-in step is already running")
        try:
            return self._finish(code)
        finally:
            self.step.release()

    def _start(self, binary):
        if self.active() and self.url:
            return self.url
        self.stop()
        import fcntl
        import pty
        import struct
        import termios

        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 500, 0, 0))
        run_env = dict(os.environ)
        run_env.pop("CLAUDECODE", None)
        run_env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
        run_env["TERM"] = "xterm-256color"
        run_env["BROWSER"] = "true"
        run_env["FORCE_HYPERLINK"] = "1"
        self.proc = subprocess.Popen([binary, "setup-token"], stdin=slave, stdout=slave, stderr=slave,
                                     env=run_env, cwd=str(Path.home()), start_new_session=True, close_fds=True)
        os.close(slave)
        self.master = master
        self.started = time.time()
        self.reader = threading.Thread(target=self._read, args=(self.proc, master), daemon=True)
        self.reader.start()
        deadline = time.time() + URL_WAIT_S
        while time.time() < deadline and not self.url and self.proc.poll() is None:
            time.sleep(0.2)
        if not self.url:
            tail = plain(self.buf)[-300:].strip()
            self.stop()
            raise RuntimeError(f"claude setup-token gave no sign-in link: {tail}")
        return self.url

    def _finish(self, code):
        if not self.active():
            raise LookupError("no sign-in is running; start one first")
        code = code.strip()
        if not code:
            raise ValueError("empty code")
        with self.lock:
            seen = len(self.buf)
        os.write(self.master, code.encode())
        time.sleep(0.3)
        os.write(self.master, b"\r")
        deadline = time.time() + TOKEN_WAIT_S
        while time.time() < deadline:
            with self.lock:
                after = plain(self.buf[seen:])
            if find_token(after):
                # The rest of a wrapped token may still be on its way.
                time.sleep(0.5)
                with self.lock:
                    found = find_token(plain(self.buf[seen:]))
                self.stop()
                return found
            if self.proc.poll() is not None:
                time.sleep(0.5)
                with self.lock:
                    after = plain(self.buf[seen:])
                found = find_token(after)
                self.stop()
                if found:
                    return found
                raise RuntimeError(f"claude did not accept the code: {after.strip()[-200:]}")
            time.sleep(0.3)
        with self.lock:
            after = plain(self.buf[seen:]).strip()
        self.stop()
        raise RuntimeError(f"claude did not accept the code: {after[-200:] or 'no answer'}")


login = Login()


def check(binary, value, timeout=90):
    """True when claude answers with this token."""
    run_env = env()
    run_env.pop("CLAUDECODE", None)
    run_env["CLAUDE_CODE_OAUTH_TOKEN"] = value
    try:
        done = subprocess.run(
            [binary, "-p", "--model", models.OPUS, "--effort", models.EFFORT, "--tools", "", "--strict-mcp-config",
             "--no-session-persistence", "--setting-sources", "", "--output-format", "json"],
            input="Reply with the single word ok.", capture_output=True, text=True, timeout=timeout,
            cwd=str(Path.home()), env=run_env,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.warning("could not check the new claude token: %s", error)
        return False
    out = done.stdout + done.stderr
    return done.returncode == 0 and not is_auth_error(out) and '"is_error":true' not in out.replace(" ", "")


def status():
    since = settings.get(BROKEN_KEY)
    return {
        "needed": bool(since),
        "since": float(since) if since else None,
        "token": bool(token()),
        "signing_in": login.active(),
        "url": login.url if login.active() else "",
    }
