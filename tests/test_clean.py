import io
import json
import socket
import threading

import pytest
from PIL import Image

from voice import clean

MONITOR = {"name": "A", "x": 100, "y": 50, "width": 400, "height": 200, "scale": 1, "focused": True, "activeWorkspace": {"name": "1"}, "specialWorkspace": {"name": ""}}
RED, GREEN, BLUE, CARD = (200, 0, 0), (0, 200, 0), (0, 0, 200), (250, 250, 250)


def window(sid, at, size, floating=False, focus=0, **more):
    return {"stableId": sid, "address": sid, "at": list(at), "size": list(size), "floating": floating, "focusHistoryID": focus, "mapped": True,
            "hidden": False, "fullscreen": 0, "workspace": {"name": "1"}, **more}


def ppm(image):
    return clean.encode(image, "ppm")


class Screen:
    """A pretend screen: windows in plain colours, and a card of ours over them."""

    def __init__(self, monkeypatch, windows, card, colours):
        self.windows, self.card, self.colours, self.calls, self.locked = windows, card, colours, [], False
        monkeypatch.setattr(clean, "_hypr", lambda what: {"monitors": [MONITOR], "locked": {"locked": self.locked}}.get(what, self.windows))

    def grim(self, cmd):
        self.calls.append(cmd)
        if "-T" in cmd:
            sid = cmd[cmd.index("-T") + 1]
            w = next(w for w in self.windows if w["stableId"] == sid)
            return clean.Done(ppm(Image.new("RGB", tuple(w["size"]), self.colours[sid])))
        region = clean.Asked(cmd[1:]).region([MONITOR])
        image = Image.new("RGB", region[2:], (9, 9, 9))
        for w in clean.beneath(self.windows, [MONITOR]):
            image.paste(self.colours[w["stableId"]], (w["at"][0] - region[0], w["at"][1] - region[1], w["at"][0] + w["size"][0] - region[0], w["at"][1] + w["size"][1] - region[1]))
        if self.card:
            x, y, w, h = self.card
            image.paste(CARD, (x - region[0], y - region[1], x + w - region[0], y + h - region[1]))
        return clean.Done(clean.encode(image, "ppm" if "ppm" in cmd else "png"))

    def find(self):
        x, y, w, h = self.card
        return [(x - clean.PAD, y - clean.PAD, w + 2 * clean.PAD, h + 2 * clean.PAD)]


def picture(done):
    return Image.open(io.BytesIO(done.stdout)).convert("RGB")


def test_the_card_is_painted_over_with_the_windows_beneath(monkeypatch):
    screen = Screen(monkeypatch, [window("t", (100, 50), (200, 200)), window("u", (300, 50), (200, 200)), window("f", (260, 100), (80, 60), floating=True)],
                    (250, 90, 100, 80), {"t": RED, "u": GREEN, "f": BLUE})
    got = picture(clean.grim(["-g", "100,50 400x200", "-t", "ppm", "-"], run=screen.grim, find=screen.find))
    assert got.size == (400, 200)
    assert CARD not in {c for _, c in got.getcolors()}
    assert got.getpixel((150, 60)) == RED and got.getpixel((240, 45)) == GREEN and got.getpixel((200, 80)) == BLUE


def test_bare_wallpaper_under_a_card_takes_the_colour_around_it(monkeypatch):
    screen = Screen(monkeypatch, [], (250, 90, 100, 80), {})
    got = picture(clean.grim(["-o", "A", "-"], run=screen.grim, find=screen.find))
    assert got.getcolors() == [(400 * 200, (9, 9, 9))]


def test_the_top_window_wins(monkeypatch):
    windows = [window("old", (100, 50), (300, 200), floating=True, focus=3), window("new", (150, 50), (300, 200), floating=True, focus=0), window("hid", (100, 50), (400, 200), hidden=True)]
    assert [w["stableId"] for w in clean.beneath(windows, [MONITOR])] == ["old", "new"]
    full = window("full", (100, 50), (400, 200), fullscreen=2, focus=5)
    assert clean.beneath([full, *windows], [MONITOR])[-1]["stableId"] == "full"
    away = window("away", (100, 50), (400, 200), workspace={"name": "2"})
    assert clean.beneath([away], [MONITOR]) == []


def test_with_nothing_of_ours_in_the_way_grim_runs_as_asked(monkeypatch):
    screen = Screen(monkeypatch, [], None, {})
    clean.grim(["-g", "100,50 40x20", "-t", "ppm", "-"], run=screen.grim, find=lambda: [])
    clean.grim(["-g", "100,50 40x20", "-t", "ppm", "-"], run=screen.grim, find=lambda: [(400, 200, 50, 50)])
    assert [c[1:] for c in screen.calls] == [["-g", "100,50 40x20", "-t", "ppm", "-"]] * 2


