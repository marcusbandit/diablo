import json
import time
from pathlib import Path

from .envfile import write_private

DONE = "done"
SKIPPED = "skipped"
PARTIAL = "partial"
FAILED = "failed"
ELSEWHERE = "elsewhere"
OPEN = (None, SKIPPED, PARTIAL, FAILED)


class State:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        try:
            self.data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.data = {}
        if not isinstance(self.data, dict):
            self.data = {}
        self.data.setdefault("steps", {})

    @property
    def first_run(self):
        return not self.data.get("finished_at")

    def finish(self):
        self.data["finished_at"] = int(self.clock())
        self.save()

    @property
    def roles(self):
        return list(self.data.get("roles") or [])

    @roles.setter
    def roles(self, roles):
        self.data["roles"] = list(roles)
        self.save()

    @property
    def alias(self):
        return str(self.data.get("alias") or "")

    @alias.setter
    def alias(self, alias):
        self.data["alias"] = alias
        self.save()

    def status(self, step):
        return (self.data["steps"].get(step) or {}).get("status")

    def note(self, step):
        return (self.data["steps"].get(step) or {}).get("note") or ""

    def mark(self, step, status, note=""):
        self.data["steps"][step] = {"status": status, "note": note, "at": int(self.clock())}
        self.save()

    def save(self):
        write_private(self.path, json.dumps(self.data, indent=1, sort_keys=True) + "\n")
