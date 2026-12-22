"""The hub's parts, one folder each, found by looking (hub/part.py, docs/components.md)."""

import importlib
import pkgutil

from ..part import Part


def found():
    """Every folder here as its Part, in the order they are listed: by `order`, then by id. A part
    that does not load stops the hub from starting, so a broken one never ships."""
    listed = []
    for entry in pkgutil.iter_modules(__path__):
        part = importlib.import_module(f"{__name__}.{entry.name}").PART
        if not isinstance(part, Part) or part.id != entry.name:
            raise ValueError(f"hub/parts/{entry.name} must declare PART with the id {entry.name}")
        listed.append(part)
    return tuple(sorted(listed, key=lambda part: (part.order, part.id)))


def settings():
    """The defaults of every part's settings. Two parts never share a key."""
    merged = {}
    for part in PARTS:
        twice = merged.keys() & part.settings.keys()
        if twice:
            raise ValueError(f"{part.id} declares {', '.join(sorted(twice))}, which another part already has")
        merged.update(part.settings)
    return merged


def tables():
    """The SQL of every part's tables, made on every hub: a part that is off keeps what it stored."""
    return "\n".join(part.load(part.tables) for part in PARTS if part.tables)


def routers():
    return [part.load(part.routes) for part in PARTS if part.routes]


PARTS = found()
