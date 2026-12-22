"""The monitor he looks at."""

import json

from ... import deskbox
from . import pointing


def desktop_screen(run=None):
    """The focused monitor in global logical pixels, from the hands' front on the desktop, or None."""
    try:
        done = deskbox.run([pointing.HANDS, "front"], 8, connect=5, run=run)
    except deskbox.Unreachable:
        return None
    try:
        body = json.loads(deskbox.last_json(done.stdout) or "{}")
    except ValueError:
        return None
    return body.get("screen") if isinstance(body, dict) else None
