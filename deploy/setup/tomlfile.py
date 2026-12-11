"""A config.toml edited in place, one key at a time: the key's own line changes or a new line goes at
the end of its table, and everything else in the file stays. The result is parsed again before it
is written, so a change that would break the file is refused instead."""

import re
import tomllib
from pathlib import Path

from .envfile import write_private

HEADER = re.compile(r"^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(?:#.*)?$")
BARE = re.compile(r"^[A-Za-z0-9_-]+$")


class TomlError(Exception):
    pass


def dumps(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(dumps(item) for item in value) + "]"
    out = []
    for char in str(value):
        if char == "\\":
            out.append("\\\\")
        elif char == '"':
            out.append('\\"')
        elif char == "\n":
            out.append("\\n")
        elif char == "\t":
            out.append("\\t")
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def region(lines, table):
    headers = [(index, HEADER.match(line)) for index, line in enumerate(lines)]
    headers = [(index, match) for index, match in headers if match]
    if table is None:
        return 0, headers[0][0] if headers else len(lines)
    for position, (index, match) in enumerate(headers):
        if match.group(1).strip() == table and not lines[index].lstrip().startswith("[["):
            end = headers[position + 1][0] if position + 1 < len(headers) else len(lines)
            return index + 1, end
    return None, None


class TomlFile:
    def __init__(self, path):
        self.path = Path(path)
        try:
            self.text = self.path.read_text()
        except FileNotFoundError:
            self.text = ""
        try:
            self.data = tomllib.loads(self.text)
        except tomllib.TOMLDecodeError as problem:
            raise TomlError(f"{self.path} does not parse: {problem}") from problem
        self.changed = []

    def get(self, key, table=None, default=None):
        node = self.data.get(table, {}) if table else self.data
        return node.get(key, default) if isinstance(node, dict) else default

    def set(self, key, value, table=None):
        if self.get(key, table) == value:
            return False
        lines = self.text.splitlines()
        name = key if BARE.match(key) else dumps(key)
        line = f"{name} = {dumps(value)}"
        start, end = region(lines, table)
        if start is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines += [f"[{table}]", line]
        else:
            pattern = re.compile(rf"^\s*{re.escape(name)}\s*=")
            for index in range(start, end):
                if pattern.match(lines[index]):
                    try:
                        tomllib.loads(lines[index])
                    except tomllib.TOMLDecodeError as problem:
                        raise TomlError(f"{key} in {self.path} spans more than one line") from problem
                    lines[index] = line
                    break
            else:
                at = end
                while at > start and not lines[at - 1].strip():
                    at -= 1
                lines.insert(at, line)
        text = "\n".join(lines) + "\n"
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as problem:
            raise TomlError(f"setting {key} would break {self.path}: {problem}") from problem
        node = data.get(table, {}) if table else data
        if node.get(key) != value:
            raise TomlError(f"{key} in {self.path} did not take the new value")
        self.text, self.data = text, data
        self.changed.append(key)
        return True

    def save(self):
        changed, self.changed = self.changed, []
        if changed:
            write_private(self.path, self.text)
        return changed
