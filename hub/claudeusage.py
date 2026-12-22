"""Claude's plan windows, read from the claude CLI itself.

The CLI answers a `get_usage` control request with the subscription's windows (five hour, weekly and
the weekly ones per model) without a model turn. The hub asks it every few minutes and keeps the
answer in the `limits.claude` setting, the one the rate limit events of a running turn also write
(brains.record_limits), so usage.py and the mail handler read one place. A window the answer
reports as null is taken out of the setting: the provider has none open right now, and an old
figure must not stand in for it.
"""

import datetime
import json
import logging
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import claudeauth, settings, standby

logger = logging.getLogger(__name__)

KEY = "limits.claude"
WINDOWS = ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet", "seven_day_oauth_apps")
TTL_S = 180
TIMEOUT_S = 25
WARN_AT = 0.9
STATE = Path.home() / ".local" / "state" / "diablo"

_guard = threading.Lock()
LOCK = threading.RLock()
_running = {"thread": None, "tried": 0.0}


def enabled():
    off = str(os.environ.get("DIABLO_CLAUDE_USAGE") or "").strip().lower() in ("off", "0", "false", "no")
    return not off and not standby.is_standby() and settings.brain_backend() == "claude"


def executable():
    for candidate in (shutil.which("claude"), str(Path.home() / ".local" / "bin" / "claude"), "/usr/bin/claude"):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    return None


def stored():
    try:
        found = json.loads(settings.get(KEY) or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _epoch(text):
    """Whole seconds, cut off rather than rounded: the report's sub-second part wanders between reads, and the
    events of a running turn carry whole seconds, so the mail handler's once-per-window key stays one value."""
    try:
        return int(datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def window_of(raw):
    """One window in the shape of a rate limit event, or None when the provider has none open. `percent` is
    the provider's own whole figure, which rounds up, beside the precise `utilization`."""
    if not isinstance(raw, dict):
        return None
    figure = raw.get("utilization_precise")
    if not isinstance(figure, (int, float)) or isinstance(figure, bool):
        figure = raw.get("utilization")
    if not isinstance(figure, (int, float)) or isinstance(figure, bool):
        return None
    share = max(0.0, float(figure)) / 100
    status = "rejected" if share >= 1 else "allowed_warning" if share >= WARN_AT else "allowed"
    found = {"status": status, "utilization": round(share, 4)}
    whole = raw.get("utilization")
    if isinstance(whole, (int, float)) and not isinstance(whole, bool):
        found["percent"] = whole
    resets = _epoch(raw.get("resets_at")) if raw.get("resets_at") else None
    if resets:
        found["resetsAt"] = resets
    return found


def with_percent(window, before):
    """A window from a turn's event with the whole percent of the last read kept on it. An event rounds its
    share down where the report rounds up, so the percent stands while both are of one period and at most
    that rounding apart; past that the event knows better."""
    percent = (before or {}).get("percent")
    share, resets = window.get("utilization"), window.get("resetsAt")
    if percent is None or share is None or not resets or resets != before.get("resetsAt"):
        return window
    if not 0 <= round(float(percent) - float(share) * 100, 1) <= 1:
        return window
    return {**window, "percent": percent}


def windows_of(limits):
    """{name: window} for every plan window the answer carries a figure for."""
    out = {}
    for name in WINDOWS:
        found = window_of((limits or {}).get(name))
        if found:
            out[name] = found
    return out


def keep(limits, now=None):
    """Writes what the CLI reported. Its windows replace what was stored, the ones it left null go."""
    now = time.time() if now is None else now
    with LOCK:
        previous = stored()
        windows = {name: found for name, found in (previous.get("windows") or {}).items() if name not in WINDOWS}
        windows.update(windows_of(limits))
        settings.set_setting(KEY, json.dumps({**previous, "windows": windows, "at": now, "read": now}))
    return windows


def _kill(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def ask():
    """The `rate_limits` of the CLI's usage report, or raises. No model turn is spent."""
    binary = executable()
    if not binary:
        raise RuntimeError("claude is not installed")
    where = STATE / "quick"
    where.mkdir(parents=True, exist_ok=True)
    env = claudeauth.env()
    env.pop("CLAUDECODE", None)
    env["PATH"] = f"{Path.home() / '.local' / 'bin'}:{env.get('PATH', '/usr/bin:/bin')}"
    proc = subprocess.Popen(
        [binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
         "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config", "--tools", ""],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(where), env=env,
        text=True, start_new_session=True)
    timer = threading.Timer(TIMEOUT_S, lambda: _kill(proc))
    timer.start()
    try:
        proc.stdin.write(json.dumps({"type": "control_request", "request_id": "usage",
                                     "request": {"subtype": "get_usage", "skip_behaviors": True}}) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") != "control_response":
                continue
            answer = event.get("response") or {}
            if answer.get("subtype") != "success":
                raise RuntimeError(str(answer.get("error") or "the usage report was refused")[:200])
            report = answer.get("response") or {}
            if report.get("rate_limits_available") is False:
                raise RuntimeError("the plan reports no limits")
            limits = report.get("rate_limits")
            if not isinstance(limits, dict):
                raise RuntimeError("the usage report has no rate limits")
            return limits
        raise RuntimeError("claude exited before it answered")
    finally:
        timer.cancel()
        _kill(proc)
        proc.wait()


def read():
    """Asks the CLI now and keeps the answer. True when it answered."""
    if not executable():
        return False
    try:
        keep(ask())
    except Exception as error:
        logger.warning("could not read the claude usage report: %s", str(error)[:200])
        return False
    return True


def _work():
    try:
        read()
    finally:
        with _guard:
            _running["thread"] = None


def refresh(now=None):
    """Reads again on a thread when the last read is TTL_S old. Never waits, never raises."""
    if not enabled():
        return
    now = time.time() if now is None else now
    try:
        last = float(stored().get("read") or 0)
    except (TypeError, ValueError):
        last = 0.0
    with _guard:
        if _running["thread"] is not None or now - max(last, _running["tried"]) < TTL_S:
            return
        _running["tried"] = now
        worker = _running["thread"] = threading.Thread(target=_work, name="claude-usage", daemon=True)
        worker.start()
