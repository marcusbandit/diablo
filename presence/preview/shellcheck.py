#!/usr/bin/env python3
"""Runs the real shell.qml offscreen on stand-in Quickshell modules and checks the conversation
beside the orb: `python3 presence/preview/shellcheck.py [OUT_DIR] [SECTION...]`. OUT_DIR saves pictures;
sections (SECTIONS below) run only those parts, so they can run side by side."""

import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_BACKEND", "software" if os.environ.get("PRESENCE_SOFTWARE") else "rhi")

from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow

ROOT = Path(__file__).resolve().parents[2]
WIDTH, HEIGHT = 1700, 960
BACK = "#2a2f36"

ROUNDS = [
    ("milim", "Milim, what is on for tomorrow?", "Just the dentist at nine, then you are free all day!"),
    ("diablo", "Diablo, turn the desk lamp down a little.", "Done, sir. The lamp is at thirty percent."),
    ("milim", "Remind me to water the basil tonight.", "Okay! Basil at eight tonight. I will nag you."),
    ("diablo", "And how long until the next train to Example Street?", "Seven minutes, sir. The one after leaves in twenty two."),
]

QUICKSHELL = {
    "Quickshell": {
        "Quickshell": """QtObject {
    property var screens: [{ name: "A", x: 0, y: 0, width: %d, height: %d }]
    function env(name) { return rigEnv[name]; }
    function shellPath(p) { return Qt.resolvedUrl(rigShell + "/" + p).toString(); }
    readonly property string shellDir: rigShell
    function execDetached(a) {}
}""" % (WIDTH, HEIGHT),
        "ShellRoot": "Item { anchors.fill: parent }",
        "PanelWindow": """Item {
    property var screen: null
    property var mask: null
    property color color: "transparent"
    property int exclusionMode: 0
    width: screen ? screen.width : 0
    height: screen ? screen.height : 0
}""",
        "FloatingWindow": """Item {
    property string title: ""
    property color color: "transparent"
    property size minimumSize
    signal closed()
    visible: false
}""",
        "Variants": "QtObject { property var model; default property Component delegate }",
        "Region": "QtObject { property var item; property int intersection: 0; default property list<QtObject> parts }",
        "Intersection": "QtObject { enum Mode { Combine, Intersect, Subtract, Xor } }",
        "ExclusionMode": "QtObject { enum Mode { Ignore, Normal } }",
        "Scope": "Item {}",
    },
    "Quickshell.Io": {
        "Process": """QtObject {
    property var command: []
    property bool running: false
    property bool stdinEnabled: false
    property var environment: ({})
    property string workingDirectory: ""
    property QtObject stdout: null
    property QtObject stderr: null
    default property list<QtObject> parts
    signal started()
    signal exited(int code, int status)
    property var wrote: []
    function write(s) { wrote.push(s); }
    function signal(n) {}
}""",
        "SocketServer": 'QtObject { property bool active: false; property string path: ""; property Component handler: null }',
        "SplitParser": 'QtObject { property string splitMarker: "\\n"; signal read(string data) }',
        "Socket": """QtObject {
    property string path: ""
    property bool connected: false
    property QtObject parser: null
    default property list<QtObject> parts
    signal connectionStateChanged()
    signal error(int e)
    function write(s) {}
    function flush() {}
}""",
        "FileView": """QtObject {
    property string path: ""
    property bool watchChanges: false
    property bool printErrors: false
    property bool blockLoading: false
    property bool atomicWrites: false
    default property list<QtObject> parts
    signal fileChanged()
    signal loaded()
    signal loadFailed(int e)
    property string held: ""
    onPathChanged: load()
    Component.onCompleted: load()
    function load() {
        if (held !== "" || path.indexOf("/assets/faces/") < 0) return;
        const x = new XMLHttpRequest();
        x.open("GET", "file://" + path, false); x.send();
        held = x.responseText; loaded();
    }
    function reload() {}
    function text() { return held; }
    function setText(s) {}
    function waitForJob() {}
}""",
    },
    "Quickshell.Wayland": {"WaylandStub": "QtObject {}"},
    "Quickshell.Hyprland": {
        "Hyprland": """QtObject {
    property var toplevels: ({ values: [] })
    property var monitors: ({ values: [] })
    property var focusedMonitor: null
    signal rawEvent(var event)
    function monitorFor(s) { return null; }
    function refreshMonitors() {}
    function refreshToplevels() {}
    function refreshWorkspaces() {}
    function dispatch(s) {}
}"""
    },
}
SINGLETONS = ("Quickshell", "Hyprland")


def build(rig):
    shutil.copytree(ROOT / "presence", rig / "tree/presence")
    shutil.copytree(ROOT / "assets/faces", rig / "tree/assets/faces")
    for path in (rig / "tree/presence").glob("*.qml"):
        text = re.sub(r"\n[ \t]*WlrLayershell\.[^\n]*", "", path.read_text())
        path.write_text(re.sub(r"\n[ \t]*anchors \{(?:\n\s*(?:top|bottom|left|right): true)+\n\s*\}", "", text))
    for module, types in QUICKSHELL.items():
        folder = rig / "stubs" / module.replace(".", "/")
        folder.mkdir(parents=True, exist_ok=True)
        lines = [f"module {module}"]
        for name, body in types.items():
            single = name in SINGLETONS
            (folder / f"{name}.qml").write_text(("pragma Singleton\n" if single else "") + "import QtQuick\n" + body)
            lines.append(f"{'singleton ' if single else ''}{name} 1.0 {name}.qml")
        (folder / "qmldir").write_text("\n".join(lines) + "\n")


