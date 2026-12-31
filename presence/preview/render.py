#!/usr/bin/env python3
"""Renders presence/preview/Preview.qml offscreen, one PNG per scene: no compositor, no window,
nothing real read. Panel scenes get a fake ears API (scripts/fakeears.py) to talk to, and the
History scenes a fake hub (scripts/fakehub.py), the furigana scenes one that reads kanji from a
fixed word list (rubyhub.py).

    python3 presence/preview/render.py OUT_DIR [scene...]

Needs PySide6 (Qt 6) and prints every QML warning, so a broken component fails loudly.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCENES = ["orb-listening", "orb-thinking", "orb-speaking", "orb-milim-listening", "orb-milim-thinking", "orb-milim-speaking", "diablo-faces", "diablo-faces-light", "diablo-faces-asleep", "diablo-saying", "diablo-saying-light", "milim-faces", "milim-faces-light", "milim-faces-asleep", "milim-saying", "milim-saying-light", "orb-control", "orb-milim-control", "orb-trouble", "act-speaking", "act-surprised", "act-sorry", "act-delighted", "moons-0", "moons-1", "moons-3", "moons-9",
          "live-working", "live-thinking", "live-long", "live-receipt", "words-short", "words-milim", "words-long", "words-japanese", "words-japanese-final-ruby", "words-reply", "words-above", "words-tight", "panel-words", "panel-history-words", "needs-count", "needs-awake", "needs-hover", "needs-hover-flip", "card-below", "card-mail", "call-incoming", "call-incoming-number", "call-dialing", "call-active", "call-muted", "card-above", "card-right-edge",
          "two-cards", "card-diablo", "card-reminder", "card-reminder-unsent", "card-milim", "cards-switch", "card-long-reply", "card-code", "card-code-plain", "card-run", "panel-run", "panel-code", "card-captions", "card-cues", "card-cues-off", "card-cues-dropped", "card-captions-link", "panel-captions", "panel-captions-link", "panel-settings", "panel-settings-desk", "panel-own", "panel-own-desk", "panel-screen", "panel-screen-docked", "panel-screen-dragged", "panel-screen-text", "panel-screen-text-desk", "panel-screen-desk", "panel-voice-failed", "panel-hub-desk", "panel-training-desk", "panel-hub", "panel-hub-away", "panel-voice", "panel-voice-stops", "panel-teaching", "panel-voice-recordings", "panel-voice-training", "panel-voice-waiting", "panel-training", "panel-learning", "panel-now", "panel-visuals", "panel-tasks", "panel-tasks-calm", "panel-tasks-empty", "panel-list", "panel-list-desk", "panel-list-wide", "panel-list-long", "panel-history", "panel-history-cues", "panel-history-search",
          "panel-said", "panel-said-milim", "panel-said-left", "panel-said-right", "panel-said-top", "panel-said-bottom", "panel-said-small", "panel-tile-narrow", "panel-tile-half", "panel-tile-wide", "panel-tile-short", "panel-tile-figure", "panel-tile-code", "panel-tile-tasks", "panel-tile-tasks-wide", "panel-tile-history", "panel-tile-history-wide", "panel-tile-voice", "panel-tile-own", "panel-tile-screen", "panel-tile-hub", "panel-tile-settings-wide",
          "card-ruby", "card-ruby-captions", "card-ruby-practice", "card-ruby-practice-new", "card-ruby-practice-taught", "card-ruby-practice-examples", "card-ruby-practice-talking", "card-ruby-practice-unheard", "card-ruby-practice-long", "card-ruby-practice-say", "card-ruby-practice-tone", "card-ruby-practice-tone-again", "card-ruby-practice-tone-long", "card-ruby-practice-tone-sentence", "card-ruby-practice-wrap", "card-ruby-practice-wrap-pitch", "card-ruby-practice-moved-hover", "card-ruby-practice-pip-hover", "card-ruby-practice-talking-long", "card-ruby-practice-tone-play", "card-ruby-practice-kana-hover", "card-ruby-words", "card-ruby-words-milim", "panel-now-ruby", "panel-history-ruby",
          "marks-all", "marks-spotlight", "marks-steps", "diagram-early", "diagram-last", "diagram-labelled", "choices-early", "choices-all", "choices-four", "choices-hover", "choices-clicked",
          "timeline-early", "timeline-mid", "timeline-all"]
EARS = {"panel-tile-voice": "trained", "panel-tile-own": "trained", "panel-tile-screen": "trained", "panel-tile-hub": "trained", "panel-tile-settings-wide": "trained",
        "panel-settings": "trained", "panel-settings-desk": "trained", "panel-own": "trained", "panel-own-desk": "trained", "panel-training-desk": "names", "panel-voice-failed": "failed", "panel-screen": "trained", "panel-screen-docked": "trained", "panel-screen-dragged": "trained", "panel-screen-text": "trained", "panel-screen-text-desk": "trained", "panel-screen-desk": "trained", "panel-voice": "trained", "panel-voice-stops": "trained", "panel-teaching": "stops", "panel-voice-recordings": "trained", "panel-voice-training": "trained", "panel-voice-waiting": "waiting", "panel-training": "names", "panel-learning": "learning", "panel-now": "trained"}


def open_port(wanted):
    """The usual port, or any free one when something else on this machine already holds it."""
    import socket
    for port in (wanted, 0):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return probe.getsockname()[1]


PART, PARTS = (int(n) for n in os.environ.get("PRESENCE_PART", "1/1").split("/"))
PORT = open_port(18758 + 10 * (PART - 1))
HUB_PORT = open_port(18755 + 10 * (PART - 1))


def wait_for_port(port, seconds=10):
    """Until the fake ears answer, so a slow machine never shoots a panel saying they are gone."""
    import socket

    end = time.time() + seconds
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def diagram_beats(screen=(1920, 1080)):
    """The sample diagram's beats as the hub would send them, laid out for the preview's screen."""
    sys.path.insert(0, str(ROOT))
    from hub.parts.desktop import diagram, pointing

    beats, _ = diagram.plan(diagram.SAMPLE, {"x": 0, "y": 0, "w": screen[0], "h": screen[1]}, show="preview")
    return json.dumps([pointing.clean_payload(beat) for beat in beats])


def choice_beats(scene, screen=(1920, 1080)):
    """The sample question's cards as the hub would send them; choices-four adds a fourth option."""
    sys.path.insert(0, str(ROOT))
    from hub.parts.desktop import choices, pointing

    question = dict(choices.SAMPLE)
    if scene == "choices-four":
        question["options"] = question["options"] + [{"label": "Put it off a week", "description": (
            "Gives the slides more time, and the people who are away on Friday can join in person the week after")}]
        question["recommended"] = 1
    beats = choices.plan(question, {"x": 0, "y": 0, "w": screen[0], "h": screen[1]}, show="preview")
    return json.dumps([pointing.clean_payload(beat) for beat in beats])


