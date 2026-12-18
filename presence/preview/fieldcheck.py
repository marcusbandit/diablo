#!/usr/bin/env python3
"""Runs the real shell.qml offscreen (shellcheck.py's rig) while he works the computer by voice: the input field in
place of the orb, and the cards at the cursor. `python3 presence/preview/fieldcheck.py [OUT_DIR]` saves pictures."""

import json
import sys
import tempfile
import time
from pathlib import Path

from shellcheck import FAILED, HEIGHT, WIDTH, Shell, build, check



def desk(shell, line=None, state="live", persona="diablo", held=False, until=None, since=None, **more):
    now = time.time()
    body = {"held": held, "until": now + 60 if until is None else until, "since": now - 5 if since is None else since, "at": now, "persona": persona,
            "line": {"id": "l1", "text": line, "state": state, "at": now} if line else None, **more}
    shell.js(f"root.desk = {json.dumps(body)}")


def field(shell):
    return json.loads(shell.js("JSON.stringify({ box: field.box, shown: field.shown, said: field.said, tone: field.tone, dot: `${field.own}` })"))


SHOWN = """(function walk(it, out) {
    if (!it || it.visible === false || it.opacity <= 0.01)
        return out;
    if (typeof it.text === "string" && it.text !== "")
        out.push(it.text);
    for (const child of it.children || [])
        walk(child, out);
    return out;
})(field, [])"""


def shown_text(shell):
    """Every piece of text the field draws right now."""
    return " | ".join(json.loads(shell.js(f"JSON.stringify({SHOWN})")))


def none_of(shell, words):
    seen = shown_text(shell).lower()
    return not any(w.lower() in seen for w in words if len(w) > 3)


def faces(shell):
    return shell.js("group.opacity > 0.01 || status.doing !== ''")


def card_ids(shell):
    return [b["id"] for b in shell.bubbles()]


