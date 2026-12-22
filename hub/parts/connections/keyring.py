"""The keys of the connections, in a file of their own that only the hub reads.

They are not in the database, so no backup, no standby and no route that lists settings has them, and
none is ever answered, logged or put in front of the brain. Each is kept with the address it was typed
for and handed out for that address alone.
"""

import json
import os
import re
import shlex
import threading
from pathlib import Path

from ... import settings
from ...config import get_config

FOLDER, NAME = "diablo-keys", "connections.json"
PROGRAMS = "diablo-programs"
SHORTEST = 6
_lock = threading.Lock()


def path():
    chosen = os.environ.get("DIABLO_CONNECTION_KEYS")
    return Path(chosen).expanduser() if chosen else Path.home() / ".local" / "state" / FOLDER / NAME


def home_of(connection_id):
    """The folder a program of a connection has as its home."""
    return path().parent.parent / PROGRAMS / connection_id


def _load():
    try:
        data = json.loads(path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data):
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = target.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
        json.dump(data, handle)
    tmp.replace(target)


def put(connection_id, address, secret, about=None):
    """Keeps a key, or the tokens of a sign in with what is known about them."""
    with _lock:
        _save({**_load(), connection_id: {"address": address, "secret": secret, **({"about": about} if about else {})}})


def drop(connection_id):
    with _lock:
        data = _load()
        if data.pop(connection_id, None) is not None:
            _save(data)


def get(connection_id, address):
    """The key typed for this connection at this address, or nothing."""
    kept = _load().get(connection_id)
    return kept["secret"] if isinstance(kept, dict) and kept.get("address") == address and kept.get("secret") else ""


def note(connection_id, **facts):
    """Adds to what is known about a sign in, while there is one."""
    with _lock:
        data = _load()
        if isinstance(data.get(connection_id), dict):
            data[connection_id]["about"] = {**(data[connection_id].get("about") or {}), **facts}
            _save(data)


def renew(connection_id, address, secret, about):
    """Keeps renewed tokens, unless the connection went or moved meanwhile. Whether they were kept."""
    with _lock:
        data = _load()
        if not isinstance(data.get(connection_id), dict) or data[connection_id].get("address") != address:
            return False
        _save({**data, connection_id: {"address": address, "secret": secret, "about": about}})
        return True


def about(connection_id, address):
    """What is known about its sign in, or nothing."""
    kept = _load().get(connection_id)
    return dict(kept.get("about") or {}) if isinstance(kept, dict) and kept.get("address") == address else {}


def _texts(value):
    if isinstance(value, dict):
        return [text for each in value.values() for text in _texts(each)]
    if isinstance(value, list):
        return [text for each in value for text in _texts(each)]
    return [value] if isinstance(value, str) and len(value) >= SHORTEST else []


def own():
    """Every key of every connection."""
    return [text for kept in _load().values() if isinstance(kept, dict) for text in _texts(kept.get("secret"))]


def _strings(value):
    """Every text and name in a value, as they are and not as JSON writes them."""
    if isinstance(value, dict):
        return [text for name, each in value.items() for text in (str(name), *_strings(each))]
    if isinstance(value, list):
        return [text for each in value for text in _strings(each)]
    return [value] if isinstance(value, str) else [json.dumps(value)]


def leaks(value):
    """Whether something on its way out holds a key of the hub, in one text or cut over several."""
    held = own() + _texts(str(get_config().get("hub_token") or "")) + [
        value for key, value in settings.get_all().items() if settings.secret(key) and isinstance(value, str) and len(value) >= SHORTEST]
    parts = _strings(value)
    return any(secret in text for text in (*parts, "".join(parts)) for secret in held)


def scrub(value, also=""):
    """What a server said without the keys of the connections, should it say one back. also is one not kept yet."""
    held = sorted({*own(), *_texts(also)}, key=len, reverse=True)

    def clean(each):
        if isinstance(each, dict):
            return {clean(name): clean(held_) for name, held_ in each.items()}
        if isinstance(each, list):
            return [clean(one) for one in each]
        if isinstance(each, str):
            for secret in held:
                each = each.replace(secret, "[key]")
        return each

    return clean(value) if held else value


def hook_entry():
    """The PreToolUse entry that keeps a claude session from coming across the file with the keys: by its folder, by the
    variable that moves it, or by a pattern or a search over the folder above. It is no wall, since a session is the same user."""
    names = {FOLDER, "DIABLO_CONNECTION_KEYS", str(path().parent), str(path().resolve().parent)} - {str(Path.home()), "/"}
    known = "|".join(sorted(re.sub(r"[][.*+?^$(){}|\\]", r"\\\g<0>", name) for name in names))
    above = r"\.local/state/?([\"' ;|&)\\]|$|[^\"' /]*[*?{[])|\.local/[^\"' /]*[*?{[]"
    return {"matcher": "*", "hooks": [{"type": "command", "command":
            f"if grep -qE {shlex.quote(f'{known}|{above}')}; then echo 'refused: the keys of his connections are for the hub alone' >&2; exit 2; fi; exit 0"}]}
