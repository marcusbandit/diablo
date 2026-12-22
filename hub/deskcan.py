"""What his desktop can do, as its ears last said with their report (docs/platform.md lists the capabilities).

A tool that needs something of the desktop names it (`desk` on a Tool, or desk() among a part's needs), and is
off only when the desktop itself said it has not got that. A desktop that never said, as an older one, and a
capability it did not mention both count as there. What it said last is kept, so nothing changes while it sleeps.
"""

import json

from .doors import clean_host

KEY = "desk.can"
WORDS = {
    "audio": "sound", "mixer": "volume control", "windows": "window control", "input": "mouse and keyboard input",
    "capture": "screen capture", "ocr": "reading text off the screen", "accessibility": "the accessibility tree",
    "clipboard": "a clipboard", "media": "media controls", "lock": "a screen lock", "idle": "idle time",
    "notify": "notifications", "launch": "opening apps", "ipc": "calls between programs", "overlay": "a screen overlay",
}


def hear(host, said):
    """Keeps what a box says it can do, {capability: true or false}, when that box is his desktop. Whether
    that changed anything."""
    from . import settings

    can = {name: value for name, value in said.items() if isinstance(value, bool)} if isinstance(said, dict) else {}
    if not can or not clean_host(host) or clean_host(host) != clean_host(settings.desktop_host()):
        return False
    kept = json.dumps({"host": clean_host(host), "can": can}, sort_keys=True)
    if kept == settings.peek(KEY):
        return False
    settings.set_setting(KEY, kept)
    return True


def lacks():
    """The capabilities his desktop said it has not got. Raises when the settings cannot be read."""
    from . import settings

    kept = settings.get(KEY)
    try:
        kept = json.loads(kept or "null")
        if kept["host"] != clean_host(settings.desktop_host()):
            return frozenset()
        return frozenset(name for name, value in kept["can"].items() if value is False)
    except (ValueError, TypeError, KeyError, AttributeError):
        return frozenset()


def says(capability):
    return f"{WORDS.get(capability, capability)} on the desktop"
