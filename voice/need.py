"""What a desk module needs before it runs (docs/platform.md, Desk modules): the shapes of hub/part.py that make
sense on a desk, and two of its own, a capability of the platform adapter and another module."""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Need:
    kind: str
    name: str = ""
    label: str = ""
    options: tuple = ()


def program(name, label=""):
    return Need("program", name, label)


def config(key, label=""):
    return Need("config", key, label)


def env(key, label=""):
    return Need("env", key, label)


def file(path, label=""):
    """A file or folder under his home, or the one a config.toml key names when path is no path."""
    return Need("file", path, label)


def capability(seam, label=""):
    return Need("capability", seam, label)


def module(mid, label=""):
    return Need("module", mid, label)


def check(name, fn, label):
    return Need("check", name, label, (fn,))


SAYS = {
    "program": "{} on this box", "config": "{} in config.toml", "env": "{} in local.env", "file": "{}",
    "capability": "a desktop with {}", "module": "{} on",
}


def says(need):
    return need.label or SAYS.get(need.kind, "{}").format(need.name)


def met(need, cfg, module_on):
    """Whether it is there. module_on answers for another module."""
    if need.kind == "program":
        return bool(shutil.which(need.name) or shutil.which(need.name, path=str(Path.home() / ".local" / "bin")))
    if need.kind == "config":
        return bool(str(cfg.get(need.name) or "").strip())
    if need.kind == "env":
        from hub import localenv

        return bool(localenv.get(need.name).strip())
    if need.kind == "file":
        return Path(os.path.expanduser(str(cfg.get(need.name) or need.name))).exists()
    if need.kind == "capability":
        from . import platform

        return need.name in platform.standing().capabilities()
    if need.kind == "module":
        return module_on(need.name)
    if need.kind == "check":
        try:
            return bool(need.options[0]())
        except Exception:
            return False
    return False
