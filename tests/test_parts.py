"""The parts of the hub (hub/part.py): each is a folder that brings its own things, and what still
ties them to the core and to each other only ever goes down (#915).

LEFT is that count. A change that brings one down lowers it here; nothing may raise it.
"""

import ast
import fnmatch
import dataclasses
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import partmap
from hub import charter, components, coretools, db, parts, settings, toolcall, tools
from hub.parts.standby import standby
from hub.part import Loop, Pack, Part, Tool

HUB = ROOT / "hub"
LEFT = {
    "core imports a part": 0,
    "a part imports one it does not need": 0,
    "modules in an import cycle": 0,
    "files outside their part": 0,
    "tool names in the core": 0,
    "setting keys in the core": 0,
    "tables in the core": 0,
    "routes in the core": 0,
    "rooms and panels in the core": 0,
}

LINE = "what a line is about, one of the marks hub/route.py reads in his words"
DEVICE = "the kind of device or the way a line came in"
SPEAKS = {
    "route": {"calendar": LINE, "mail": LINE, "purchase": LINE},
    "japanesefirst": {"mail": LINE},
    "intro": {"calendar": "what a first line may name, his Google Calendar too"},
    "upcoming": {"calendar": "which kind of source a plan came from, and the moment the parts answer with theirs", "reminders": "which kind of source could not be read"},
    "learn": {"projects": "the folder Claude Code keeps its transcripts in"},
    "transcripts": {"projects": "the folder Claude Code keeps its transcripts in"},
    "sandbox": {"projects": "the folder Claude Code keeps its transcripts in"},
    "sttbackends": {"health": "whether a speech backend is asked if it is up"},
    "athome": {"network": "the field of the phone's report that holds the connection it is on"},
    "approval": {"phone": DEVICE}, "db": {"phone": DEVICE}, "doors": {"phone": DEVICE}, "memory": {"phone": DEVICE},
    "origin": {"phone": DEVICE}, "passon": {"phone": DEVICE}, "server": {"phone": DEVICE}, "sumup": {"phone": DEVICE}, "voicetimes": {"phone": DEVICE},
}
CORE_KEPT = ("limits.claude", "route.enabled")
DUMMY = {
    "__init__.py": '''
from ...part import Loop, Module, Pack, Panel, Part, Passage, Room, Tool

TOOLS = (Tool(name="kettle_boil", run=".tool:boil", label="the kettle", private=False, locked=True, loaded=0),)
PART = Part(id="kettle", title="Kettle", tools=TOOLS, settings={"kettle.cups": lambda: "2"}, tables=".store:TABLES", upgrade=".store:upgrade", hooks={"notice": ".watch:notice"},
            charter=".words:CHARTER", packs=(Pack(name="tea", what="making tea", when="he wants tea", text=".words:TEA", tools=("kettle_*",)),),
            rooms=(Room(id="kitchen", name="Kitchen", icon="cup", accent="#112233", position=99),), panels=(Panel("home", "steam", order=99),), modules=(Module("steam", ".steam", order=99, today=99),),
            routes=".routes:router", open_routes=".routes:opened",
            loops=(Loop("kettle watch", ".watch:run"), Loop("kettle mirror", ".watch:mirror", where="standby")))
''',
    "skills/brew/SKILL.md": "---\nname: brew\ndescription: Load this when he wants tea.\n---\n\nBoil, then wait.\n",
    "store.py": '''
from ...db import add_columns

TABLES = """
CREATE TABLE IF NOT EXISTS kettle_boils (id INTEGER PRIMARY KEY, at REAL, cups INTEGER);
CREATE INDEX IF NOT EXISTS kettle_by_cups ON kettle_boils (cups);
"""


def upgrade(conn):
    add_columns(conn, "kettle_boils", {"cups": "INTEGER"})
''',
    "routes.py": '''
from fastapi import APIRouter

router = APIRouter()
opened = APIRouter()


@router.get("/v1/kettle")
def kettle():
    return {"cups": 2}


@opened.get("/v1/kettle/steam")
def steam():
    return {"steam": True}
''',
    "steam.py": '''
ID = "steam"
TITLE = "Steam"


def summary():
    return {"label": "Cups", "value": "2"}


def panel(section):
    return [{"kind": "notice", "text": "Steam."}]
''',
    "tool.py": '''
TOOLS = [{"name": "kettle_boil", "description": "Boils water.", "inputSchema": {"type": "object", "properties": {}}}]


def boil(name, ctx):
    return f"{name} for {ctx.brain}"
''',
    "words.py": '''
from ...part import Passage

CHARTER = (Passage("tools", "- The kettle is his.", order=99),)
TEA = "Water first, then the leaves."
''',
    "watch.py": '''
async def run():
    return "watching"


async def mirror():
    return "mirroring"


async def notice(told):
    return {"skipped": "the kettle is on"} if told.text == "Boil water." else None
''',
}
ASK = '''
import asyncio, json, os, sqlite3, sys
from fastapi.testclient import TestClient
from hub import agent, charter, components, db, devices, events, lockguard, mcp_server, modules, notices, packs, parts, sections, server, settings, skillbook

os.environ["DIABLO_MAIL"] = "0"
older = sqlite3.connect(sys.argv[1])
older.execute("CREATE TABLE kettle_boils (id INTEGER PRIMARY KEY, at REAL)")
older.execute("INSERT INTO kettle_boils (at) VALUES (1.0)")
older.commit()
db.init(sys.argv[1])
client = TestClient(server.app)
found = {"on": components.on("kettle"), "cups": settings.get("kettle.cups"), "table": db.has_rows("kettle_boils"),
         "closed": client.get("/v1/kettle").status_code, "open": client.get("/v1/kettle/steam").json()}
server.app.dependency_overrides[server.require_token] = lambda: {}
found["route"] = client.get("/v1/kettle").json()
for hub, standby in (("main", False), ("standby", True)):
    found[hub] = [asyncio.run(run()) for run in parts.loops(standby, components.on) if ".kettle." in run.__module__]
found["notice"] = asyncio.run(notices.send(notices.Notice("Boil water.")))["skipped"]
diablo, _, packed = charter.built()
found["charter"] = ["- The kettle is his." in diablo, "- tea: making tea" in diablo, packed["tea"], "pack_tea" in packs.questions({}),
                    "mcp__diablo__kettle_boil" in packs.render("tea")]
found["rooms"] = [sections.find("kitchen")["name"], sections.find("home")["panels"][-1]]
found["panel"] = [modules.panel("steam", "home")[0]["text"], modules.tiles()[-1].ID]
found["offered"] = ["kettle_boil" in [spec["name"] for spec in mcp_server.tools()],
                    "kettle_boil" in [entry["function"]["name"] for entry in agent.tools()]]
found["ran"] = [mcp_server.call("kettle_boil", {}), agent._call_tool("kettle_boil", {})]
found["said"] = [events.plain_step("kettle_boil"), lockguard.allowed("mcp__diablo__kettle_boil")]
found["skill"] = skillbook.shipped()["brew"][1]
print(json.dumps(found))
'''