def test_a_card_that_comes_up_during_the_capture_is_taken_out_too(monkeypatch):
    screen = Screen(monkeypatch, [window("t", (100, 50), (400, 200))], (250, 90, 100, 80), {"t": RED})
    seen = iter([[]])
    got = picture(clean.grim(["-g", "100,50 400x200", "-t", "ppm", "-"], run=screen.grim, find=lambda: next(seen, screen.find())))
    assert {c for _, c in got.getcolors()} == {RED}


def test_a_scaled_capture_is_mended_at_its_own_size(monkeypatch):
    screen = Screen(monkeypatch, [window("t", (100, 50), (400, 200))], (250, 90, 100, 80), {"t": RED})

    def half(cmd):
        done = screen.grim(cmd)
        if "-T" in cmd:
            return done
        image = picture(done)
        return clean.Done(ppm(image.resize((200, 100))))

    got = clean.grim(["-o", "A", "-s", "0.5", "-t", "jpeg", "-q", "90", "-"], run=half, find=screen.find)
    assert got.stdout[:2] == b"\xff\xd8"
    r, g, b = picture(got).getpixel((100, 50))
    assert picture(got).size == (200, 100) and r > 180 and g < 20 and b < 20


def test_it_writes_the_file_it_was_asked_for(monkeypatch, tmp_path):
    screen = Screen(monkeypatch, [window("t", (100, 50), (400, 200))], (250, 90, 100, 80), {"t": RED})
    done = clean.grim([str(tmp_path / "a.png")], run=screen.grim, find=screen.find)
    assert done.returncode == 0 and Image.open(tmp_path / "a.png").size == (400, 200)
    assert clean.grim([str(tmp_path / "no" / "a.png")], run=screen.grim, find=screen.find).returncode == 1


@pytest.mark.parametrize("args", [["-T", "12", "a.png"], ["-g", "-", "a.png"], ["-h"], ["-t", "webp", "a"], ["-twebp", "a"], ["-z"], ["a", "b"]])
def test_what_it_does_not_know_goes_to_grim_untouched(monkeypatch, args):
    screen = Screen(monkeypatch, [], (250, 90, 100, 80), {})
    calls = []
    clean.grim(args, run=lambda cmd: calls.append(cmd) or clean.Done(), find=screen.find)
    assert calls == [[clean.REAL, *args]]


@pytest.mark.parametrize("args", [["-c", "-tppm", "-"], ["-", "-cg", "100,50 400x200", "-t", "ppm"]])
def test_the_pointer_and_joined_options_are_mended_too(monkeypatch, args):
    screen = Screen(monkeypatch, [window("t", (100, 50), (400, 200))], (250, 90, 100, 80), {"t": RED})
    assert CARD not in {c for _, c in picture(clean.grim(args, run=screen.grim, find=screen.find)).getcolors()}
    assert "-c" in screen.calls[0]


@pytest.mark.parametrize("when", ["before", "during"])
def test_a_locked_screen_never_shows_the_windows_behind_the_lock(monkeypatch, when):
    screen = Screen(monkeypatch, [window("t", (100, 50), (400, 200))], (250, 90, 100, 80), {"t": RED})
    screen.locked = when == "before"

    def run(cmd):
        screen.locked = True
        return screen.grim(cmd)
    args = ["-t", "ppm", "-"]
    done = clean.grim(args, run=run, find=screen.find)
    assert screen.calls[-1] == [clean.REAL, *args] and done.stdout == screen.grim([clean.REAL, *args]).stdout


def test_grim_is_found_past_our_own_wrapper(monkeypatch, tmp_path):
    for name, start in (("ours", "#!/bin/sh\n"), ("theirs", "\x7fELF")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "grim").write_text(start)
        (tmp_path / name / "grim").chmod(0o755)
    monkeypatch.delenv("DIABLO_GRIM", raising=False)
    monkeypatch.setenv("PATH", f"{tmp_path / 'ours'}:{tmp_path / 'theirs'}")
    assert clean.real() == str(tmp_path / "theirs" / "grim")


def test_presence_is_asked_over_its_socket(tmp_path):
    path = tmp_path / "p.sock"
    heard = []
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        server.listen()

        def serve():
            for _ in range(2):
                link, _ = server.accept()
                heard.append(json.loads(link.recv(1000)))
                link.sendall(json.dumps({"boxes": [[10, 20, 30, 40], [0, 0, 0, 5], ["x"]]}).encode() + b"\n")
                link.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        assert clean.ask({"ask": "boxes"}, path)["boxes"][0] == [10, 20, 30, 40]
        assert clean.ask({"pass": 100}, path)
        thread.join(2)
    assert heard == [{"ask": "boxes"}, {"pass": 100}]


def test_no_presence_no_boxes():
    assert clean.boxes() == []
    clean.let_through()


def test_a_box_is_taken_with_room_for_its_shadow(monkeypatch):
    monkeypatch.setattr(clean, "ask", lambda message: {"boxes": [[100, 100, 10, 10], [0, 0, 0, 5], ["x"]]})
    assert clean.boxes() == [(100 - clean.PAD, 100 - clean.PAD, 10 + 2 * clean.PAD, 10 + 2 * clean.PAD)]
