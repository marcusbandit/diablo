"""What a part of the hub is: one folder in hub/parts that says what it needs and what it brings (docs/components.md).

A part's folder holds everything it is made of, and its __init__.py declares it as PART. Nothing
else in the hub names it: hub/parts finds the folder and the core takes what the part brings, so a
part is added by adding its folder and taken out by deleting it.

A reference such as ".routes:router" names something in the part's own files. It is read when it is
used, so a declaration imports nothing heavy.
"""

import importlib
from dataclasses import dataclass, field

from . import models


@dataclass(frozen=True)
class Need:
    kind: str
    name: str = ""
    label: str = ""
    options: tuple = ()


def env(key, label=""):
    return Need("env", key, label)


def setting(key, label=""):
    return Need("setting", key, label)


def program(name, path_env="", default="", label=""):
    return Need("program", name, label, (path_env, default))


def role(name, label=""):
    return Need("role", name, label)


def t3(label=""):
    return Need("t3", "", label)


def folder(path_env, default, label=""):
    return Need("folder", path_env, label, (default,))


def config(key, label=""):
    return Need("config", key, label)


def component(cid, label=""):
    return Need("component", cid, label)


def any_of(*needs, label=""):
    return Need("any", "", label, tuple(needs))


def check(name, fn, label):
    return Need("check", name, label, (fn,))


@dataclass(frozen=True)
class Loop:
    """Work the part does in the background: run names a coroutine function, started with the hub
    while the part is on. It takes no arguments; what it needs of the hub it imports from the core,
    such as hub.deliver to reach him. `where` is the hub it runs on: main, standby or both."""

    name: str
    run: str = ""
    where: str = "main"


@dataclass(frozen=True)
class Uses:
    """Work of the part that runs on a model he can pick on the settings page (hub/brainlist.py): the two
    settings that hold the model and the level, and what they are until he picks. `beside` is another
    part it is shown with, when the work comes from there."""

    id: str
    label: str
    key: str
    effort_key: str
    model: str = models.OPUS
    effort: str = models.EFFORT
    beside: str = ""


SWITCH, CHOICE, NUMBER, TEXT, TIMES = "switch", "choice", "number", "text", "times"


@dataclass(frozen=True)
class Row:
    """A setting he can change on the settings page (hub/settingsinfo.py), in one of its groups."""

    key: str
    group: str
    label: str
    type: str = SWITCH
    # (value, label) pairs of a choice.
    options: tuple = ()
    low: float = None
    high: float = None
    step: float = None
    unit: str = ""


@dataclass(frozen=True)
class Part:
    id: str
    title: str
    needs: tuple = ()
    modules: tuple = ()
    tools: tuple = ()
    packs: tuple = ()
    loops: tuple = ()
    doc: str = ""
    switch: str = ""
    core: bool = False
    rooms: tuple = ()
    used: object = None
    order: int = 1000
    settings: dict = field(default_factory=dict)
    tables: str = ""
    upgrade: str = ""
    routes: str = ""
    open_routes: str = ""
    uses: tuple = ()
    # Its rows on the settings page, and how the keys of its settings start.
    page: tuple = ()
    keys: tuple = ()

    @property
    def references(self):
        return tuple(ref for ref in (self.tables, self.upgrade, self.routes, self.open_routes, *(loop.run for loop in self.loops)) if ref)

    @property
    def folder(self):
        return f"hub.parts.{self.id}"

    def load(self, ref):
        """What a reference in the declaration names: ".file:name" in the part's folder."""
        module, _, name = ref.partition(":")
        return getattr(importlib.import_module(module, self.folder), name)
