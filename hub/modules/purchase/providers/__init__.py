"""The shops: every module in this package that defines a Provider subclass with a NAME is one.

Drop a new file in here and it is found; nothing else changes. docs/purchases.md shows how.
"""

import importlib
import inspect
import logging
import pkgutil

from ..base import Provider

log = logging.getLogger(__name__)

_found = {}


def discover():
    found = {}
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        try:
            module = importlib.import_module(f"{__name__}.{info.name}")
        except Exception:
            log.exception("purchase provider %s did not load", info.name)
            continue
        for _, value in inspect.getmembers(module, inspect.isclass):
            if issubclass(value, Provider) and value is not Provider and value.NAME and value.__module__ == module.__name__:
                found[value.NAME] = value()
    return found


def all():
    if not _found:
        _found.update(discover())
    return dict(_found)


def get(name):
    return all().get(str(name or "").strip().lower())


def register(provider):
    """Adds a provider by hand, for tests and for one that lives outside this package."""
    all()
    _found[provider.NAME] = provider
    return provider


def unregister(name):
    _found.pop(name, None)