def point(shell, x, y):
    """The cursor moved, as Hyprland tells it, without the anchor being pushed by the test."""
    shell.js(f"root.moveCursor(Qt.point({x}, {y}))")


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        rig = Path(tmp)
        build(rig)
        shell = Shell(rig, out)
        point(shell, 420, 560)
        shell.ears("listening")
        shell.words("Diablo, what time is it?", "w0")
        shell.reply("old", "diablo", "Ten to three, sir.")
        shell.wait(700)
        shell.shot("field-0-before")
        check(faces(shell) and card_ids(shell) == ["words-w0", "old"] and not field(shell)["shown"], "a plain conversation keeps the orb and its cards", card_ids(shell))

        shell.cards([])
        desk(shell, "Open the settings")
        shell.wait(700)
        got = field(shell)
        check(not faces(shell) and not card_ids(shell), "working by voice takes the orb, his words and the cards away", card_ids(shell))
        check(got["shown"] and got["said"] == "Listening" and got["dot"] == "#a58bf5", "the field says a status in Diablo's colour", got)
        check(none_of(shell, ["Open the settings"]), "and never his words", shown_text(shell))
        check(abs(got["box"]["x"] + got["box"]["w"] / 2 - WIDTH / 2) <= 1 and got["box"]["y"] == 18, "it sits at the top middle", got["box"])
        shell.shot("field-1-words")
        desk(shell, "Open the sound settings and turn the microphone down a little", persona="milim")
        shell.wait(400)
        check(field(shell)["dot"] == "#f07fae" and none_of(shell, ["sound settings", "microphone"]), "Milim has her colour, and his words stay off the field", field(shell))
        shell.shot("field-2-corrected")
        desk(shell, "設定を開いて、サウンドのページに行ってください", persona="milim")
        shell.wait(400)
        shell.shot("field-3-japanese")
        desk(shell, " ".join(["then scroll down until you see the part about the keyboard layout and click the second one from the top"] * 3))
        shell.wait(400)
        long = field(shell)["box"]
        check(long["h"] == 44 and long["w"] <= 300, "a long line he says leaves the field one short row", long)
        shell.shot("field-4-long")

        shell.ears("thinking")
        desk(shell, "Open the sound settings", state="said")
        shell.wait(400)
        check(not faces(shell) and field(shell)["said"] == "Working on it" and none_of(shell, ["sound settings"]), "while it is worked on the field says so, without his line", field(shell))
        shell.shot("field-5-working")
        desk(shell, "Open the sound settings", state="done")
        shell.wait(2000)
        check(field(shell)["shown"], "done, the field waits", field(shell))
        shell.ears("listening")
        shell.wait(300)
        shell.shot("field-6-waiting")

        for name, at in (("middle", (700, 420)), ("right", (WIDTH - 30, 300)), ("bottom", (500, HEIGHT - 12)), ("corner", (WIDTH - 6, HEIGHT - 6)), ("top", (12, 6))):
            shell.cards([])
            shell.wait(500)
            point(shell, *at)
            shell.reply(f"a-{name}", "diablo", "The second switch turns on dark mode for every app, sir. The first one only covers the browser.")
            shell.wait(700)
            found = shell.bubbles()
            check([b["id"] for b in found] == [f"a-{name}"], f"an answer comes up with the cursor {name}", found)
            box = found[0]
            check(box["x"] >= 12 and box["y"] >= 12 and box["x"] + box["w"] <= WIDTH - 12 and box["y"] + box["h"] <= HEIGHT - 12, f"whole on the screen, {name}", box)
            check(not (box["x"] <= at[0] <= box["x"] + box["w"] and box["y"] <= at[1] <= box["y"] + box["h"]), f"clear of the cursor, {name}", box)
            point(shell, 200, 800)
            shell.wait(300)
            check(shell.bubbles()[0]["x"] == box["x"] and shell.bubbles()[0]["y"] == box["y"], f"it stays there when the cursor goes on, {name}", shell.bubbles())
            shell.shot(f"field-7-answer-{name}")
        check(not shell.js("root.asked"), "an answer lets the pointer through")
        boxes = json.loads(json.loads(shell.js("JSON.stringify(boxes.answer('{\"ask\": \"boxes\"}'))")))["boxes"]
        check(len(boxes) == 2, "the field and the card are told to whoever takes a screenshot", boxes)

        shell.cards([])
        shell.wait(700)
        check(not card_ids(shell) and not faces(shell), "the card goes by itself", card_ids(shell))
        point(shell, 900, 300)
        need = {"needs": [{"id": "q7", "kind": "question", "title": "Send the mail?", "text": "To Alex Example, about Friday.", "since": time.time(), "choices": ["Send it", "Leave it"]}]}
        shell.js(f"root.hubLine({json.dumps(json.dumps(need))})")
        shell.wait(700)
        shell.shot("field-8-question")
        point(shell, 200, 800)
        before = shell.bubbles()
        shell.reply("later", "diablo", "That page has three more switches, sir.")
        shell.wait(12000)
        shell.cards([])
        shell.wait(600)
        check(card_ids(shell) == ["need-q7"] and shell.bubbles()[0]["x"] == before[0]["x"], "a question stays where it was shown until he answers", shell.bubbles())
        check(shell.js("root.asked"), "a question takes the pointer")
        shell.js("boxes.answer('{\"pass\": 300}')")
        check(shell.js("boxes.passing"), "except while a click of ours is on its way")
        shell.wait(500)
        check(not shell.js("boxes.passing"), "and for that long only")
        shell.js(f"root.hubLine({json.dumps(json.dumps({'needs': []}))})")
        shell.wait(600)
        check(not card_ids(shell), "answered, it goes", card_ids(shell))

        shell.ears("asleep")
        desk(shell, until=time.time() - 1)
        shell.wait(900)
        check(not field(shell)["shown"] and not shell.js("root.up"), "the mode ends by itself and nothing is left on the screen", field(shell))
        shell.ears("listening")
        shell.words("Diablo, how was your day?", "w9")
        shell.wait(700)
        check(faces(shell) and card_ids(shell) == ["words-w9"], "the next plain line has the orb again", card_ids(shell))
        check(not shell.warnings, "no QML warnings", sorted(set(shell.warnings)))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
