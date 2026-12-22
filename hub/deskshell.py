"""The one way from the hub to his desktop box: a shell line run there, or a file copied there.

hub/deskbox.py builds the commands in Diablo's checkout on it, and hub/lockguard.py its probe. Standard
library only, and nothing of the hub, so a bare Python on the desktop can load it too.
"""

import socket
import subprocess


class Unreachable(Exception):
    """The box took no command. The OSError or the TimeoutExpired behind it is its __cause__."""


def _options(connect):
    return ["-o", f"ConnectTimeout={connect}", "-o", "BatchMode=yes"]


def _ran(full, host, timeout, run, **given):
    try:
        return (run or subprocess.run)(full, capture_output=True, text=True, timeout=timeout, **given)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unreachable(f"could not reach {host}: {error}") from error


def shell(line, timeout, host, connect=8, run=None, **given):
    """A shell line run on host, as a CompletedProcess with text output; `input` is what it reads. It
    goes through bash when this machine is that box and over ssh otherwise. Raises Unreachable, naming
    the box, when it cannot start or runs past timeout seconds."""
    here = socket.gethostname() == host
    return _ran(["bash", "-c", line] if here else ["ssh", *_options(connect), host, line], host, timeout, run, **given)


def copy(path, target, timeout, host, connect=8, run=None):
    """A file of this machine copied to target on host, relative to its home there, as a CompletedProcess.
    Raises Unreachable as shell() does."""
    return _ran(["scp", "-q", *_options(connect), path, f"{host}:{target}"], host, timeout, run)
