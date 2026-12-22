"""~/.config/diablo/local.env, edited in place: values change on their own line, new keys go at the
end, and every other line, unknown keys and comments included, stays as it was. Mode 600."""

import os
import re
import tempfile
from pathlib import Path

LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
SAFE = re.compile(r"^[A-Za-z0-9_@%+=:,./~^-]*$")


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return re.sub(r'\\([\\"$`])', r"\1", value[1:-1])
    return value


def quote(value):
    if SAFE.match(value):
        return value
    if "'" not in value:
        return f"'{value}'"
    return '"' + re.sub(r'([\\"$`])', r"\\\1", value) + '"'


def write_private(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    os.chmod(path, 0o600)


class EnvFile:
    def __init__(self, path):
        self.path = Path(path)
        try:
            self.lines = self.path.read_text().splitlines()
        except FileNotFoundError:
            self.lines = []
        self.changed = []

    def _match(self, line):
        if line.lstrip().startswith("#"):
            return None
        return LINE.match(line)

    def values(self):
        found = {}
        for line in self.lines:
            match = self._match(line)
            if match:
                found[match.group(1)] = unquote(match.group(2))
        return found

    def get(self, key, default=""):
        return self.values().get(key, default)

    def has(self, key):
        return key in self.values()

    def set(self, key, value):
        value = str(value)
        if "\n" in value or "\r" in value or "\0" in value:
            raise ValueError(f"{key} must be one line")
        line = f"{key}={quote(value)}"
        for index in range(len(self.lines) - 1, -1, -1):
            match = self._match(self.lines[index])
            if match and match.group(1) == key:
                if unquote(match.group(2)) == value:
                    return False
                self.lines[index] = line
                break
        else:
            self.lines.append(line)
        if key not in self.changed:
            self.changed.append(key)
        return True

    def unset(self, key):
        kept = [line for line in self.lines if not ((match := self._match(line)) and match.group(1) == key)]
        if len(kept) == len(self.lines):
            return False
        self.lines = kept
        if key not in self.changed:
            self.changed.append(key)
        return True

    def save(self):
        changed, self.changed = self.changed, []
        if changed or not self.path.exists():
            write_private(self.path, "\n".join(self.lines) + "\n" if self.lines else "")
        else:
            os.chmod(self.path, 0o600)
        return changed
