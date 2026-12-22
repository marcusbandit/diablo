"""What Diablo sees of the desk, held to the programs it runs: the picture of a turn, the pixels and words of a window,
its accessibility tree and the wish for one (tests/golden/desk-sight.json, tests/deskrig.py)."""

import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from tests.deskrig import EDITOR, Rig, held
from voice import clean, hands, reflex, surroundings, tour
from voice.modules.live import live

REGION = (0, 0, 40, 30)
FAULTS = {
    "all well": {},
    "a card in the way": {},
    "no grim": {"grim": "missing"},
    "grim fails": {"grim": "fails"},
    "grim hangs": {"grim": "hangs"},
    "no tesseract": {"tesseract": "missing"},
    "tesseract fails": {"tesseract": "fails"},
    "no compositor": {"hyprctl": "fails"},
    "no hyprctl": {"hyprctl": "missing"},
    "no session bus": {"busctl": "missing"},
    "the session bus says no": {"busctl": "fails"},
}
HEAD = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
WORDS = [("Saved", 100), ("drafts", 260), ("folder", 430)]


def grim(argv):
    args = argv[1:]
    if "-g" in args:
        wide, high = (int(n) for n in args[args.index("-g") + 1].split(" ")[1].split("x"))
    else:
        wide, high = 300, 100
    kind = args[args.index("-t") + 1] if "-t" in args else "png"
    out = io.BytesIO()
    Image.new("RGB", (wide, high), (40, 80, 120)).save(out, {"ppm": "PPM", "jpeg": "JPEG"}.get(kind, "PNG"))
    return 0, out.getvalue()


def tesseract(argv):
    if "--list-langs" in argv:
        return 0, "List of available languages (2):\ndan\neng\n"
    rows = [f"5\t1\t1\t1\t1\t{n}\t{left}\t20\t120\t24\t96\t{word}" for n, (word, left) in enumerate(WORDS, 1)]
    return 0, "\n".join([HEAD, *rows]) + "\n"


class Sight(Rig):
    def reset(self, **desk):
        super().reset(**desk)
        self.listing = False
        self.answers = {"grim": grim, "tesseract": tesseract, "busctl": self.busctl}

    def note(self, how, argv, kwargs):
        if kwargs.get("input") is not None:
            kwargs = {**kwargs, "input": f"{len(kwargs['input'])} bytes"}
        super().note(how, argv, kwargs)

    def busctl(self, argv):
        if "set-property" in argv:
            self.listing = argv[-1] == "true"
            return 0, ""
        return 0, f"b {'true' if self.listing else 'false'}\n"


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "log_error", lambda text: None)
    return Sight(monkeypatch, tmp_path)


def size(data):
    return None if data is None else list(Image.open(io.BytesIO(data)).size)


def story(rig, call):
    try:
        gave = call()
    except Exception as error:
        gave = f"{type(error).__name__}: {error}"
    return {"gave": gave, "ran": rig.ran()}


def test_what_a_look_runs(rig, monkeypatch, tmp_path):
    frame = np.zeros((30, 40, 3), np.uint8)
    monitors = [{"name": "DP-1", "focused": True, "x": 0, "y": 0, "width": 3000, "height": 1000, "scale": 1.0}]

    def listing():
        one = live.Listing(tmp_path / "listing")
        one.on()
        was = rig.listing, one.path.exists()
        one.off()
        return [*was, rig.listing, one.path.exists()]

    looks = {
        "the picture of a turn": lambda: size(surroundings.screenshot(monitors)),
        "the picture, nobody said which screen": lambda: size(surroundings.screenshot()),
        "the picture, no screens": lambda: surroundings.screenshot([]),
        "the pixels of a window": lambda: list(reflex.grab(REGION).shape),
        "the words of a frame": lambda: reflex.Tesseract().read(frame),
        "the words on screen": lambda: hands.ocr(REGION),
        "the window to point at": tour.front_window,
        "the heading to point at": tour.heading_target,
        "asking apps to list their controls": listing,
    }
    found = {}
    for fault, faults in FAULTS.items():
        for what, look in looks.items():
            rig.reset()
            rig.faults = faults
            monkeypatch.setattr(clean, "ask", lambda *a: {"boxes": [[10, 10, 20, 10]]} if fault == "a card in the way" else None)
            found[f"{what}, {fault}"] = story(rig, look)
    held("desk-sight.json", found)


def test_somebody_who_reads_along_all_day_keeps_it(rig, tmp_path):
    rig.listing = True
    one = live.Listing(tmp_path / "listing")
    one.on()
    one.off()
    assert rig.listing is True and rig.ran() == [
        "run busctl --user get-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled env=own timeout=3"]


def test_the_tree_of_a_window(rig, monkeypatch):
    asked = []
    node = SimpleNamespace(kind="button", name="Save", box=[10, 10, 80, 20], states=["enabled"], value=None, acc=None)
    monkeypatch.setattr(hands, "Tree", lambda *args, **kwargs: asked.append((args, kwargs)) or SimpleNamespace(items=[node]))
    screen = reflex.Reflex("front").tree()
    assert [(e.kind, e.text, e.box) for e in screen.elements] == [("button", "Save", [10, 10, 80, 20])]
    (client, monitors), named = asked[0]
    assert (client["address"], monitors[0]["name"], named) == (EDITOR["address"], "DP-1", {})


def test_a_field_that_has_the_focus(rig):
    tree = hands.Tree.__new__(hands.Tree)
    tree.Atspi = SimpleNamespace(StateType=SimpleNamespace(FOCUSED="focused"))
    screen = SimpleNamespace(tree=tree)
    assert reflex.Reflex.focused(screen, SimpleNamespace(get_state_set=lambda: SimpleNamespace(contains=lambda s: s == "focused"))) is True
    assert reflex.Reflex.focused(screen, SimpleNamespace(get_state_set=lambda: None)) is False