def sources():
    """Every module of the hub by its dotted name without `hub.`, as (path, tree)."""
    found = {}
    for path in sorted(HUB.rglob("*.py")):
        rel = path.relative_to(HUB).with_suffix("")
        names = rel.parts[:-1] if rel.name == "__init__" else rel.parts
        if names and "skills" not in names:
            found[".".join(names)] = (path, ast.parse(path.read_text(), str(path)))
    return found


def desk_sources():
    """The same for the desk's modules, by their dotted name with `voice.`."""
    voice = HUB.parent / "voice"
    return {"voice." + ".".join(path.relative_to(voice).with_suffix("").parts): (path, ast.parse(path.read_text(), str(path)))
            for path in sorted(voice.rglob("*.py"))}


def edges(found):
    """Every import of one hub module by another, the ones inside functions too."""
    ties = set()
    for name, (path, tree) in found.items():
        package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Import):
                targets = [alias.name[4:] for alias in node.names if alias.name.startswith("hub.")]
            elif isinstance(node, ast.ImportFrom):
                module = (node.module or "").split(".") if node.module else []
                if node.level:
                    base = package[:len(package) - node.level + 1] + module
                elif module[:1] == ["hub"]:
                    base = module[1:]
                else:
                    continue
                targets = [".".join([*base, alias.name]) for alias in node.names]
            for target in targets:
                while target and target not in found:
                    target = target.rpartition(".")[0]
                if target and target != name:
                    ties.add((name, target))
    return ties