def timeline_beats(screen=(1920, 1080)):
    """The sample timeline as the hub would send it: one beat, every piece with its own start time."""
    sys.path.insert(0, str(ROOT))
    from hub.parts.desktop import pointing, timeline

    doc = timeline.validate(timeline.SAMPLE)
    beat = timeline.plan(doc, {"x": 0, "y": 0, "w": screen[0], "h": screen[1]}, show="preview")
    return json.dumps([pointing.clean_payload(beat)])


def beats_for(scene):
    if scene.startswith("timeline"):
        return timeline_beats()
    if scene.startswith("diagram"):
        return diagram_beats()
    if scene.startswith("choices"):
        return choice_beats(scene)
    return "[]"


def heads():
    """Their drawings and the moments that wear them, as shell.qml reads them."""
    return json.dumps({who: {name: json.loads((ROOT / "assets/faces" / who / f"{name}.json").read_text()) for name in ("faces", "moments")}
                       for who in ("diablo", "milim")})


def render(scene, out):
    stage = "Faces.qml" if scene.startswith(("diablo-", "milim-")) else "Preview.qml"
    code = (
        "import sys\n"
        "from PySide6.QtGui import QGuiApplication\n"
        "from PySide6.QtQml import QQmlApplicationEngine\n"
        "app = QGuiApplication(sys.argv)\n"
        "engine = QQmlApplicationEngine()\n"
        "bad = []\n"
        f"stage_hover = {stage == 'Preview.qml'!r}\n"
        "engine.warnings.connect(lambda ws: [bad.append(w.toString()) or print('QML', w.toString(), file=sys.stderr) for w in ws])\n"
        f"engine.load({str(ROOT / 'presence/preview' / stage)!r})\n"
        "if not engine.rootObjects(): sys.exit(2)\n"
        "win = engine.rootObjects()[0]\n"
        "if stage_hover and win.property('hoverX') is not None and win.property('hoverX') >= 0:\n"
        "    from PySide6.QtCore import QPoint, QTimer\n"
        "    from PySide6.QtTest import QTest\n"
        "    at = QPoint(int(win.property('hoverX')), int(win.property('hoverY')))\n"
        "    QTimer.singleShot(max(100, int(win.property('grabAt')) - 500), lambda: (QTest.mouseMove(win, QPoint(at.x() - 4, at.y())), QTest.mouseMove(win, at)))\n"
        "code = app.exec()\n"
        "sys.exit(3 if bad else code)\n"
    )
    argv = [sys.executable, "-c", code, "--", scene, str(out), str(ROOT / "assets/faces"), f"http://127.0.0.1:{PORT}",
            f"http://127.0.0.1:{HUB_PORT}", beats_for(scene), heads()]
    # The rhi backend, or the MultiEffect that tints his face draws nothing offscreen. A machine
    # with no GPU (CI) sets PRESENCE_SOFTWARE=1: everything draws, the face just goes untinted.
    backend = "software" if os.environ.get("PRESENCE_SOFTWARE") else "rhi"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND=backend)
    return subprocess.run(argv, env=env, timeout=40).returncode


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for scene in (sys.argv[2:] or SCENES)[PART - 1::PARTS]:
        fakes = []
        if "ruby" in scene:
            fakes.append(subprocess.Popen([sys.executable, str(ROOT / "presence/preview/rubyhub.py"), str(HUB_PORT)],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            wait_for_port(HUB_PORT)
        elif scene.startswith(("panel-history", "panel-tile-history")) or scene in ("panel-tile-own", "panel-screen-docked", "panel-screen-dragged", "panel-settings", "panel-settings-desk", "panel-own", "panel-own-desk"):
            fakes.append(subprocess.Popen([sys.executable, str(ROOT / "scripts/fakehub.py"), str(HUB_PORT)],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            wait_for_port(HUB_PORT)
        if scene in EARS:
            fakes.append(subprocess.Popen([sys.executable, str(ROOT / "scripts/fakeears.py"), str(PORT), EARS[scene]],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            wait_for_port(PORT)
        try:
            path = out / f"{scene}.png"
            code = render(scene, path)
        finally:
            for fake in fakes:
                fake.terminate()
                fake.wait()
        ok = code == 0 and path.exists()
        failed += not ok
        print(("ok   " if ok else f"FAIL (exit {code}) ") + str(path), flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
