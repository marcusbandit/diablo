#!/usr/bin/env python3
"""Runs the real shell.qml offscreen (shellcheck.py's rig) through a live session: the ring on an invented settings
window, the introduction, the status, answers and failures in the field. `python3 presence/preview/ringcheck.py [OUT_DIR]` saves pictures."""

import json
import sys
import tempfile
from pathlib import Path

import time

from fieldcheck import desk, field, none_of, shown_text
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


def live(shell, box=None, state="guess", intro=None, on=True, **more):
    shell.js("root.live = " + json.dumps({"on": on, "ring": {"box": box, "state": state} if box else None, "intro": intro, **more}))


def ring(shell, state, name="", ties=None, **more):
    shell.js("root.live = " + json.dumps({"on": True, "ring": {"box": None, "name": name, "state": state, **({"ties": ties} if ties else {})}, "intro": None, **more}))


def areas(shell):
    return json.loads(shell.js("JSON.stringify(field.areas())"))


def area(shell):
    return json.loads(shell.js("JSON.stringify(ring.area)"))


def around(got, box):
    return got and got["x"] < box[0] and got["y"] < box[1] and got["x"] + got["w"] > box[0] + box[2] and got["y"] + got["h"] > box[1] + box[3] and got["w"] < box[2] + 34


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
        said = "Open the sound settings and go to input"
        for persona in ("diablo", "milim"):
            desk(shell, said, held=True, live_mode=True, persona=persona)
            for step in ("press", "scroll", "type", "back", "stop"):
                live(shell, intro=step)
                shell.wait(500)
                got = json.loads(shell.js("JSON.stringify({ intro: field.intro, said: field.said })"))
                check(got["intro"] and got["intro"]["step"] == step and len(areas(shell)) == 2, f"live mode shows the introduction's {step} step in a card of its own ({persona})", got)
                check(none_of(shell, [said]), "and none of his words", shown_text(shell))
                if persona == "diablo" or step == "press":
                    shell.shot(f"live-0-intro-{step}-{persona}")
        live(shell)
        shell.wait(400)
        check(len(areas(shell)) == 1, "the introduction goes when it is done", areas(shell))
        check(area(shell) is None, "no ring before he says something", area(shell))

        desk(shell, held=True, live_mode=True)
        shell.wait(300)
        check(field(shell)["said"] == "Listening" and field(shell)["tone"] == "listen", "live mode at rest listens", field(shell))
        shell.shot("live-1-listening")
        desk(shell, said, held=True, live_mode=True, hearing=True)
        shell.wait(300)
        check(field(shell)["tone"] == "hear" and none_of(shell, [said]), "hearing him shows it, never his words", shown_text(shell))
        shell.shot("live-2-hearing")
        desk(shell, held=True, live_mode=True, muted=True)
        shell.wait(300)
        check(field(shell)["said"] == "Muted", "muted says so", field(shell))
        shell.shot("live-3-muted")

        desk(shell, said, held=True, live_mode=True)
        live(shell, SOUND)
        shell.wait(300)
        check(around(area(shell), SOUND), "the ring is around the control, not over the app", area(shell))
        check(field(shell)["said"] == "Working on it", "the field says it works on it", field(shell))
        shell.shot("live-4-guess")
        live(shell, INPUT)
        shell.wait(50)
        passing = area(shell)
        check(SOUND[0] < passing["x"] < INPUT[0], "it slides to the next guess", passing)
        shell.wait(300)
        check(around(area(shell), INPUT), "and lands on it", area(shell))
        live(shell, INPUT, "pressed", queued=2)
        shell.wait(130)
        check(field(shell)["said"] == "Done", "a press says done", field(shell))
        shell.shot("live-5-pressed")
        boxes = json.loads(json.loads(shell.js("JSON.stringify(boxes.answer('{\"ask\": \"boxes\"}'))")))["boxes"]
        check(len(boxes) == 2, "the field and the ring are told to whoever takes a screenshot", boxes)
        desk(shell, "Delete this profile", held=True, live_mode=True)
        live(shell, DELETE, "hold")
        shell.wait(300)
        check(around(area(shell), DELETE), "one he has to press himself keeps its ring", area(shell))
        yes = json.loads(shell.js("JSON.stringify(ring.areas())"))
        check(len(yes) == 2 and shell.js("field.said") == "Waiting for a yes", "and a yes chip on it, and the field waits for a yes", yes)
        shell.shot("live-6-hold")
        check(not shell.js("root.asked"), "the ring lets the pointer through")
        desk(shell, "Open more", held=True, live_mode=True)
        ring(shell, "tie", ties=[SOUND, INPUT, DELETE])
        shell.wait(300)
        tied = json.loads(shell.js("JSON.stringify(ring.areas())"))
        check(len(tied) == 3 and all(around({**a, "w": a["w"] - 8}, b) for a, b in zip(tied, (SOUND, INPUT, DELETE))), "three that fit get three numbers", tied)
        check(shell.js("field.target") is None and shell.js("field.said") == "Say a number", "and the field asks for one", shell.js("field.said"))
        shell.shot("live-7-ties")

        for state, name in (("guess", "Bluetooth"), ("pressed", "Bluetooth"), ("hold", "Send message")):
            ring(shell, state, name)
            shell.wait(350)
            shell.shot(f"live-8-name-{state}")
        got = json.loads(shell.js("JSON.stringify({ box: field.box, target: field.target })"))
        check(area(shell) is None and got["target"]["name"] == "Send message", "with no place for a ring the field names the control on screen", got)
        desk(shell, "Scroll down to the Norwegian keyboard layout", held=True, live_mode=True)
        for state, name in (("seek", "Norwegian keyboard layout"), ("notice", "Rule: when I clap go fullscreen"), ("failed", "the page did not change after pressing Norwegian"), ("stuck", ""), ("lost", ""), ("shut", "")):
            ring(shell, state, name)
            shell.wait(350)
            check(shell.js("field.target") is None and none_of(shell, ["Norwegian", "clap", "fullscreen", "did not change"]), f"{state} is a short status that quotes nobody", shown_text(shell))
            shell.shot(f"live-9-{state}")
        check(field(shell)["tone"] == "fail", "a failure looks like one", field(shell))

        live(shell)
        for persona in ("diablo", "milim"):
            desk(shell, "What is the weather like?", held=True, live_mode=True, persona=persona,
                 message={"text": "Fourteen degrees and dry until the evening, then light rain from about eight.", "at": time.time()})
            shell.wait(400)
            check(len(areas(shell)) == 2 and "Fourteen degrees" in shown_text(shell) and shell.js("field.said") == "Listening", f"an answer is a card under the field, not in it ({persona})", shown_text(shell))
            shell.shot(f"live-10-answer-{persona}")
        desk(shell, held=True, live_mode=True, message={"text": "Fourteen degrees and dry.", "at": time.time() - 30})
        shell.wait(500)
        check(len(areas(shell)) == 1, "and it goes once read", areas(shell))

        desk(shell, "Open the sound settings", held=False, persona="milim")
        live(shell, SOUND)
        shell.wait(400)
        check(around(area(shell), SOUND) and none_of(shell, ["sound settings"]), "a session for a woken turn gets its ring too, without his words", area(shell))
        shell.shot("live-11-woken-guess")
        live(shell, DELETE, "hold")
        shell.wait(300)
        shell.shot("live-11-woken-hold")
        ring(shell, "failed", "no such button")
        shell.wait(300)
        check(shell.js("field.said") == "Couldn't do that", "and its failures show", shell.js("field.said"))
        shell.shot("live-11-woken-failed")
        live(shell, SOUND, pid=4242)
        shell.wait(300)
        shell.js("root.liveAlive = false")
        shell.wait(400)
        check(area(shell) is None and shell.js("field.said") != "Working on it", "a session whose process is gone leaves no ring", area(shell))
        shell.js("root.liveAlive = true")
        live(shell, SOUND)
        shell.wait(300)
        shell.ears("asleep")
        desk(shell, "", held=False, until=time.time() - 1)
        shell.wait(800)
        check(area(shell) is None, "a session that broke off leaves no ring", area(shell))
        check(not shell.warnings, "no QML warnings", sorted(set(shell.warnings)))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
