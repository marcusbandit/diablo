"""The desk's modules: what each one needs, and whether it is on (docs/platform.md, Desk modules).

Each one is a file or a folder in this folder, or the desk.py of a folder at the top of the checkout, that says ID,
TITLE and NEEDS, and start(ctx) and stop() when it has something to run; adding the file adds the module, and deleting
the folder takes it out. It is on when [modules] in config.toml does not switch it off and everything it needs is
there. The file is light: what it stands for is loaded when it starts or is first used, so a module that is off is
never imported and starts no thread. The state is read once, when a program starts.

`python3 -m voice.modules` prints the list, and `diablo setup components` shows it.
"""

import functools
import importlib
import importlib.util
import logging
import pkgutil
import threading
import types
from pathlib import Path

from .. import need as needs

log = logging.getLogger("diablo.modules")

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "desk.py"
OFF = ("0", "off", "false", "no")
_lock = threading.Lock()


class Later:
    """A file of voice/ that is read the first time something in it is used."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, name):
        return getattr(importlib.import_module(f"voice.{self._name}"), name)


def _load(path):
    """A folder's manifest, by its place: the folder itself need not be a package."""
    spec = importlib.util.spec_from_file_location(f"diablo_desk_{path.parent.name}", path)
    manifest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(manifest)
    return manifest


@functools.cache
def found():
    """Every module by its id, in the order of their titles. One that does not load, or does not say what it is, is left out."""
    from_here = [(entry.name, functools.partial(importlib.import_module, f"{__name__}.{entry.name}"))
                 for entry in pkgutil.iter_modules(__path__) if not entry.name.startswith("_")]
    from_folders = [(f"{path.parent.name}/{MANIFEST}", functools.partial(_load, path)) for path in sorted(ROOT.glob(f"*/{MANIFEST}"))]
    seen = []
    for name, load in (*from_here, *from_folders):
        try:
            manifest = load()
            title, mid, _ = str(manifest.TITLE), str(manifest.ID), tuple(manifest.NEEDS)
            seen.append((title, mid, manifest))
        except Exception:
            log.exception("the module %s does not load", name)
    return {mid: manifest for _, mid, manifest in sorted(seen, key=lambda row: row[:2])}


def _config():
    """The voice config; None when there is one that cannot be read."""
    from ..config import load_config

    try:
        return load_config()
    except (OSError, ValueError):
        return None


def enabled(mid, cfg):
    switches = cfg.get("modules")
    value = switches.get(mid, True) if isinstance(switches, dict) else True
    return str(value).strip().lower() not in OFF


def _state(mid, cfg, seen=()):
    manifest = found()[mid]
    seen = (*seen, mid)

    def module_on(other):
        return other not in seen and other in found() and _state(other, cfg, seen)["on"]

    rows = [{"needs": needs.says(one), "kind": one.kind, "met": needs.met(one, cfg, module_on)} for one in manifest.NEEDS]
    configured, switched_on = all(row["met"] for row in rows), enabled(mid, cfg)
    return {"id": mid, "title": manifest.TITLE, "enabled": switched_on, "configured": configured,
            "on": switched_on and configured, "needs": rows}


def states(cfg=None):
    """Every module's state, read now."""
    cfg = (_config() or {}) if cfg is None else cfg
    return {mid: _state(mid, cfg) for mid in found()}


@functools.cache
def standing():
    """The states this process keeps."""
    return states()


def forget():
    standing.cache_clear()


def on(mid):
    state = standing().get(mid)
    return bool(state and state["on"])


def switched_off(mid):
    """Whether he turned it off himself, whatever it needs. With a config that cannot be read nobody knows, and it is off."""
    cfg = _config()
    return cfg is None or not enabled(mid, cfg)


def units(mid):
    """The names of the services a module brings."""
    return tuple(one if isinstance(one, str) else one.name for one in getattr(found()[mid], "UNITS", ()))


def line(text):
    """What the first module that takes a spoken line for itself made of it (its LINE, "file:function" in voice/), or None."""
    for mid, manifest in found().items():
        ref = getattr(manifest, "LINE", "")
        if ref and on(mid):
            name, _, function = ref.partition(":")
            answer = getattr(Later(name), function)(text)
            if answer is not None:
                return answer
    return None


def start(cfg, settings=None):
    """Starts every module that is on, each with cfg and settings(), which is cfg with what is set at the hub by now.
    {id: what its start gave}. One that fails is logged and leaves the rest alone."""
    ctx, running = types.SimpleNamespace(cfg=cfg, settings=settings or (lambda: cfg)), {}
    with _lock:
        for mid, manifest in found().items():
            if not on(mid) or not hasattr(manifest, "start"):
                continue
            try:
                running[mid] = manifest.start(ctx)
            except Exception:
                log.exception("the module %s did not start", mid)
    off = [mid for mid in found() if not on(mid)]
    log.info("modules on: %s%s", ", ".join(mid for mid in found() if on(mid)) or "none", f"; off: {', '.join(off)}" if off else "")
    return running


def stop():
    with _lock:
        for mid, manifest in found().items():
            if hasattr(manifest, "stop"):
                try:
                    manifest.stop()
                except Exception:
                    log.exception("the module %s did not stop", mid)
