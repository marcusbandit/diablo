"""Every icon the hub names has a drawing in the web app (web/src/ui/Icon.tsx), which else draws a plain square."""

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PASSED_ON = {"icon", "room.icon"}


def drawn():
    table = (ROOT / "web/src/ui/Icon.tsx").read_text().split("const PATHS", 1)[1].split("\n};", 1)[0]
    return set(re.findall(r"^  (\w+): \"M", table, re.M))


def values(tree):
    """What stands behind "icon" in a dict, icon= in a call and .get("icon", ...)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            yield from (value for key, value in zip(node.keys, node.values) if isinstance(key, ast.Constant) and key.value == "icon")
        elif isinstance(node, ast.Call):
            yield from (word.value for word in node.keywords if word.arg == "icon")
            if len(node.args) == 2 and isinstance(node.args[0], ast.Constant) and node.args[0].value == "icon":
                yield node.args[1]


def named():
    """{icon: a file that names it}, and the values that are no plain name."""
    found, unread = {}, set()
    for path in sorted((ROOT / "hub").rglob("*.py")):
        for value in values(ast.parse(path.read_text())):
            for each in (value.body, value.orelse) if isinstance(value, ast.IfExp) else (value,):
                if isinstance(each, ast.Constant):
                    found.setdefault(each.value, str(path.relative_to(ROOT)))
                else:
                    unread.add(ast.unparse(each))
    return found, unread


class TestIcons(unittest.TestCase):
    def test_every_icon_the_hub_names_is_drawn(self):
        found, unread = named()
        self.assertEqual({name: path for name, path in found.items() if name not in drawn()}, {})
        self.assertIn("cart", found)
        self.assertLessEqual(unread, PASSED_ON)


if __name__ == "__main__":
    unittest.main()