def knots(names, ties):
    """The modules that can reach themselves again, by the knot they are in."""
    after = {name: [] for name in names}
    for first, second in ties:
        after[first].append(second)
    index, low, stack, found = {}, {}, [], []

    def visit(name):
        index[name] = low[name] = len(index)
        stack.append(name)
        for other in after[name]:
            if other not in index:
                visit(other)
            if other in stack:
                low[name] = min(low[name], low[other])
        if low[name] == index[name]:
            knot = [stack.pop()]
            while knot[-1] != name:
                knot.append(stack.pop())
            if len(knot) > 1:
                found.append(sorted(knot))

    for name in names:
        if name not in index:
            visit(name)
    return found


def owner(module):
    """The part a module belongs to, or "" for the core."""
    names = module.split(".")
    if names[0] == "parts":
        return names[1] if len(names) > 1 else ""
    for part, listed in partmap.FILES.items():
        if any(module == name or module.startswith(name + ".") for name in listed.split()):
            return part
    return ""


def allowed(part):
    """The parts a part may import: what it needs, and what those need."""
    found, more = set(), [part]
    while more:
        for need in components.BY_ID[more.pop()].needs:
            for each in (need, *need.options):
                if getattr(each, "kind", "") == "component" and each.name not in found:
                    found.add(each.name)
                    more.append(each.name)
    return found


READS = ("get", "setting", "peek", "set_setting", "_settings_get")


def settings_read(tree):
    """The keys of settings a file reads or writes, with * for what is only known when it runs."""
    held = {target.id: node.value for node in tree.body if isinstance(node, ast.Assign) for target in node.targets
            if isinstance(target, ast.Name)}
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or not call.args:
            continue
        named, arg = call.func, call.args[0]
        if isinstance(named, ast.Attribute):
            if named.attr not in READS or getattr(named.value, "id", "") not in ("settings", "app_settings", "db", "mailbox"):
                continue
        elif getattr(named, "id", "") not in READS:
            continue
        arg = held.get(arg.id, arg) if isinstance(arg, ast.Name) else arg
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            yield arg.value
        elif isinstance(arg, ast.JoinedStr):
            yield "".join(piece.value if isinstance(piece, ast.Constant) else "*" for piece in arg.values)


def keeps(part, key):
    """Whether a part says a setting is its own: it has the default, a row for it, or names how it starts."""
    return any(fnmatch.fnmatch(own, key) for own in (*part.settings, *(row.key for row in part.page))) or any(
        key == start or key.startswith(start + ".") or fnmatch.fnmatch(key, start) for start in part.keys)


