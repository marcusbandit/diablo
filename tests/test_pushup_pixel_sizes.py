"""Every PixelText on the desktop card asks for a size Monocraft can draw. A size off the 9px grid trips an
assert inside GTK's activate handler, and the card never shows (#184)."""

import ast
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "pushup" / "pushup_ui.py"


def test_pixel_text_sizes_are_multiples_of_nine():
    bad = []
    for node in ast.walk(ast.parse(UI.read_text())):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        if name not in ("PixelText", "set_text"):
            continue
        sizes = [k.value for k in node.keywords if k.arg == "size"]
        if len(node.args) > 1:
            sizes.append(node.args[1])
        for size in sizes:
            if isinstance(size, ast.Constant) and isinstance(size.value, int) and size.value % 9:
                bad.append(f"line {node.lineno}: {size.value}px")
    assert not bad, bad


def test_launcher_plugin_answers_to_workout():
    import json
    plugin = json.loads((UI.parent / "banditshell-plugin" / "plugin.json").read_text())
    assert "workout" in plugin["prefix"] and "pushup" in plugin["prefix"]
