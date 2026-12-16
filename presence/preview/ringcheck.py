#!/usr/bin/env python3
"""Runs the real shell.qml offscreen (shellcheck.py's rig) through a live session: the ring on an invented settings
window, and the introduction in the field. `python3 presence/preview/ringcheck.py [OUT_DIR]` saves pictures."""

import json
import sys
import tempfile
from pathlib import Path

from fieldcheck import desk, field
from shellcheck import FAILED, WIDTH, Shell, build, check

ROWS = ["Network", "Sound", "Displays", "Keyboard", "Notifications"]
APP = """import QtQuick
Rectangle {
    x: 420; y: 170; width: 860; height: 560; radius: 10; color: "#f4f4f2"
    Column {
        x: 16; y: 20; spacing: 6
        Repeater {
            model: %s
            Rectangle { width: 210; height: 40; radius: 6; color: index === 1 ? "#dcdcd8" : "transparent"
                Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: modelData; font.pixelSize: 16; color: "#222" } }
        }
    }
    Rectangle { x: 245; width: 1; height: parent.height; color: "#d8d8d4" }
    Text { x: 275; y: 24; text: "Sound"; font.pixelSize: 24; color: "#222" }
    Row { x: 275; y: 84; spacing: 10
        Repeater { model: ["Output", "Input", "Sound effects"]
            Rectangle { width: 130; height: 38; radius: 6; color: "#e4e4e0"
                Text { anchors.centerIn: parent; text: modelData; font.pixelSize: 15; color: "#222" } } } }
    Rectangle { x: 700; y: 500; width: 140; height: 40; radius: 6; color: "#c8452f"
        Text { anchors.centerIn: parent; text: "Delete profile"; font.pixelSize: 15; color: "white" } }
}"""
SOUND, INPUT, DELETE = [436, 236, 210, 40], [835, 254, 130, 38], [1120, 670, 140, 40]


def live(shell, box=None, state="guess", intro=None, on=True):
    shell.js("root.live = " + json.dumps({"on": on, "ring": {"box": box, "state": state} if box else None, "intro": intro}))


def area(shell):
    return json.loads(shell.js("JSON.stringify(ring.area)"))


def around(got, box):
    return got and got["x"] < box[0] and got["y"] < box[1] and got["x"] + got["w"] > box[0] + box[2] and got["y"] + got["h"] > box[1] + box[3] and got["w"] < box[2] + 30


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        rig = Path(tmp)
        build(rig)
        shell = Shell(rig, out)
        shell.js(f"Qt.createQmlObject({json.dumps(APP % json.dumps(ROWS))}, root).z = -1")
        shell.ears("listening")
        desk(shell, held=True)
        for step in ("press", "scroll", "type", "back", "stop"):
            live(shell, intro=step)
            shell.wait(700)
            got = json.loads(shell.js("JSON.stringify({ hint: field.hint, box: field.box })"))
            check(got["hint"] and got["box"]["h"] == 40, f"the introduction's {step} line stands in the empty field, on one row", got)
            shell.shot(f"ring-0-intro-{step}")
        check(area(shell) is None, "no ring before he says something", area(shell))

        desk(shell, "Open the", held=True)
        live(shell, SOUND)
        shell.wait(300)
        check(around(area(shell), SOUND), "the ring is around the control, not over the app", area(shell))
        shell.shot("ring-1-guess")
        desk(shell, "Open the sound settings and go to input", held=True)
        live(shell, INPUT)
        shell.wait(50)
        passing = area(shell)
        check(SOUND[0] < passing["x"] < INPUT[0], "it slides to the next guess", passing)
        shell.wait(300)
        check(around(area(shell), INPUT), "and lands on it", area(shell))
        live(shell, INPUT, "pressed")
        shell.wait(130)
        shell.shot("ring-2-pressed")
        boxes = json.loads(json.loads(shell.js("JSON.stringify(boxes.answer('{\"ask\": \"boxes\"}'))")))["boxes"]
        check(len(boxes) == 2, "the field and the ring are told to whoever takes a screenshot", boxes)
        desk(shell, "Delete this profile", held=True)
        live(shell, DELETE, "hold")
        shell.wait(160)
        check(around(area(shell), DELETE), "one he has to press himself keeps its ring", area(shell))
        shell.shot("ring-3-hold")
        check(not shell.js("root.asked"), "the ring lets the pointer through")
        for state, name in (("guess", "Bluetooth"), ("pressed", "Bluetooth"), ("hold", "Delete everything on this disk and start over")):
            shell.js("root.live = " + json.dumps({"on": True, "ring": {"box": None, "name": name, "state": state}, "intro": None}))
            shell.wait(350)
            shell.shot(f"ring-4-name-{state}")
        got = json.loads(shell.js("JSON.stringify({ box: field.box, target: field.target })"))
        check(area(shell) is None and got["target"]["name"] == name and got["box"]["w"] < 720, "with no place for a ring the field names the target", got)
        shell.js("root.live = " + json.dumps({"on": True, "ring": {"box": None, "name": "", "state": "stuck"}, "intro": None}))
        shell.wait(350)
        check("undo" in shell.js("field.target.name"), "what cannot be taken back is said in the field")
        shell.shot("ring-5-stuck")
        for state, name in (("seek", "Norwegian"), ("lost", ""), ("shut", "")):
            desk(shell, "Scroll down to Norwegian", held=True)
            shell.js("root.live = " + json.dumps({"on": True, "ring": {"box": None, "name": name, "state": state}, "intro": None}))
            shell.wait(350)
            check(shell.js("field.target.name"), f"the field says what it scrolls to, and when it is not there ({state})")
            shell.shot(f"ring-5-{state}")
        desk(shell, "Open more", held=True)
        shell.js("root.live = " + json.dumps({"on": True, "ring": {"box": None, "name": "", "state": "tie", "ties": [SOUND, INPUT, DELETE]}, "intro": None}))
        shell.wait(300)
        tied = json.loads(shell.js("JSON.stringify(ring.areas())"))
        check(len(tied) == 3 and all(around({**a, "w": a["w"] - 5}, b) for a, b in zip(tied, (SOUND, INPUT, DELETE))), "three that fit get three numbers", tied)
        check(shell.js("field.target") is None, "and the field says nothing beside them")
        shell.shot("ring-6-ties")
        live(shell)
        shell.wait(500)
        check(area(shell) is None and shell.js("ring.areas().length") == 0, "the ring goes", area(shell))
        live(shell, SOUND)
        shell.wait(300)
        desk(shell, "", held=False)
        shell.wait(500)
        check(area(shell) is None, "a session that broke off leaves no ring", area(shell))
        check(not shell.warnings, "no QML warnings", sorted(set(shell.warnings)))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
