"""The services Diablo runs, and the system that keeps them running on this box.

His own are in one table (table.py); a folder that is a module of the desk brings its own in its desk.py
(voice/modules). deploy/*.service and deploy/*.timer are written from both with `python3 -m deploy.services --write`,
so the install scripts need no Python to read them."""

import functools
import sys

from . import launchd, systemd, table, windows

MANAGERS = {"linux": systemd, "darwin": launchd, "win32": windows}


def manager(platform=None):
    return MANAGERS.get(platform or sys.platform, systemd)


@functools.cache
def every():
    """The table's services, then those of the modules in this checkout."""
    try:
        from voice import modules
    except ModuleNotFoundError as error:
        if error.name != "voice":
            raise
        return table.SERVICES
    return (*table.SERVICES, *(unit for one in modules.found().values() for unit in getattr(one, "UNITS", ()) if not isinstance(unit, str)))


def __getattr__(name):
    if name == "SERVICES":
        return every()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def service(name):
    return next((one for one in every() if one.name == name), None)


def installed_by(script):
    return tuple(one.name for one in every() if one.by == script)


def units():
    """{file name: text} of every unit in deploy/, placeholders and all."""
    return {name: text for one in every() for name, text in systemd.files(one).items()}
