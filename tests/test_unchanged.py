"""What the hub offers, held to the files in tests/golden: the charter of both personas, the tools,
what Jev is asked, the routes and the tables (#915). Moving code between files changes none of them.

A change that is meant to change one writes the files again:

    python tests/test_unchanged.py
"""

import json
import os
import re
import socket
import sqlite3
import sys
from pathlib import Path
from unittest import mock

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import tests.conftest  # noqa: F401

from starlette.routing import Match, Route

from hub import agent, character, charter, components, db, jev, mcp_server, persona, personas, route, server

GOLDEN = Path(__file__).resolve().parent / "golden"
AGAIN = "run `python tests/test_unchanged.py` when the change is meant, and read its diff"


def charters():
    """Every persona's charter and every pack, with all components on and with the core alone."""
    found = {}
    for name, on in (("all", lambda cid: True), ("core", lambda cid: cid == "brain")):
        diablo, milim, packed = charter.build(on)
        found[f"charter-diablo-{name}.txt"] = diablo
        found[f"charter-milim-{name}.txt"] = milim
        found[f"packs-{name}.txt"] = "\n\n".join(f"@pack {pack}\n{text}" for pack, text in sorted(packed.items()))
    return found


def tools():
    """tools/list as each persona's session gets it, then what the api brain is offered."""
    listed = {}
    for who in (personas.DIABLO, personas.MILIM):
        os.environ["DIABLO_PERSONA"] = who
        try:
            listed[who] = mcp_server.handle({"method": "tools/list"})["tools"]
        finally:
            del os.environ["DIABLO_PERSONA"]
    listed["api"] = [{"name": spec["name"], "description": spec["description"], "inputSchema": spec["parameters"]}
                     for spec in (entry["function"] for entry in agent.tools())]
    loaded = [entry["name"] for entry in listed[personas.DIABLO] if entry.get("_meta")]
    specs = {}
    for who, entries in listed.items():
        for entry in entries:
            entry = {key: entry[key] for key in entry if key != "_meta"}
            specs.setdefault(json.dumps(entry, sort_keys=True), entry)
    text = json.dumps({"order": {who: [entry["name"] for entry in entries] for who, entries in listed.items()},
                       "loaded": loaded, "tools": list(specs.values())}, indent=1, ensure_ascii=False)
    return {"tools.json": text.replace(socket.gethostname(), "thisbox")}


def router():
    """What Jev is asked about every line, and how a line is routed as `route show` prints it."""
    asked = {}
    with mock.patch.object(jev, "_key", return_value="key"), \
            mock.patch.object(jev, "ask", side_effect=lambda state, questions, *a, **k: asked.update(questions)):
        jev.decide("lights off", labels=("e1", "e2"))
    return {"jev.json": json.dumps(asked, indent=1, ensure_ascii=False), "route.txt": route.describe()}


def answers(route, other, method):
    """Whether a route takes a request made to another route's path."""
    path = other.path.replace(":path", "").replace("{", "").replace("}", "")
    return route.matches({"type": "http", "path": path, "method": method, "headers": []})[0] == Match.FULL


def flat(routes, guards=()):
    """Every route in the order they are tried, the ones of included routers too, each with the
    guards its router is behind."""
    for route in routes:
        if hasattr(route, "original_router"):
            yield from flat(route.original_router.routes, (*guards, *(need.dependency for need in route.include_context.dependencies)))
        elif isinstance(route, Route):
            yield route, guards


def guard(route, guards):
    """What a request must pass before the handler: the names of the dependencies of the route and its router, but not the
    gate of the part it belongs to, which tests/test_parts_off.py holds."""
    own = [need.call for need in route.dependant.dependencies] if hasattr(route, "dependant") else []
    return " ".join(sorted({call.__name__ for call in (*guards, *own)} - {"refuse"}))


def routes():
    """Every route with its handler and its guard, then each pair where one route also answers the
    other's path: there the order decides, so it must stay."""
    listed = list(flat(server.app.routes))
    lines = sorted(f"{method} {route.path} {route.name} {guard(route, guards) or 'open'}" for route, guards in listed
                   for method in route.methods - {"HEAD"})
    found = [route for route, _ in listed]
    before = []
    for at, first in enumerate(found):
        for later in found[at + 1:]:
            for method in sorted((first.methods & later.methods) - {"HEAD"}):
                if answers(first, later, method) or answers(later, first, method):
                    before.append(f"{method} {first.path} before {later.path}")
    return {"routes.txt": "\n".join(lines + [""] + sorted(before))}


def tables(path):
    """Every table, index and trigger as SQLite keeps it. The search index's own tables, which SQLite
    makes in its own way, are only named."""
    db.init(path)
    conn = sqlite3.connect(path)
    lines = []
    for kind, name, sql in conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name"):
        own = name.startswith("sqlite_") or re.search(r"_fts_(config|content|data|docsize|idx)$", name)
        lines.append(f"{kind} {name}" if own or not sql else " ".join(sql.split()))
    conn.close()
    return {"tables.txt": "\n".join(lines)}


def snapshots(path):
    db.init(path)
    return {**charters(), **tools(), **router(), **routes(), **tables(path)}


def held(found):
    for name, text in found.items():
        assert (GOLDEN / name).read_text() == text + "\n", f"{name} changed: {AGAIN}"


def test_the_charter_of_both_personas_is_the_same(tmp_path):
    held(charters())


def test_a_session_starts_with_the_same_charter(tmp_path, monkeypatch):
    db.init(str(tmp_path / "hub.db"))
    monkeypatch.setattr(persona, "persona_text", lambda *_: "")
    monkeypatch.setattr(character, "text", lambda *_: "")
    for who in (personas.DIABLO, personas.MILIM):
        extra = charter.fleet_lines()
        assert charter.charter(who) == (GOLDEN / f"charter-{who}-all.txt").read_text()[:-1] + (f"\n{extra}" if extra else "")


def test_the_tools_are_the_same(tmp_path):
    db.init(str(tmp_path / "hub.db"))
    held(tools())


def test_jev_is_asked_the_same():
    held(router())


def test_the_routes_are_the_same():
    held(routes())


def test_the_tables_are_the_same(tmp_path):
    held(tables(str(tmp_path / "hub.db")))


if __name__ == "__main__":
    import tempfile

    components.on = lambda cid: cid in components.BY_ID
    components.active = lambda: list(components.BY_ID)
    GOLDEN.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        for name, text in snapshots(os.path.join(folder, "hub.db")).items():
            (GOLDEN / name).write_text(text + "\n")
            print(name)
