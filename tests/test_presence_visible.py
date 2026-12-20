"""An item that shows only when a child of it shows never comes back once it was hidden: a child of a hidden item counts as
hidden too. It has to ask for what the child asks for."""

import re
import unittest
from pathlib import Path

PRESENCE = Path(__file__).resolve().parent.parent / "presence"
SHOWS = re.compile(r"^( *)visible: (.*)$")


def waits_for_its_child(text):
    """(line number, id) of each item in some QML whose visible reads the visible of something inside it."""
    lines, found = text.splitlines(), []
    for at, line in enumerate(lines):
        if not (shows := SHOWS.match(line)):
            continue
        inside = []
        for later in lines[at + 1:]:
            if later.strip() and len(later) - len(later.lstrip()) < len(shows[1]):
                break
            inside += re.findall(r"^ {%d,} *id: (\w+)" % (len(shows[1]) + 1), later)
        found += [(at + 1, name) for name in re.findall(r"(\w+)\.visible", shows[2]) if name in inside]
    return found


class VisibleCase(unittest.TestCase):
    def test_the_trap_is_seen(self):
        self.assertEqual(waits_for_its_child("Item {\n    visible: one.visible\n    Text {\n        id: one\n    }\n}"), [(2, "one")])

    def test_nothing_on_the_desktop_waits_for_its_own_child(self):
        for path in sorted(PRESENCE.glob("*.qml")):
            with self.subTest(path.name):
                self.assertEqual(waits_for_its_child(path.read_text(encoding="utf-8")), [])
