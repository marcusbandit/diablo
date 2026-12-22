"""The hub's parts, one folder each, found by looking (hub/part.py, docs/components.md)."""

import fnmatch
import importlib
import pkgutil
from dataclasses import replace

from ..part import OFF, Pack, Part


def found():
    """Every folder here as its Part, in the order they are listed: by `order`, then by id. A part that needs one
    whose folder is gone is left out with it. One that does not load stops the hub from starting, so a broken one never ships."""
    listed = []
    for entry in pkgutil.iter_modules(__path__):
        part = importlib.import_module(f"{__name__}.{entry.name}").PART
        if not isinstance(part, Part) or part.id != entry.name:
            raise ValueError(f"hub/parts/{entry.name} must declare PART with the id {entry.name}")
        listed.append(part)
    while gone := [part for part in listed if not {need.name for need in part.needs if need.kind == "component"} <= {each.id for each in listed}]:
        listed = [part for part in listed if part not in gone]
    return tuple(sorted(listed, key=lambda part: (part.order, part.id)))


def settings(core):
    """The defaults of every part's settings. A key has one owner: no part takes another's, nor one of the core's."""
    merged = {}
    for part in PARTS:
        twice = (core.keys() | merged.keys()) & part.settings.keys()
        if twice:
            raise ValueError(f"{part.id} declares {', '.join(sorted(twice))}, which the core or another part already has")
        merged.update({key: value() if callable(value) else value for key, value in part.settings.items()})
    return merged


def packs():
    """Every part's packs, in the order of the index. A pack has one owner."""
    listed = [replace(pack, package=part.folder) for part in PARTS for pack in part.packs if isinstance(pack, Pack)]
    names = [pack.name for pack in listed]
    if len(names) != len(set(names)):
        raise ValueError(f"two parts declare the same pack: {', '.join(sorted(names))}")
    return sorted(listed, key=lambda pack: pack.order)


def upgrade(conn):
    """Lets each part bring the tables of an older hub up to date, before its SQL runs over them."""
    for part in PARTS:
        if part.upgrade:
            part.load(part.upgrade)(conn)


def tables():
    """The SQL of every part's tables, made on every hub: a part that is off keeps what it stored."""
    return "\n".join(part.load(part.tables) for part in PARTS if part.tables)


def mount(app, guards, gate):
    """Adds every part's routes to the hub: `routes` behind the guards, `open_routes` as they are. gate(part) gives what
    refuses them all while the part is off."""
    for part in PARTS:
        shut = gate(part)
        if part.routes:
            app.include_router(part.load(part.routes), dependencies=[*guards, shut])
        if part.open_routes:
            app.include_router(part.load(part.open_routes), dependencies=[shut])


def writable():
    """The writes a standby takes over for the main hub while that is down, as (method, path), with * for any
    method on everything below the path."""
    return {route for part in PARTS for route in part.writable}


def guarded(on_only=False):
    """The settings that say who he is, which only he changes. With on_only, those of the parts that are on."""
    return {key for part in PARTS if not on_only or running(part.id) for key in part.guarded}


def replies():
    """The functions that may answer a line of his at once (hub/hisline.py), in the order they try."""
    listed = [(reply.order, part.load(reply.run)) for part in PARTS if part.replies and running(part.id) for reply in part.replies]
    return [run for _, run in sorted(listed, key=lambda one: one[0])]


def always_open():
    """The paths a standby answers itself, also while the main hub is up."""
    return {path for part in PARTS for path in part.always_open}


def loops_of(standby):
    """The background work there may be on this hub, as (part, loop)."""
    here = "standby" if standby else "main"
    return [(part, loop) for part in PARTS for loop in part.loops if loop.where in (here, "both")]


def kept_up(part, loop):
    """Whether a loop runs with its part off: always, or while something of it is not finished (Loop.unfinished)."""
    return loop.always or bool(loop.unfinished and part.load(loop.unfinished)())


def loops(standby, on):
    """The coroutine functions that run on this hub, of the parts that are on (components.on)."""
    return [part.load(loop.run) for part, loop in loops_of(standby) if on(part.id) or kept_up(part, loop)]


def hooks(name):
    """What the parts that are on do at a named moment, in the order they are listed: a part's `hooks` says which function
    answers which moment, and the code that has the moment calls them. One of KEPT is answered by a part that is off too."""
    return [part.load(ref) for part in PARTS if part.hooks.get(name) and (name in KEPT or running(part.id)) for ref in part.answers(name)]


def his_only(key, value):
    """Whether only a device that counts as his (devices.his) may write this setting: one that a part lists under `his`, and the switch of such a part.
    Switching off is always allowed."""
    for part in PARTS:
        switch = key == f"components.{part.id}"
        if part.his and (switch or any(fnmatch.fnmatchcase(key, each) for each in part.his)):
            return not ((switch or key.endswith(".use")) and str(value or "").strip().lower() in OFF)
    return False


def ask(name, *args):
    """The first answer the parts have at a named moment, or None."""
    return next((said for said in (hook(*args) for hook in hooks(name)) if said), None)


def other(part_id, name):
    """What another part offers the parts beside it under that name (Part.offers), or None on a hub without that part.
    It is for a part that says or does more with the other one there. One that cannot do without it names it in `needs`."""
    part = next((part for part in PARTS if part.id == part_id), None)
    return part and part.load(part.offers[name])


def check():
    """Follows every reference, so a part that cannot load stops hub.server from importing, which is
    what autoship tries before it ships."""
    for part in PARTS:
        for ref in part.references:
            part.load(ref)


def running(part_id):
    """Whether a part is on. hub/components.py knows and puts its own answer here; where it is not loaded, all are."""
    return True


KEPT = frozenset({"rows replaced", "setting changed", "tool guards", "watch", "watches", "card held", "card goes", "restart reasons",
                  "let go", "thread let go", "calendars read", "stored file"})
PARTS = found()
