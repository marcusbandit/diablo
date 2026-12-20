"""hub/ runs alone on the always-on hub: it never imports the desktop side of the repo.

The TypeScript layers are checked by scripts/check-architecture.mjs.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUB = ROOT / "hub"


def siblings(root=ROOT):
    """Every top-level directory of the repo except hub: presence, voice, pool, room and the rest."""
    return {p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "_")) and p.name != "hub"}


def crossings(hub=HUB, forbidden=None):
    forbidden = siblings(hub.parent) if forbidden is None else forbidden
    found = []
    for path in sorted(hub.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        depth = len(path.relative_to(hub).parts) - 1
        for node in ast.walk(ast.parse(path.read_text(), str(path))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    names = [node.module or ""]
                elif node.level > depth + 1:
                    found.append(f"{path.relative_to(hub.parent)}:{node.lineno} imports from above hub/")
                    continue
            elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "import_module":
                names = [arg.value for arg in node.args[:1] if isinstance(arg, ast.Constant) and isinstance(arg.value, str)]
            for name in names:
                if name.split(".")[0] in forbidden:
                    found.append(f"{path.relative_to(hub.parent)}:{node.lineno} imports {name}")
    return found


def test_hub_never_imports_the_desktop_side():
    assert "presence" in siblings() and "voice" in siblings()
    assert crossings() == []


def test_a_crossing_is_caught(tmp_path):
    hub = tmp_path / "hub"
    (hub / "modules").mkdir(parents=True)
    (tmp_path / "presence").mkdir()
    (tmp_path / "voice").mkdir()
    (hub / "a.py").write_text("import presence.preview\nfrom voice import ears\nimport json\nfrom . import b\n")
    (hub / "modules" / "c.py").write_text("from .. import a\nfrom ... import voice\nimport importlib\nimportlib.import_module('voice.mouth')\n")
    found = crossings(hub)
    assert len(found) == 4, found
    assert any("imports presence.preview" in f for f in found)
    assert any("from above hub/" in f for f in found)