def named_tools(text):
    """The parts whose tools a text for the brain names, "" for the core: {tool: parts}."""
    owners = {tool.name: part.id for part in parts.PARTS for tool in part.tools} | {tool.name: "" for tool in coretools.TOOLS}
    words = set(re.findall(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\b", text))
    return {word: owners[word] for word in words if word in owners}


def feature_tools():
    return {tool.name for part in parts.PARTS for tool in part.tools}


def left():
    """What is still tangled, counted from the source."""
    found = sources()
    ties = edges(found)
    core = [name for name in found if not owner(name)]
    texts = {name: [node.value for node in ast.walk(found[name][1]) if isinstance(node, ast.Constant) and isinstance(node.value, str)]
             for name in core}

    def held(patterns, spoken=()):
        """How many of these the core's strings hold, one for each file that holds it. spoken are names that are
        plain words too, left out in a file that means the word (SPEAKS)."""
        wanted = [re.compile(pattern) for pattern in patterns]
        plain = {re.compile(pattern): name for name, pattern in spoken}
        return sum(any(pattern.search(text) for text in texted) for texted in texts.values() for pattern in wanted) + sum(
            any(pattern.search(text) for text in texted) for name, texted in texts.items()
            for pattern, spelled in plain.items() if spelled not in SPEAKS.get(name, ()))

    def word(text):
        """The text on its own; one that ends in . or _ starts a longer name."""
        return rf"(?<![\w./-]){re.escape(text)}" + (r"(?=[a-z])" if text[-1] in "._" else r"(?![\w-])")

    prefixes = {key for listed in partmap.SETTINGS.values() for key in listed.split()}
    prefixes |= {key for part in parts.PARTS for key in part.settings}
    tables = {table for listed in partmap.TABLES.values() for table in listed.split()}
    tables |= set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", parts.tables()))
    return {
        "core imports a part": sum(1 for first, second in ties if not owner(first) and owner(second)),
        "a part imports one it does not need": sum(
            1 for first, second in ties
            if owner(first) and owner(second) and owner(first) != owner(second) and owner(second) not in allowed(owner(first))),
        "modules in an import cycle": sum(len(knot) for knot in knots(found, ties)),
        "files outside their part": sum(1 for name in found if owner(name) and not name.startswith("parts.")),
        "tool names in the core": held((), ((tool, word(tool)) for tool in feature_tools())),
        "setting keys in the core": held(word(key) for key in prefixes),
        "tables in the core": held(rf"(?i:from|into|update|join|table|exists|on) {table}\b" for table in tables),
        "routes in the core": held(re.escape(route) + r"(?![\w-])" for listed in partmap.ROUTES.values() for route in listed.split()),
        "rooms and panels in the core": held((), ((name, rf"^{name}$") for part in parts.PARTS for name in (*part.room_ids, *part.module_ids))),
    }


WITHOUT = '''
import json, os, pkgutil, sys
import httpx, pydantic, telegram.ext, uvicorn
from fastapi.testclient import TestClient

os.environ["DIABLO_MAIL"] = "0"
folders = json.loads(sys.argv[1])
real = pkgutil.iter_modules


class Gone:
    def __init__(self, names):
        self.names = [f"hub.parts.{name}" for name in names]

    def find_spec(self, name, path=None, target=None):
        if any(name == gone or name.startswith(gone + ".") for gone in self.names):
            raise ModuleNotFoundError(f"No module named {name}", name=name)


def start(names):
    sys.meta_path.insert(0, Gone(names))
    pkgutil.iter_modules = lambda path=None, prefix="": (
        entry for entry in real(path, prefix) if not (str(list(path or [""])[0]).endswith("hub/parts") and entry.name in names))
    import hub.mcp_server
    from hub import charter, db, modules, parts, server, tools
    if set(names) & {part.id for part in parts.PARTS}:
        raise SystemExit("a part without its folder is listed")
    for tool in tools.LISTED:
        tool.handler(), tool.spec()
    if len(names) == 1:
        return
    db.init(sys.argv[2])
    server.app.dependency_overrides[server.require_token] = lambda: {}
    client = TestClient(server.app)
    for path in ("/v1/health", "/v1/components", "/v1/sections", "/v1/settings"):
        if client.get(path).status_code != 200:
            raise SystemExit(f"{path} fails on a hub with no parts")
    charter.built()
    hub.mcp_server.tools()
    if parts.PARTS or {module.ID for module in modules.listed()} != {"today", "usage"}:
        raise SystemExit("a hub with no parts still has some")


for names in [*([name] for name in folders), folders]:
    if not os.fork():
        try:
            start(names)
        except BaseException as error:
            print(names if len(names) == 1 else "no parts", type(error).__name__, error, flush=True)
            os._exit(1)
        os._exit(0)
    os.wait()
'''


class TestParts(unittest.TestCase):
    def test_every_folder_is_a_part_under_its_own_name(self):
        folders = {path.name for path in (HUB / "parts").iterdir() if (path / "__init__.py").is_file()}
        self.assertEqual({part.id for part in parts.PARTS}, folders)

    def test_every_need_names_a_part(self):
        for part in parts.PARTS:
            for name in allowed(part.id):
                self.assertIn(name, components.BY_ID, part.id)

    def test_every_reference_leads_somewhere(self):
        for part in parts.PARTS:
            for ref in part.references:
                self.assertIsNotNone(part.load(ref), f"{part.id}: {ref}")

    def test_every_moment_has_somebody_who_asks_and_a_line_in_the_docs(self):
        asked = "\n".join(path.read_text() for path in HUB.rglob("*.py"))
        written = (ROOT / "docs" / "components.md").read_text()
        for part in parts.PARTS:
            for name in part.hooks:
                word, _, rest = name.partition(" ")
                calls = [f'hooks("{name}")', f'ask("{name}"', f'ask, "{name}"', *([f'hooks(f"{word} ', f'ask(f"{word} '] if rest else [])]
                self.assertTrue(any(call in asked for call in calls), f"{part.id}: nobody asks {name}")
                self.assertTrue(f"`{name}`" in written or f"`{word} <" in written, f"{part.id}: docs/components.md does not name {name}")

    def test_a_part_asks_only_for_what_another_offers(self):
        offers = {part.id: part.offers for part in parts.PARTS}
        asked = set()
        for name, (path, tree) in {**sources(), **desk_sources()}.items():
            for call in ast.walk(tree):
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "other"
                        and isinstance(call.func.value, ast.Name) and call.func.value.id in ("parts", "hubparts")):
                    continue
                part, offered = (arg.value for arg in call.args)
                self.assertTrue(owner(name) or name.startswith("voice."), f"{name} is the core, which asks no part by name")
                self.assertNotEqual(owner(name), part, f"{name} asks its own part")
                self.assertIn(offered, offers[part], f"{name} asks {part} for {offered}")
                asked.add((part, offered))
        self.assertEqual({(part, name) for part, listed in offers.items() for name in listed}, asked)

    def test_a_setting_is_read_where_it_belongs(self):
        own = set(settings.DEFAULTS) - {key for part in parts.PARTS for key in part.settings}
        for name, (path, tree) in sources().items():
            reader = owner(name)
            for key in settings_read(tree):
                if key.startswith(("http", "/")) or any(fnmatch.fnmatch(each, key) for each in own):
                    continue
                holders = {part.id for part in parts.PARTS if keeps(part, key)}
                if not reader:
                    self.assertFalse(holders, f"{name} is the core and reads {key}")
                else:
                    self.assertTrue(holders & {reader, *allowed(reader)} or not holders and key in CORE_KEPT, f"{name} reads {key}")

    def test_what_the_brain_reads_of_a_part_names_no_tool_that_may_be_off(self):
        texts = [(part.id, passage.text) for part in parts.PARTS if part.charter for passage in part.load(part.charter)]
        for part in parts.PARTS:
            for pack in part.packs:
                if isinstance(pack, Pack) and pack.text:
                    beside = [other.id for other in parts.PARTS if pack.name in other.packs]
                    texts += [(holder, part.load(pack.text)) for holder in (part.id, *beside)]
        for holder, text in texts:
            there = {holder, *allowed(holder)}
            named = named_tools(charter.said(text, there.__contains__) or "")
            self.assertEqual({tool: whose for tool, whose in named.items() if whose and whose not in there}, {}, holder)

    def test_a_skill_of_the_core_needs_no_part(self):
        for path in (HUB / "skills").rglob("*.md"):
            self.assertEqual({tool: whose for tool, whose in named_tools(path.read_text()).items() if whose}, {}, path.parent.name)

    def test_a_part_that_is_not_there_offers_nothing(self):
        with mock.patch.object(parts, "PARTS", ()):
            self.assertIsNone(parts.other("meals", "meals"))

    def test_a_setting_has_one_owner(self):
        for core, listed in (({"kettle.cups": "1"}, ("kettle",)), ({}, ("kettle", "teapot"))):
            made = tuple(Part(name, name, settings={"kettle.cups": "2"}) for name in listed)
            with mock.patch.object(parts, "PARTS", made), self.assertRaises(ValueError):
                parts.settings(core)

    def test_a_part_that_cannot_load_never_ships(self):
        for broken in (Part("autoship", "Broken", loops=(Loop("gone", ".gone:run"),)),
                       Part("autoship", "Broken", packs=(Pack(name="gone", what="", text=".gone:TEXT"),)),
                       Part("autoship", "Broken", packs=(Pack(name="gone", what="", render=".gone:render"),))):
            with mock.patch.object(parts, "PARTS", (broken,)), self.assertRaises(ModuleNotFoundError):
                parts.check()

    def test_a_panel_of_the_core_that_cannot_load_never_ships(self):
        broken = "import sys; sys.modules['hub.modules.usage'] = None; import hub.server"
        done = subprocess.run([sys.executable, "-c", broken], capture_output=True, text=True, cwd=ROOT)
        self.assertIn("hub.modules.usage", done.stderr)

    def test_the_calendar_shows_in_a_process_that_loaded_no_panel(self):
        with tempfile.TemporaryDirectory() as tmp:
            asked = f"from hub import db; from hub.parts.desktop import screentools; db.init({str(Path(tmp) / 'diablo.db')!r}); print(screentools.calendar_show({{}}))"
            done = subprocess.run([sys.executable, "-c", asked], capture_output=True, text=True, cwd=ROOT)
        self.assertIn("calendar is empty", done.stdout, done.stderr)

    def test_every_tool_says_what_it_is_and_who_may_run_it(self):
        self.assertEqual({field.name for field in dataclasses.fields(Tool) if field.default is dataclasses.MISSING},
                         {"name", "run", "label", "private", "locked", "loaded"})
        for tool in tools.LISTED:
            self.assertTrue(tool.label, tool.name)
            self.assertTrue(callable(tool.handler()), tool.name)
            self.assertEqual(set(tool.spec()), {"name", "description", "inputSchema"}, tool.name)
            for flag in (tool.private, tool.locked):
                self.assertTrue(isinstance(flag, bool) or callable(flag), tool.name)

    def test_a_standby_mirrors_whatever_is_switched_off(self):
        self.assertEqual(parts.loops(True, lambda part: False), [standby.run])
        self.assertEqual(parts.loops(False, lambda part: False), [])

    def test_a_tool_has_one_owner(self):
        kettle = Part("kettle", "Kettle", tools=(coretools.TOOLS[0],))
        with mock.patch.object(parts, "PARTS", (kettle,)), self.assertRaises(ValueError):
            tools.found()

    def test_a_tool_nobody_declared_never_runs_on_a_locked_desk(self):
        self.assertFalse(tools.marked("locked", "kettle_boil"))
        self.assertFalse(tools.marked("locked", None))

    def test_a_tool_runs_only_by_its_own_name(self):
        said = toolcall.run("functions__emit_object", {"kind": "diff", "diff": "x"}, toolcall.Call(brain="api"))
        self.assertEqual(said, "unknown tool functions__emit_object")

    def test_the_guards_load_without_a_package_installed(self):
        done = subprocess.run([sys.executable, "-S", "-c", "import hub.lockguard, hub.streamer, hub.tools; hub.lockguard.host()"], cwd=ROOT,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])

    def test_a_table_has_one_owner(self):
        made = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", db._SCHEMA + parts.tables())
        self.assertEqual(len(made), len(set(made)))

    def test_a_new_folder_is_all_it_takes(self):
        with tempfile.TemporaryDirectory() as folder:
            shutil.copytree(HUB, Path(folder) / "hub", ignore=shutil.ignore_patterns("__pycache__"))
            made = Path(folder) / "hub" / "parts" / "kettle"
            made.mkdir()
            for name, text in DUMMY.items():
                (made / name).parent.mkdir(parents=True, exist_ok=True)
                (made / name).write_text(text)
            done = subprocess.run([sys.executable, "-c", ASK, str(Path(folder) / "hub.db")], cwd=folder,
                                  capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertEqual(json.loads(done.stdout.strip().splitlines()[-1]),
                         {"on": True, "cups": "2", "table": True, "closed": 403, "open": {"steam": True}, "route": {"cups": 2},
                          "main": ["watching"], "standby": ["mirroring"], "notice": "the kettle is on",
                          "charter": [True, True, "Water first, then the leaves.", True, True], "rooms": ["Kitchen", "steam"], "panel": ["Steam.", "steam"], "offered": [True, True],
                          "ran": ["kettle_boil for session", "kettle_boil for api"], "said": ["the kettle", True], "skill": "kettle"})


    def test_any_folder_can_go(self):
        folders = sorted(path.parent.name for path in (HUB / "parts").glob("*/__init__.py"))
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([sys.executable, "-c", WITHOUT, json.dumps(folders), str(Path(folder) / "hub.db")], cwd=ROOT,
                                  capture_output=True, text=True, timeout=300)
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr[-2000:])


class TestWhatIsLeft(unittest.TestCase):
    def test_a_word_the_core_speaks_is_still_spoken_there(self):
        names = feature_tools() | {name for part in parts.PARTS for name in (*part.room_ids, *part.module_ids)}
        for module, spoken in SPEAKS.items():
            path, tree = sources()[module]
            held = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)}
            for name in spoken:
                self.assertIn(name, held, f"{module} no longer says {name}")
                self.assertIn(name, names, f"no part has the name {name}")

    def test_it_only_goes_down(self):
        for what, count in left().items():
            self.assertLessEqual(count, LEFT[what], f"{what}: keep it in hub/parts/<id>, docs/components.md says how")


if __name__ == "__main__":
    print(json.dumps(left(), indent=4))
