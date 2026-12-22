"""The services Diablo runs, in one table (table.py), and the system that keeps them running on this box.

deploy/*.service and deploy/*.timer are written from the table with `python3 -m deploy.services --write`, so the
install scripts need no Python to read them."""

import sys

from . import launchd, systemd, windows
from .table import SERVICES

MANAGERS = {"linux": systemd, "darwin": launchd, "win32": windows}


def manager(platform=None):
    return MANAGERS.get(platform or sys.platform, systemd)


def service(name):
    return next((one for one in SERVICES if one.name == name), None)


def installed_by(script):
    return tuple(one.name for one in SERVICES if one.by == script)


def units():
    """{file name: text} of every unit in deploy/, placeholders and all."""
    return {name: text for one in SERVICES for name, text in systemd.files(one).items()}
