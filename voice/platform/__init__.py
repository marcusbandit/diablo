"""The desk's platform adapters (docs/platform.md).

current() picks one from the voice config key `platform`: "auto" (the default), "linux_hyprland",
"null", "macos" or "windows". Auto takes linux_hyprland on Linux under Hyprland and null anywhere
else. voice/snapshot.py reads the desk through standing().
"""

import functools
import logging
import os
import socket
import sys

from .base import SEAMS, Platform, Unsupported

log = logging.getLogger("diablo.platform")

AUTO = "auto"
NAMES = ("linux_hyprland", "null", "macos", "windows")

__all__ = ["AUTO", "NAMES", "SEAMS", "Platform", "Unsupported", "act", "build", "current", "ipc", "pick", "standing"]


def pick(wanted=AUTO, environ=None, system=None):
    """The adapter name for a config value, on this system with this environment."""
    system = sys.platform if system is None else system
    name = str(wanted or AUTO).strip().lower().replace("-", "_")
    if name == AUTO:
        if not system.startswith("linux"):
            return "null"
        if environ is None:
            # Over ssh, or in a unit started before the compositor, only the session has the signature.
            from ..window import session_env

            environ = session_env()
        return "linux_hyprland" if environ.get("HYPRLAND_INSTANCE_SIGNATURE") else "null"
    if name not in NAMES:
        log.warning("unknown platform %r in the config, running without one", wanted)
        return "null"
    return name


def build(name):
    if name == "linux_hyprland":
        from .linux_hyprland import LinuxHyprland

        return LinuxHyprland()
    if name == "macos":
        from .macos import MacOS

        return MacOS()
    if name == "windows":
        from .windows import Windows

        return Windows()
    from .null import NullPlatform

    return NullPlatform()


def current(cfg=None, environ=None, system=None):
    """The adapter the voice config asks for."""
    if cfg is None:
        from ..config import load_config

        cfg = load_config()
    return build(pick(cfg.get("platform", AUTO), environ, system))


@functools.cache
def standing():
    """The adapter for a process that keeps reading the desk, picked once. Auto on Linux is
    linux_hyprland even with no compositor up: the players still answer, and a compositor that
    comes up later is found on the next read. A config nobody can read counts as auto."""
    from ..config import load_config

    try:
        cfg = load_config()
    except (OSError, ValueError):
        cfg = {}
    return current(cfg, {"HYPRLAND_INSTANCE_SIGNATURE": "any"})


def ipc():
    """The way to other processes on this box. It needs sockets and named pipes and no compositor, so the worker
    pool and the command line have it whatever the `platform` key says."""
    return build("linux_hyprland" if hasattr(socket, "AF_UNIX") and hasattr(os, "mkfifo") else "null").ipc


def act(seam, action, *args, **kwargs):
    """(ok, why) of one action through the standing adapter. A platform without that seam says so instead of raising."""
    try:
        return getattr(getattr(standing(), seam), action)(*args, **kwargs)
    except Unsupported as error:
        return False, str(error)