class Shell:
    def __init__(self, rig, out):
        self.out = out
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
        self.engine = QQmlEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda ws: self.warnings.extend(w.toString() for w in ws))
        self.engine.addImportPath(str(rig / "stubs"))
        context = self.engine.rootContext()
        context.setContextProperty("rigEnv", {"HOME": str(rig), "DIABLO_PRESENCE_TEST": "1", "DIABLO_PRESENCE_CTRL": "/nonexistent"})
        context.setContextProperty("rigShell", str(rig / "tree/presence"))
        self.component = QQmlComponent(self.engine, QUrl.fromLocalFile(str(rig / "tree/presence/shell.qml")))
        self.window = QQuickWindow()
        self.window.resize(WIDTH, HEIGHT)
        self.window.setColor(QColor(BACK))
        self.window.show()
        self.root = self.component.create()
        if self.root is None:
            sys.exit("\n".join(e.toString() for e in self.component.errors()))
        self.root.setParentItem(self.window.contentItem())
        self.desk = []
        self.wait(300)

    def wait(self, ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def js(self, code):
        expression = QQmlExpression(self.engine.contextForObject(self.root), self.root, code)
        value, _ = expression.evaluate()
        if expression.hasError():
            raise RuntimeError(f"{code}: {expression.error().toString()}")
        return value

    def cursor(self, x, y):
        self.js(f"root.cursor = Qt.point({x}, {y}); follow.anchor = root.cursor; follow.pin(); root.stirred()")

    def ears(self, state, persona="diablo"):
        self.js(f'root.ears = ({{ state: "{state}", persona: "{persona}" }})')

    def words(self, text, wid, state="final", persona="diablo"):
        line = {"words": {"id": wid, "text": text, "persona": persona, "section": "diablo", "state": state, "since": time.time(), "ttl_s": 20}}
        self.js(f"root.hubLine({json.dumps(json.dumps(line))})")
        # Qt rounds Date.now() to the nearest millisecond, so a card stamped here right after could come out older than the words.
        self.wait(5)

    def cards(self, cards):
        self.desk = cards
        self.js(f"root.now = Date.now() / 1000; root.cards = {json.dumps(cards)}")

    def reply(self, cid, persona, text):
        card = {"id": cid, "kind": "reply", "title": persona.title(), "persona": persona, "big": "", "lines": [text], "at": time.time(), "ttl": 60}
        self.cards((self.desk + [card])[-3:])

    def bubbles(self):
        return json.loads(self.js("""JSON.stringify(Array.from(cards.children).filter(c => c.cid !== undefined && c.exit === "")
            .map(c => ({ id: c.cid, x: Math.round(cards.x + c.x + c.card.x), y: Math.round(c.y), w: Math.round(c.card.width), h: Math.round(c.height),
                sharp: c.card.sharp, round: c.card.round, mine: c.card.mine, opacity: c.opacity }))
            .sort((a, b) => a.y - b.y))"""))

    def status(self):
        return json.loads(self.js("""JSON.stringify(status.width > 0 && status.height > 0 && status.doing !== ""
            ? { x: status.x, y: status.y, w: status.width, h: status.height, doing: status.doing } : null)"""))

    def shot(self, name):
        if not self.out:
            return
        result = self.window.contentItem().grabToImage()
        self.wait(120)
        image = result.image()
        out = QImage(image.size(), QImage.Format_RGB32)
        out.fill(QColor(BACK))
        painter = QPainter(out)
        painter.drawImage(0, 0, image)
        painter.end()
        out.save(str(self.out / f"{name}.png"))

    def talk(self, tag, frames=None):
        for i, (who, said, answer) in enumerate(ROUNDS):
            self.ears("listening", who)
            self.words(said[: len(said) // 2], f"{tag}{i}", "live", who)
            self.wait(220)
            self.words(said, f"{tag}{i}", "final", who)
            self.wait(420)
            self.ears("thinking", who)
            self.wait(420)
            self.ears("speaking", who)
            self.reply(f"{tag}r{i}", who, answer)
            self.wait(520)


def overlap(a, b):
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


FAILED = []


def check(ok, what, detail=""):
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        FAILED.append(what)


def side(shell, tag, at, on_left):
    shell.cursor(*at)
    shell.ears("listening", "milim")
    shell.cursor(*at)
    shell.talk(tag)
    shell.wait(400)
    up = shell.bubbles()
    where = "left" if on_left else "right"
    ids = [b["id"] for b in up]
    expected = [name for i in range(4) for name in (f"words-{tag}{i}", f"{tag}r{i}")]
    check(len(ids) >= 5 and ids == expected[-len(ids):], f"orb on the {where}: rounds stay up in order, newest at the bottom", ids)
    mine = ("tr", "bl") if on_left else ("tl", "br")
    theirs = ("tl", "br") if on_left else ("tr", "bl")
    wrong = [b for b in up if (b["sharp"], b["round"]) != (mine if b["mine"] else theirs)]
    check(not wrong, f"orb on the {where}: every bubble has its own corners", wrong)
    check(all(b["y"] >= 12 and b["y"] + b["h"] <= HEIGHT - 12 for b in up), f"orb on the {where}: all on screen", up)
    check(all(a["y"] + a["h"] < b["y"] for a, b in zip(up, up[1:])), f"orb on the {where}: none overlap", up)
    stagger = shell.js("theme.cardStagger")
    theirs_x = {b["x"] for b in up if not b["mine"]}
    mine_x = {b["x"] for b in up if b["mine"]}
    shift = stagger if on_left else -stagger
    check(len(theirs_x) == 1 and mine_x == {x + shift for x in theirs_x},
          f"orb on the {where}: replies by his face, the user's words staggered away from it", (theirs_x, mine_x))
    shell.shot(f"roll-{where}")
    return up


def steady(shell, where, at):
    shell.cursor(*at)
    shell.ears("speaking")
    shell.wait(450)
    without = shell.bubbles()
    check(shell.status() is None, f"{where}: speaking has no pill", shell.status())
    shell.ears("listening")
    shell.wait(300)
    check(shell.status() is None, f"{where}: listening has no pill", shell.status())
    shell.ears("thinking")
    shell.wait(450)
    pill = shell.status()
    check(pill is not None and pill["doing"] == "thinking", f"{where}: thinking has a pill", pill)
    with_pill = shell.bubbles()
    spot = lambda bubbles: [(b["id"], b["x"], b["y"]) for b in bubbles]
    check(spot(with_pill) == spot(without), f"{where}: the bubbles stand the same with and without the pill", (spot(without), spot(with_pill)))
    if pill:
        check(not any(overlap(pill, b) for b in with_pill), f"{where}: the pill is clear of every bubble", (pill, with_pill))
        check(pill["x"] >= 0 and pill["y"] >= 0 and pill["y"] + pill["h"] <= HEIGHT, f"{where}: the pill is on screen", pill)
        face = json.loads(shell.js("JSON.stringify({ x: group.x + orbBox.width / 2, cursor: follow.localY, y: group.y + orbBox.height / 2 })"))
        check(abs(pill["x"] + pill["w"] / 2 - face["x"]) < 1, f"{where}: the pill is centred on his face", (pill, face))
        check(not pill["y"] <= face["cursor"] <= pill["y"] + pill["h"], f"{where}: the pill is off the pointer", (pill, face))
    shell.shot(f"pill-{where.replace(' ', '-')}")


def picture(rig):
    image = QImage(640, 360, QImage.Format_RGB32)
    image.fill(QColor("#22303c"))
    painter = QPainter(image)
    for i, colour in enumerate(("#7fb3d4", "#e0915a", "#6fc49a", "#a98fe0")):
        painter.fillRect(60 + i * 140, 300 - 50 * (i + 1), 100, 50 * (i + 1), QColor(colour))
    painter.end()
    path = rig / "chart.png"
    image.save(str(path))
    return QUrl.fromLocalFile(str(path)).toString()


def pictures(shell, rig):
    src = picture(rig)
    shell.cards([])
    shell.js("root.wordsDone = false")
    shell.cursor(420, 560)
    shell.ears("listening")
    line = {"words": {"id": "V", "text": "What is on this chart?", "persona": "diablo", "section": "diablo", "state": "final",
                      "since": time.time(), "ttl_s": 20, "visuals": [{"kind": "image", "src": src, "caption": ""}]}}
    shell.js(f"root.hubLine({json.dumps(json.dumps(line))})")
    shell.wait(500)
    shell.ears("speaking")
    card = {"id": "Vr", "kind": "reply", "title": "Diablo", "persona": "diablo", "big": "", "lines": ["Sales by quarter, sir. The last one is the best."],
            "at": time.time(), "ttl": 60, "visuals": [
                {"kind": "image", "src": src, "caption": "Sales by quarter"},
                {"kind": "readout", "title": "Totals", "cells": [{"v": "412", "k": "orders"}, {"v": "98%", "k": "on time"}, {"v": "3", "k": "late"}]}]}
    shell.cards([card])
    shell.wait(900)
    up = {b["id"]: b for b in shell.bubbles()}
    check({"words-V", "Vr"} <= set(up), "bubbles with pictures and objects come up", list(up))
    loaded = json.loads(shell.js("""JSON.stringify(Array.from(cards.children).filter(c => c.cid !== undefined).map(c => {
        const found = [];
        const walk = item => { if (item.status !== undefined && item.source !== undefined && item.fillMode !== undefined) found.push(item.status); Array.from(item.children ?? []).forEach(walk); };
        walk(c);
        return found.length ? found.every(s => s === 1) : null; }).filter(x => x !== null))"""))
    check(len(loaded) == 2 and all(loaded), "the pictures load in his bubble and in the reply", loaded)
    if "Vr" in up:
        check(up["Vr"]["h"] > 380, "the reply grows to hold its picture and objects", up["Vr"])
    ordered = sorted(up.values(), key=lambda b: b["y"])
    check(all(b["y"] >= 12 and b["y"] + b["h"] <= HEIGHT - 12 for b in ordered), "bubbles with pictures stay on screen", ordered)
    check(all(a["y"] + a["h"] < b["y"] for a, b in zip(ordered, ordered[1:])), "bubbles with pictures never overlap", ordered)
    shell.shot("pictures")
    many = [{"kind": "table", "title": "Quarters", "head": ["Quarter", "Orders"], "rows": [["Q1", "80"], ["Q2", "100"], ["Q3", "110"], ["Q4", "122"]]},
            {"kind": "image", "src": src, "caption": "Sales by quarter"},
            {"kind": "list", "title": "Next", "items": [{"title": "Restock", "trailing": "Monday"}]},
            {"kind": "places", "title": "Shops", "places": [{"name": "Example Street 12"}, {"name": "Sometown Square"}]}]
    shell.ears("listening")
    shell.words("And the numbers behind it?", "W")
    shell.wait(400)
    shell.ears("speaking")
    shell.cards([card, dict(card, id="Vm", lines=["Here they are, sir."], at=time.time(), visuals=many)])
    shell.wait(1200)
    ordered = shell.bubbles()
    check([b["id"] for b in ordered][-2:] == ["words-W", "Vm"], "a reply with four objects leaves room for his words", ordered)
    check(all(b["y"] >= 12 and b["y"] + b["h"] <= HEIGHT - 12 for b in ordered), "a reply with four objects stays on screen", ordered)
    shell.shot("objects")
    shell.js("""(() => { const card = Array.from(cards.children).find(c => c.cid === "Vm").card; card.openWhole(({ id: "Vm-v3", kind: "visual", title: "Shops", big: "", lines: ["Example Street 12"] })); })()""")
    shell.wait(300)
    opened = json.loads(shell.js("JSON.stringify({ open: root.panelState.open, view: root.panelState.view, id: root.panelState.card?.id })"))
    check(opened == {"open": True, "view": "now", "id": "Vm-v3"}, "an object tapped opens whole in the central card", opened)
    shell.js(f"root.setPanel(({{ open: true, view: 'now', card: {json.dumps(card)} }}))")
    shell.wait(900)
    drawn = shell.js("""(() => { let found = 0; const walk = item => { if (item.status === 1 && item.fillMode !== undefined && String(item.source).endsWith("chart.png")) found++;
        Array.from(item.children ?? []).forEach(walk); }; walk(panel); return found; })()""")
    check(drawn == 1, "a reply made big keeps its picture", drawn)
    shell.shot("big")
    shell.js('root.setPanel({ open: false, card: null })')
    shell.cards([])
    endless = dict(card, id="Ve", at=time.time(), visuals=[{"kind": "code", "code": "x = 1; " * 3000}])
    shell.cards([endless])
    shell.wait(900)
    ordered = shell.bubbles()
    check(ordered[-1]["id"] == "Ve" and ordered[-1]["y"] >= 12 and ordered[-1]["h"] < 520, "one endless line of code stays small", ordered)
    shell.cards([])
    shell.js("root.wordsDone = true; cards.quietMs = 700")
    shell.wait(1500)


def artifact(shell):
    """A web page he keeps, made and then updated, opened from the bubble: the web view gets the artifact itself."""
    shell.js("root.setPanel({ open: false, card: null }); root.prefsKnown = true")
    shell.cards([])
    shell.cursor(420, 560)
    shell.ears("speaking")
    kept = {"kind": "artifact", "title": "Tea timer", "version": "v1", "facts": ["Web page"], "artifact": "0123456789ab", "n": 1, "type": "html"}
    told = lambda: [json.loads(line) for line in json.loads(shell.js("JSON.stringify(webview.wrote)"))]
    drawn = """(() => { const out = []; const walk = item => { if (item.visible === false) return; if (item.text && item.font !== undefined) out.push(item.text);
        Array.from(item.children ?? []).forEach(walk); }; walk(%s); return JSON.stringify(out); })()"""
    for n, line in ((1, "Your tea timer, sir."), (2, "It counts to five now, sir.")):
        shell.cards([{"id": f"A{n}", "kind": "reply", "title": "Diablo", "persona": "diablo", "big": "", "lines": [line], "at": time.time(), "ttl": 60,
                      "visuals": [dict(kept, version=f"v{n}", n=n)]}])
        shell.wait(900)
        words = json.loads(shell.js(drawn % "cards"))
        shell.shot(f"artifact-row-{n}")
        check("WEB PAGE" in words and f"v{n}" in words, f"version {n} is a row that says what it is", words)
        shell.js("""(() => { const walk = item => { if (item.opened !== undefined && item.items?.length) item.opened(item.items[0], 0);
            Array.from(item.children ?? []).forEach(walk); }; walk(cards); })()""")
        shell.wait(1200)
        last = told()[-1]
        spot = json.loads(shell.js("JSON.stringify({ w: Math.round(panel.pageArea.width), h: Math.round(panel.pageArea.height), cw: panel.width, ch: panel.height, covered: panel.pageArea.covered })"))
        check(last["page"] == "artifact:0123456789ab" and (last["w"], last["h"]) == (spot["w"], spot["h"]), f"version {n} opened: the web view gets the artifact", last)
        check(spot["covered"] and spot["w"] > 0.9 * spot["cw"] and spot["h"] > 0.65 * spot["ch"], f"version {n} opened: the page fills the card", spot)
        words = json.loads(shell.js(drawn % "panel"))
        check("Tea timer" in words and not {f"v{n}", "Web page"} & set(words), f"version {n} opened: no figure stands where the page goes", words)
    before = last["stamp"]
    shell.js("""root.hubLine('{"artifact": "ba9876543210"}')""")
    shell.wait(200)
    check(told()[-1]["stamp"] == before, "a change to another artifact leaves the page alone", told()[-1])
    shell.js("""root.hubLine('{"artifact": "0123456789ab"}')""")
    shell.wait(200)
    check(told()[-1]["stamp"] == before + 1, "a change to the open one draws it again", told()[-1])
    shell.js("""root.hubLine('{"artifact": ""}')""")
    shell.wait(200)
    check(told()[-1]["stamp"] == before + 2, "so does the hub coming back", told()[-1])
    shell.shot("artifact-spot")
    shell.js("webview.running = false; webview.exited(1, 0)")
    shell.wait(1900)
    words = json.loads(shell.js(drawn % "panel"))
    check(shell.js("panel.words.undrawn") in words, "with nothing to draw the page the card says so", words)
    shell.shot("artifact-undrawn")
    shell.js("root.setPanel({ open: false, card: null })")
    shell.cards([])
    shell.wait(600)


PLACES = {
    "kind": "places", "title": "Coffee and a short walk", "origin": {"lat": 50.0875, "lon": 14.4213, "label": "Example Station"},
    "places": [
        {"name": "Example Roasters", "lat": 50.0881, "lon": 14.423, "address": "Sample Street 4, Sometown", "kind_label": "Cafe",
         "note": "Quiet in the morning, good flat white", "price": "about 60 kr", "hours": "Open until 22:00",
         "maps_url": "https://www.google.com/maps/search/?api=1&query=Example%20Roasters", "distance_m": 140, "walk_min": 2},
        {"name": "Sample Pottery Studio", "lat": 50.0902, "lon": 14.4181, "address": "Sample Lane 9, Sometown", "kind_label": "Workshop",
         "note": "Drop in and throw a bowl, no booking", "price": "about 250 kr", "hours": "Open until 18:00", "distance_m": 380, "walk_min": 6},
        {"name": "Riverside Garden", "lat": 50.0838, "lon": 14.413, "kind_label": "Park", "note": "A long flat loop by the water", "price": "Free",
         "distance_m": 720, "walk_min": 11},
        {"name": "Fictional Book Barn", "lat": 50.0911, "lon": 14.4262, "address": "Example Square 2, Sometown", "kind_label": "Bookshop",
         "note": "Second hand, with a tea corner", "hours": "Open until 19:00", "distance_m": 530, "walk_min": 8},
        {"name": "Imaginary Night Market", "lat": 50.0795, "lon": 14.4295, "kind_label": "Market", "note": "Street food stalls, busiest after eight",
         "price": "about 90 kr", "distance_m": 1060, "walk_min": 17},
    ],
}
FIND_PLACES = """(() => { const out = []; const walk = item => { if (item.visual !== undefined && item.big !== undefined && item.selected !== undefined) out.push(item);
    Array.from(item.children ?? []).forEach(walk); }; walk(%s); return out; })()"""
TILES = """(() => { let all = 0, ready = 0; const walk = item => { if (item.fillMode !== undefined && String(item.source).indexOf("arcgisonline") >= 0) {
    all++; if (item.status === 1) ready++; } Array.from(item.children ?? []).forEach(walk); }; walk(%s); return JSON.stringify([ready, all]); })()"""


def places_map(shell):
    shell.js('root.setPanel({ open: false, card: null })')
    shell.cards([])
    for b in shell.bubbles():
        shell.js(f'root.closeCard("{b["id"]}"); cards.remove("{b["id"]}", "here")')
    shell.wait(600)
    shell.cursor(420, 560)
    shell.ears("speaking")

    def bubble(cid, visual, line, name):
        card = {"id": cid, "kind": "reply", "title": "Diablo", "persona": "diablo", "big": "", "lines": [line], "at": time.time(), "ttl": 60,
                "visuals": [visual]}
        for b in shell.bubbles():
            shell.js(f'root.closeCard("{b["id"]}"); cards.remove("{b["id"]}", "here")')
        shell.cards([card])
        for _ in range(30):
            shell.wait(200)
            tiles = json.loads(shell.js(TILES % "cards"))
            if tiles[1] and tiles[0] == tiles[1]:
                break
        shell.wait(300)
        up = shell.bubbles()
        mine = [b for b in up if b["id"] == cid]
        check(len(mine) == 1, f"{name}: the reply with places comes up", up)
        check(all(b["y"] >= 12 and b["y"] + b["h"] <= HEIGHT - 12 and b["x"] >= 0 and b["x"] + b["w"] <= WIDTH for b in up), f"{name}: on screen", up)
        check(all(a["y"] + a["h"] < b["y"] for a, b in zip(up, up[1:])), f"{name}: no overlap", up)
        shell.shot(name)
        return card, tiles

    card, tiles = bubble("P1", PLACES, "Five places close by, sir.", "places-bubble")
    print(f"     tiles ready {tiles[0]} of {tiles[1]}", flush=True)
    found = shell.js("(" + FIND_PLACES % "cards" + ").length")
    check(found == 1, "a places object draws one map card", found)
    shown = json.loads(shell.js("""(() => { const p = (%s)[0]; const pins = []; const walk = item => { if (item.lit !== undefined && item.at !== undefined && item.modelData?.n)
        pins.push({ n: item.modelData.n, x: item.x, y: item.y, w: item.width, shown: item.visible, inside: item.x >= 0 && item.y >= 0 }); Array.from(item.children ?? []).forEach(walk); };
        walk(p); return JSON.stringify({ pins: pins, w: p.width, h: p.height }); })()""" % (FIND_PLACES % "cards")))
    check(len(shown["pins"]) == 5 and all(p["shown"] and p["inside"] for p in shown["pins"]), "every pin is on the map", shown)
    check(shown["w"] <= 400, "the map card stays inside the bubble's width", shown)
    shell.js("(" + FIND_PLACES % "cards" + ")[0].pick(2)")
    shell.wait(500)
    lit = shell.js("(" + FIND_PLACES % "cards" + ")[0].place.name")
    check(lit == "Riverside Garden", "a picked pin shows its card", lit)
    shell.shot("places-selected")

    known = shell.js("root.prefsKnown")
    shell.js("root.prefsKnown = true")
    shell.js(f"root.setPanel(({{ open: true, view: 'now', card: {{ id: 'P1-v0', kind: 'visual', title: 'Coffee and a short walk', big: '', lines: [], places: {json.dumps(PLACES)} }} }}))")
    for _ in range(30):
        shell.wait(200)
        tiles = json.loads(shell.js(TILES % "panel"))
        if tiles[1] and tiles[0] == tiles[1]:
            break
    shell.wait(300)
    big = json.loads(shell.js("JSON.stringify((" + FIND_PLACES % "panel" + ").map(p => ({ big: p.big, w: p.width, h: p.height })))"))
    check(len(big) == 1 and big[0]["big"] and big[0]["h"] > 300, "opened whole, places fill the central card", big)
    shell.js("(" + FIND_PLACES % "panel" + ")[0].pick(4)")
    shell.wait(500)
    shell.shot("places-whole")
    shell.js('root.setPanel({ open: false, card: null })')
    shell.js(f"root.prefsKnown = {'true' if known else 'false'}")

    away = dict(PLACES, title="Somewhere to read", origin=None)
    away.pop("origin")
    bubble("P2", away, "These, sir.", "places-no-origin")
    bare = {"kind": "places", "title": "Shops", "places": [{"name": "Example Hardware", "address": "Example Street 12, Sometown"},
                                                         {"name": "Sometown Market", "note": "Fresh bread on Saturdays"}]}
    bubble("P3", bare, "Two shops, sir.", "places-no-coordinates")
    check(shell.js("(" + FIND_PLACES % "cards" + ")[0].model.mapped") is False, "no coordinates draw no map", "")
    one = {"kind": "places", "title": "Dinner", "places": [dict(PLACES["places"][0], name="Example Bistro", kind_label="Restaurant")]}
    bubble("P4", one, "One place, sir.", "places-single")
    shell.cards([])
    shell.wait(400)


def ageing(shell):
    shell.js("root.away = ({}); cards.quietMs = 600000; cards.fadeMs = 800")
    shell.cursor(420, 560)
    shell.ears("listening", "milim")
    shell.cursor(420, 560)
    shell.talk("A")
    shell.ears("asleep")
    shell.wait(400)
    ids = lambda: [b["id"] for b in shell.bubbles()]
    faded = lambda: json.loads(shell.js("""JSON.stringify(Array.from(cards.children).filter(c => c.cid !== undefined && c.exit === "" && c.card.opacity < 0.95)
        .map(c => c.cid))"""))
    before = ids()
    shell.shot("age-before")
    shell.js("cards.hovers += 1; cards.linger = [2600, 1800, 1000]")
    shell.wait(3500)
    check(ids() == before and not faded(), "with the pointer on the stack nothing ages", (ids(), faded()))
    shell.js("cards.hovers -= 1")
    for _ in range(40):
        if faded():
            break
        shell.wait(100)
    shell.wait(250)
    check(bool(faded()) and before[-1] not in faded(), "an older bubble fades before it leaves", faded())
    shell.shot("age-fading")
    shell.js("cards.hovers += 1")
    shell.wait(400)
    check(not faded(), "the pointer on the stack brings a fading one back", faded())
    shell.js("cards.hovers -= 1")
    shell.wait(6000)
    check(ids() == before[-1:], "older bubbles leave on their own and the newest stays", (before, ids()))
    rows = shell.js("Array.from(cards.children).filter(c => c.cid !== undefined).length")
    check(rows == 1, "faded bubbles take no room", rows)
    shell.shot("age-after")
    shell.cards(shell.desk)
    shell.wait(500)
    check(ids() == before[-1:], "a faded bubble does not come back while its card is still on the desk", ids())

    practice = {"id": "coach", "kind": "practice", "title": "Japanese", "big": "", "lines": [], "at": time.time(), "ttl": 600,
                "practice": {"id": "w1", "question": "How do you ask for water?", "ask": "", "say": "water", "right": 2, "missed": 0, "last": None, "was": None}}
    ask = {"id": "ask", "kind": "reminder", "title": "Reminder", "big": "", "lines": ["Water the basil."], "question": "q1",
           "choices": ["Done", "Later"], "at": time.time(), "ttl": 600}
    shell.cards([practice, ask])
    shell.reply("C1", "diablo", "Close, sir. Try it once more.")
    shell.wait(300)
    shell.cards([practice, ask])
    shell.reply("C2", "diablo", "That is the one.")
    shell.wait(7000)
    check(ids() == ["coach", "ask", "C2"], "the practice card and an open question stay, the old replies go", ids())
    shell.shot("age-pending")

    def two(tag):
        shell.js('root.cards = []; root.dismissed = ({}); cards.evicted = ({}); cards.entries = []; cards.take([], "here"); cards.linger = [600000]')
        shell.wait(600)
        shell.words("What time is it?", tag, "final")
        shell.cards([])
        shell.reply(f"{tag}r", "diablo", "Nine, sir.")
        shell.wait(900)
        shell.js("cards.linger = [700]")
        for _ in range(40):
            if faded():
                break
            shell.wait(100)

    shell.js("root.cards = []")
    two("D")
    shell.js('cards.hovers += 1; root.closeCard("Dr"); cards.remove("Dr", "here")')
    shell.wait(300)
    shell.js("cards.hovers -= 1")
    shell.wait(2500)
    check(ids() == ["words-D"] and not faded(), "the last bubble left never ages out", (ids(), faded()))

    two("E")
    shell.js('cards.veiled = c => c.kind === "words"; cards.refresh()')
    shell.wait(100)
    shell.js("cards.veiled = c => false; cards.refresh()")
    shell.wait(100)
    check("words-E" in ids(), "a bubble veiled mid fade comes back", ids())
    for _ in range(100):
        if "words-E" not in ids():
            break
        shell.wait(100)
    check(ids() == ["Er"], "a bubble veiled mid fade still ages out", (ids(), faded()))

    box = json.loads(shell.js("JSON.stringify({ x: cards.x + cards.width / 2, y: (cards.upper + cards.lower) / 2 })"))
    check(shell.js(f"cards.covers(Qt.point({box['x']}, {box['y']}))") and not shell.js("cards.covers(Qt.point(-5, -5))"),
          "the stack knows when the pointer is over it, also over a page", box)


def orb_at(shell):
    return json.loads(shell.js("JSON.stringify({ x: Math.round(group.x), y: Math.round(group.y), w: group.width, h: group.height })"))


def docked(shell):
    shell.js('root.prefsKnown = true; root.followCursor = false; root.dockPlace = ({ screen: "A", x: 1, y: 0.5 }); cards.linger = [600000]')
    shell.cards([])
    shell.js("root.wordsDone = true")
    shell.cursor(300, 300)
    shell.ears("speaking")
    shell.reply("D1", "diablo", "Done, sir. The lamp is at thirty percent.")
    shell.reply("D2", "milim", "Okay! Basil at eight tonight.")
    shell.wait(900)
    home = orb_at(shell)
    check(home["x"] == WIDTH - 22 - home["w"] and abs(home["y"] - (HEIGHT - home["h"]) / 2) <= 1,
          "docked on the right edge: the orb stands in that spot", home)
    for at in ((40, 40), (WIDTH - 60, HEIGHT - 40), (900, 480)):
        shell.cursor(*at)
        shell.wait(250)
        check(orb_at(shell) == home, f"docked: the cursor at {at} does not move the orb", (orb_at(shell), home))
    up = shell.bubbles()
    check(len(up) == 2 and all(b["x"] + b["w"] <= home["x"] for b in up), "docked on the right: the cards open to its left, toward the middle", (up, home))
    check(all(b["y"] >= 12 and b["y"] + b["h"] <= HEIGHT - 12 for b in up), "docked: the cards are on screen", up)
    shell.shot("docked-right")

    shell.js('root.dockPlace = ({ screen: "A", x: 0, y: 1 })')
    shell.wait(900)
    low = orb_at(shell)
    up = shell.bubbles()
    check(low["x"] == 22 and low["y"] == HEIGHT - 22 - low["h"], "docked at the bottom left: the orb is in the corner", low)
    check(all(b["x"] >= low["x"] + low["w"] for b in up), "docked at the left: the cards open to its right", (up, low))
    check(all(b["y"] + b["h"] <= low["y"] + low["h"] for b in up) and all(a["y"] + a["h"] < b["y"] for a, b in zip(up, up[1:])),
          "docked at the bottom: the cards grow upward from it, not past the screen", (up, low))
    shell.shot("docked-bottom-left")

    inside = json.loads(shell.js("""JSON.stringify({ shown: group.shown, grab: [dockHit.x, dockHit.y, dockHit.width, dockHit.height],
        mask: follow.mask.parts.some(r => r.item === dockHit), cards: [cardsHit.x, cardsHit.y, cardsHit.width, cardsHit.height] })"""))
    gx, gy, gw, gh = inside["grab"]
    check(inside["mask"] and inside["shown"], "docked: the layer's input region holds the orb to drag it", inside)
    check(gw <= low["w"] and gh <= low["h"] and low["x"] <= gx and gx + gw <= low["x"] + low["w"] and low["y"] <= gy and gy + gh <= low["y"] + low["h"],
          "docked: what takes the pointer is his disc and nothing wider", (inside, low))
    cx, cy, cw, ch = inside["cards"]
    check(cx >= low["x"] + low["w"] - 1 and cx + cw <= WIDTH and cy >= 0 and cy + ch <= HEIGHT,
          "docked: the cards' input region is the cards' own column", inside)

    shell.js("root.setDock(0.5, 0.2)")
    shell.wait(900)
    moved = orb_at(shell)
    check(moved["x"] != low["x"] and abs(moved["x"] - (22 + 0.5 * (WIDTH - 44 - moved["w"]))) <= 1, "a new place moves the orb there", moved)
    up = shell.bubbles()
    check(all(b["y"] >= moved["y"] for b in up) or all(b["y"] >= 12 for b in up), "docked in the upper half: the cards open downward and stay on screen", (up, moved))

    shell.js("root.dockAt = 5; root.hubDock = ({ mode: 'follow', x: 0, y: 0, at: 4 }); root.judgeHubDock()")
    check(shell.js("root.dockMode") is True, "an older hub stamp does not undo his place", shell.js("root.dockAt"))
    shell.js("root.hubDock = ({ mode: 'dock', x: 1, y: 1, at: 9 }); root.judgeHubDock()")
    shell.wait(900)
    corner = orb_at(shell)
    check(corner["x"] == WIDTH - 22 - corner["w"] and corner["y"] == HEIGHT - 22 - corner["h"], "the assistants docking him at the bottom right puts the orb there", corner)
    shell.js("root.hubDock = ({ mode: 'follow', at: 12 }); root.judgeHubDock()")
    check(shell.js("root.followCursor") is True and shell.js("root.dockAt") == 12, "the assistants can send him back to the cursor", shell.js("root.followCursor"))
    shell.cursor(700, 300)
    shell.wait(300)
    check(abs(orb_at(shell)["x"] - corner["x"]) > 100, "following again, the orb is beside the cursor", orb_at(shell))
    shell.js('root.hubUrl = "http://127.0.0.1:1"; root.setDock(0.2, 0.2)')
    shell.wait(600)
    check(shell.js("root.dockSending") == 0 and shell.js("root.dockUnsynced") is True,
          "a dock the hub could not take is marked to be sent again, and nothing stays pending", shell.js("root.dockSending"))
    shell.js('root.hubUrl = ""; root.dockUnsynced = false; root.followCursor = true')
    shell.cards([])
    shell.js("root.wordsDone = true; cards.quietMs = 700")
    shell.wait(1500)


TEXT = """JSON.stringify({ home: cards.parent === textPanel.home ? "panel" : "orb", up: cards.up, visible: textPanel.visible,
    bar: { x: Math.round(bar.x), y: Math.round(bar.y), w: bar.width, h: bar.height, shown: textPanel.barShown, said: textPanel.said, doing: textPanel.doing },
    screen: textPanel.screen?.name, corner: textPlace.corner, mode: textPlace.kept.mode })"""


def text_state(shell):
    return json.loads(shell.js("(() => { const bar = textPanel.bar; return " + TEXT + "; })()"))


def panel_bubbles(shell):
    at = json.loads(shell.js("""(() => { const p = cards.mapToItem(root, 0, 0); return JSON.stringify({ x: p.x - cards.x, y: p.y - cards.y }); })()"""))
    return [dict(b, x=b["x"] + at["x"], y=b["y"] + at["y"]) for b in shell.bubbles()]


def stable(bubbles):
    return [(b["id"], b["x"], b["y"], b["w"], b["h"]) for b in bubbles]


def clear_cards(shell):
    shell.cards([])
    for b in shell.bubbles():
        shell.js(f'root.closeCard("{b["id"]}"); cards.remove("{b["id"]}", "here")')
    shell.js("root.wordsDone = true")
    shell.wait(900)


def text_panel(shell):
    shell.js("root.prefsKnown = true; cards.linger = [600000]; cards.quietMs = 600000; root.away = ({}); textPlace.known = true")
    clear_cards(shell)
    shell.cursor(420, 560)
    shell.ears("speaking")
    shell.reply("T1", "diablo", "Done, sir. The lamp is at thirty percent.")
    shell.reply("T2", "milim", "Okay! Basil at eight tonight.")
    shell.wait(900)
    before = text_state(shell)
    beside = stable(shell.bubbles())
    orb = orb_at(shell)
    check(before["mode"] == "beside" and before["home"] == "orb" and not before["visible"], "the text panel is off until it is asked for", before)
    check(len(beside) == 2 and all(x >= orb["x"] + orb["w"] / 2 for _, x, _, _, _ in beside), "with the panel off the cards grow out of the orb", (beside, orb))

    shell.js('textPlace.choose({ mode: "panel" })')
    shell.wait(900)
    on = text_state(shell)
    up = panel_bubbles(shell)
    bar = on["bar"]
    check(on["home"] == "panel" and on["visible"] and bar["shown"], "switched on, the cards on screen move into the panel at once", on)
    check(abs(bar["x"] + bar["w"] / 2 - WIDTH / 2) <= 1 and bar["y"] == 12, "the panel starts at the top centre", bar)
    check(bar["said"] == "Speaking", "the panel says what he does", bar)
    shell.js("textPanel.sample.stop()")
    check([b["id"] for b in up] == ["T1", "T2"] and up[0]["y"] >= bar["y"] + bar["h"]
          and all(bar["x"] <= b["x"] and b["x"] + b["w"] <= bar["x"] + bar["w"] for b in up), "the replies hang under it, inside its width", (up, bar))
    check(all(a["y"] + a["h"] < b["y"] for a, b in zip(up, up[1:])), "the replies in the panel never overlap", up)
    check(orb_at(shell) == orb, "the orb stays beside the cursor", (orb_at(shell), orb))
    shell.shot("text-panel")
    for at in ((900, 300), (WIDTH - 60, HEIGHT - 40), (40, 40)):
        shell.cursor(*at)
        shell.wait(120)
        check(stable(panel_bubbles(shell)) == stable(up), f"the cursor at {at} does not move the text", panel_bubbles(shell))
    shell.cursor(420, 560)
    drawn = json.loads(shell.js("JSON.stringify(root.drawn())"))
    check(all(any(abs(d[0] - bar["x"]) <= 1 and abs(d[1] - b["y"]) <= 1 for d in drawn) for b in up) and [bar["x"], bar["y"], bar["w"], bar["h"]] in drawn,
          "screenshots without him leave out the panel and its cards", drawn)
    hit = json.loads(shell.js("JSON.stringify({ bar: textPanel.mask.item === textPanel.bar, cards: textPanel.mask.parts.some(r => r.item && r.item.height > 0), orb: follow.mask.item !== null })"))
    check(hit == {"bar": True, "cards": True, "orb": False}, "only the panel and its cards take the pointer", hit)

    shell.ears("thinking")
    shell.wait(400)
    check(text_state(shell)["bar"]["said"] == "Thinking" and shell.js("status.doing") == "", "the status is in the panel and no longer beside the orb", text_state(shell))
    shell.js('root.hubTurns = [{ origin: "desk", since: 1 }]; root.hubLive = ({ text: "Reading the timetable", since: Date.now() / 1000 - 4 })')
    shell.wait(300)
    check(text_state(shell)["bar"]["said"].startswith("Reading the timetable"), "a long turn says what it is on", text_state(shell))
    shell.shot("text-panel-working")
    shell.js("root.hubTurns = []; root.hubLive = null")

    for x, corner, left in ((5, "top-left", 12), (WIDTH - 420, "top-right", WIDTH - 12 - bar["w"]), (WIDTH / 2 - 120, "top", (WIDTH - bar["w"]) / 2)):
        shell.js(f"textPanel.bar.x = {x}; textPanel.bar.y = 200; textPanel.land()")
        shell.wait(500)
        got = text_state(shell)
        check(got["corner"] == corner and abs(got["bar"]["x"] - left) <= 1 and got["bar"]["y"] == 12, f"let go near the {corner} it snaps there", got)
        check(all(b["x"] >= got["bar"]["x"] and b["x"] + b["w"] <= got["bar"]["x"] + bar["w"] for b in panel_bubbles(shell)), f"the replies go with it to the {corner}", got)
        shell.shot(f"text-panel-{corner}")

    shell.js("textPlace.kept = ({ mode: 'panel', corner: 'top', at: 5 }); textPlace.hear(({ mode: 'beside', corner: 'top', at: 4 }))")
    check(shell.js("textPlace.fixed") is True, "an older word from the hub does not undo his choice", "")
    shell.js("textPlace.hear(({ mode: 'panel', corner: 'top-left', at: 9 }))")
    shell.wait(500)
    check(text_state(shell)["bar"]["x"] == 12, "asked in words, the panel moves", text_state(shell))
    shell.js('textPlace.hubUrl = "http://127.0.0.1:1"; textPlace.choose({ corner: "top" })')
    shell.wait(600)
    check(shell.js("textPlace.sending") == 0 and shell.js("textPlace.kept.unsent") is True, "a choice the hub could not take is sent again later", "")
    shell.js("textPlace.start(JSON.parse(JSON.stringify(textPlace.kept)))")
    check(shell.js("textPlace.kept.unsent") is True, "also after a restart", "")
    shell.js("""textPlace.hubUrl = ""; textPlace.kept = Object.assign({}, textPlace.kept, { unsent: false })""")

    check(shell.js("textPanel.sample.running") is True, "a change shows the panel for a moment, also with nothing to say", "")
    shell.js("textPanel.sample.stop()")
    full = """({ values: [{ name: "A", activeWorkspace: { hasFullscreen: true, toplevels: { values: [{ wayland: { fullscreen: %s } }] } } }] })"""
    shell.js("Hyprland.monitors = " + full % "true")
    shell.wait(300)
    check(not text_state(shell)["visible"] and shell.js("textPanel.areas().length") == 0, "under a fullscreen window the panel is not drawn", text_state(shell))
    shell.js("Hyprland.monitors = " + full % "false")
    shell.wait(300)
    check(text_state(shell)["visible"], "over a maximized one it is", text_state(shell))
    shell.js("Hyprland.monitors = ({ values: [] })")
    shell.js("""(() => { const one = Quickshell.screens[0]; Quickshell.screens = [one, { name: "B", x: %d, y: 0, width: %d, height: %d }]; root.cursor = Qt.point(%d, 300); })()""" % (WIDTH, WIDTH, HEIGHT, WIDTH + 200))
    shell.wait(400)
    drawn = json.loads(shell.js("JSON.stringify(textPanel.areas())"))
    check(text_state(shell)["screen"] == "B" and all(d[0] >= WIDTH for d in drawn), "the panel comes along to the monitor in use", (text_state(shell), drawn))
    shell.js("cards.hovers += 1; root.cursor = Qt.point(420, 560)")
    shell.wait(300)
    check(text_state(shell)["screen"] == "B", "with the pointer on it, it stays where it is", text_state(shell))
    shell.js("cards.hovers -= 1")
    shell.wait(300)
    check(text_state(shell)["screen"] == "A", "let go, it comes back", text_state(shell))
    shell.js("Quickshell.screens = [Quickshell.screens[0]]")
    shell.cursor(420, 560)
    shell.js('root.setPanel({ open: true, view: "settings" })')
    shell.wait(900)
    big = text_state(shell)
    check(big["home"] == "orb" and not big["bar"]["shown"] and not big["visible"], "with the central card open the replies stand beside it", big)
    shell.shot("text-panel-central")
    shell.js('root.setPanel({ open: false })')
    shell.wait(900)
    check(text_state(shell)["home"] == "panel", "the central card closed, the panel is back", text_state(shell))

    shell.ears("asleep")
    clear_cards(shell)
    shell.wait(300)
    gone = text_state(shell)
    check(not gone["visible"] and not gone["bar"]["shown"], "with nothing to say the panel is gone", gone)

    ask = {"id": "ask", "kind": "reminder", "title": "Reminder", "big": "", "lines": ["Water the basil."], "at": time.time(), "ttl": 600}
    shell.js("root.moment = ''; lingerClock.stop()")
    shell.wait(300)
    shell.cards([ask])
    shell.wait(700)
    check(text_state(shell)["visible"] and shell.js("root.up") is False, "a card that comes on its own is in the panel and does not bring the orb up", (text_state(shell), shell.js("root.up")))
    clear_cards(shell)

    shell.js('root.desk = ({ held: true, at: Date.now() / 1000, since: 0 })')
    shell.cards([dict(ask, question="q1", choices=["Done", "Later"])])
    shell.wait(900)
    voice = text_state(shell)
    asked = panel_bubbles(shell)
    pill = json.loads(shell.js("JSON.stringify({ areas: field.areas(), reach: field.reach })"))
    check(shell.js("root.faceless") is True and not voice["bar"]["shown"] and voice["home"] == "panel", "while he works by voice the field stands in for the bar", voice)
    check(len(asked) == 1 and asked[0]["y"] >= pill["reach"] and abs(asked[0]["x"] + asked[0]["w"] / 2 - WIDTH / 2) <= 1, "a question then hangs under the field", (asked, pill))
    shell.js('textPlace.choose({ corner: "top-right" })')
    shell.wait(900)
    moved = panel_bubbles(shell)
    pill = json.loads(shell.js("JSON.stringify(field.areas())"))
    check(not text_state(shell)["bar"]["shown"] and pill[0]["x"] + pill[0]["w"] == WIDTH - 16 and moved[0]["x"] + moved[0]["w"] == WIDTH - 12, "field and question sit in the same corner", (pill, moved))
    shell.shot("text-panel-voice")
    shell.js('textPlace.choose({ mode: "beside" })')
    shell.wait(900)
    there = json.loads(shell.js("JSON.stringify({ x: cards.x, y: cards.upper, want: cards.spot.x, home: cards.parent === cardsHome })"))
    pill = json.loads(shell.js("JSON.stringify(field.areas())"))
    check(there["home"] and there["x"] == there["want"] and there["x"] > 420 and abs(pill[0]["x"] + pill[0]["w"] / 2 - WIDTH / 2) <= 1,
          "switched off while he works by voice, the question goes to the cursor and the field to the middle", (there, pill))
    shell.js('textPlace.choose({ mode: "panel", corner: "top" }); textPanel.sample.stop(); root.desk = ({ held: false, at: 1, until: 0 })')
    clear_cards(shell)
    shell.wait(300)

    point = {"show": "S1", "count": 1, "at": time.time(), "item": {"id": 7, "kind": "pointing", "title": "Here"},
             "beats": [{"n": 0, "say": "Here.", "caption": True, "at": time.time(), "marks": [
                 {"kind": "ring", "box": {"x": 400, "y": 300, "w": 160, "h": 40}}, {"kind": "spotlight", "box": {"x": 400, "y": 300, "w": 160, "h": 40}}]}], "linger": 0.2}
    marks = lambda: json.loads(shell.js("JSON.stringify({ kept: pointing.kept.map(m => m.kind), over: pointing.play.over, close: pointing.closeAt(({ x: 0, y: 0, w: %d, h: %d })), areas: pointing.areas().length })" % (WIDTH, HEIGHT)))
    shell.js(f"pointing.loadedOnce = true; pointing.load({json.dumps(json.dumps(point))})")
    shell.wait(3200)
    kept = marks()
    check(kept["kept"] == ["ring", "label"] and not kept["over"] and kept["close"], "what he points at stays with the panel, the spotlight fades", kept)
    shell.js('pointing.hubUrl = "http://127.0.0.1:1"; pointing.dismiss()')
    shell.wait(700)
    check(shell.js("pointing.owed") == 7 and shell.js("pointing.paying") is False, "a close the hub did not hear is told again later", shell.js("pointing.owed"))
    shell.js('pointing.hubUrl = ""; pointing.owed = 0')
    check(marks()["kept"] == [] and marks()["areas"] == 0, "its close button takes it down", marks())
    shell.js(f"pointing.load({json.dumps(json.dumps(dict(point, show='S2')))})")
    shell.wait(300)
    shell.js("pointing.load(JSON.stringify({ show: 'S2', cleared: true, at: Date.now() / 1000, beats: [] }))")
    shell.wait(700)
    check(marks()["areas"] == 0, "cleared by the hub, it goes", marks())
    shell.js(f"pointing.load({json.dumps(json.dumps(dict(point, show='S3')))})")
    shell.wait(300)

    shell.ears("speaking")
    shell.cursor(420, 560)
    shell.reply("T1", "diablo", "Done, sir. The lamp is at thirty percent.")
    shell.wait(500)
    shell.js('textPlace.choose({ mode: "beside" })')
    shell.wait(3200)
    off = text_state(shell)
    check(marks()["areas"] == 0, "with the panel off the marks fade as before", marks())
    check(off["home"] == "orb", "switched off, the replies go back to the orb", off)
    clear_cards(shell)
    shell.reply("T1", "diablo", "Done, sir. The lamp is at thirty percent.")
    shell.reply("T2", "milim", "Okay! Basil at eight tonight.")
    shell.wait(900)
    check(orb_at(shell) == orb and stable(shell.bubbles()) == beside, "off again, orb and cards stand exactly where they stood before", (stable(shell.bubbles()), beside))
    shell.wait(4200)
    check(not text_state(shell)["visible"], "off again, no panel is drawn", text_state(shell))
    clear_cards(shell)
    shell.js("cards.quietMs = 700")


def conversation(shell):
    side(shell, "L", (420, 560), True)
    steady(shell, "middle", (420, 560))
    steady(shell, "top edge", (420, 8))
    steady(shell, "bottom edge", (420, HEIGHT - 8))
    side(shell, "R", (WIDTH - 40, 560), False)
    steady(shell, "right side", (WIDTH - 40, 560))
    steady(shell, "right side at the bottom", (WIDTH - 40, HEIGHT - 8))

    shell.cursor(420, 560)
    shell.ears("asleep")
    shell.wait(300)
    before = [b["id"] for b in shell.bubbles()]
    shell.cards([])
    shell.wait(500)
    check([b["id"] for b in shell.bubbles()] == before, "cards that run out of time stay as history", (before, shell.bubbles()))
    newest = before[-1]
    shell.js(f'root.closeCard("{newest}"); cards.remove("{newest}", "here")')
    shell.wait(600)
    check([b["id"] for b in shell.bubbles()] == before[:-1], "a closed one leaves", shell.bubbles())
    shell.js('root.away = ({ milim: Date.now() / 1000 })')
    shell.wait(600)
    left = [b["id"] for b in shell.bubbles()]
    check(left == ["Rr1", "words-R3"], "sent away, her replies and what was said to her leave", left)
    shell.words("the radio is on in the background", "noise", "live")
    shell.wait(400)
    check("words-noise" in [b["id"] for b in shell.bubbles()], "words heard show at once", shell.bubbles())
    shell.js("root.hubLine(JSON.stringify({ words: null }))")
    shell.wait(600)
    check([b["id"] for b in shell.bubbles()] == left, "words the hub takes back leave no history", shell.bubbles())
    rows = shell.js("Array.from(cards.children).filter(c => c.cid !== undefined).length")
    check(rows == len(left), "bubbles that left are gone for good", rows)
    shell.reply("Rr1", "diablo", "Done again, sir. The lamp is at twenty percent.")
    shell.wait(600)
    again = [b["id"] for b in shell.bubbles()]
    check(again == ["words-R3", "Rr1"], "a card shown again comes in at the bottom", again)
    shell.cards([])
    shell.wait(300)
    shell.js("root.wordsDone = true; cards.quietMs = 700")
    shell.wait(1500)
    shell.shot("closed")
    check(not shell.bubbles() and not shell.js("root.cardsUp"), "the whole conversation closes after a quiet while", shell.bubbles())


SECTIONS = {
    "conversation": lambda shell, rig: conversation(shell),
    "docked": lambda shell, rig: docked(shell),
    "text": lambda shell, rig: text_panel(shell),
    "pictures": pictures,
    "artifact": lambda shell, rig: artifact(shell),
    "places": lambda shell, rig: places_map(shell),
    "ageing": lambda shell, rig: ageing(shell),
}


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    names = sys.argv[2:] or list(SECTIONS)
    if out:
        out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        rig = Path(tmp)
        build(rig)
        shell = Shell(rig, out)
        shell.js("cards.linger = [600000]")
        for name in names:
            SECTIONS[name](shell, rig)

        check(not shell.warnings, "no QML warnings", sorted(set(shell.warnings)))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
