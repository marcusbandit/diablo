"""How the browser keeps something on its box."""

import json
import os


def write(path, held):
    """Writes a file only he can read in the place of the one that was there. A link the browser left there is not followed."""
    temp = path.with_name(f"{path.name}.new")
    temp.unlink(missing_ok=True)
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
        json.dump(held, handle)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)
