"""What the service is made of: its own files and the three of the browser's sandbox and its way out, which it shares
(hub/parts/browser/box). The hub packs these flat into one folder for install.sh, and both sides make the same sum of them."""

import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BROWSER = HERE.parent.parent / "browser" / "box"
SHARED = ("inside.py", "outfit.sh", "outside.py")
KINDS = (".py", ".js", ".sh", ".txt", ".socket", ".service")


def shared(name):
    """Where a file of the browser is: beside this one once installed, else with the browser."""
    beside = HERE / name
    return beside if beside.exists() else BROWSER / name


def files():
    """Every file to send, by the name it has there."""
    own = [each for each in HERE.iterdir() if each.is_file() and each.suffix in KINDS]
    return sorted({each.name: each for each in [*own, *(shared(name) for name in SHARED)]}.values(), key=lambda each: each.name)


def version():
    """What these files are, so the hub sees when it has newer ones."""
    found = hashlib.sha256()
    for path in files():
        found.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return found.hexdigest()[:16]
