"""The desk's modules: found by looking, on when nothing is missing and he has not switched them off."""

import io
import json
import shutil
import subprocess
import sys
import textwrap
import types
from pathlib import Path

import pytest

from voice import hands, modules, need, platform
from voice.config import DEFAULTS

REAL_MODULES = True
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """states() on a desk with these seams, gvoice set up, and these switches."""
    token = tmp_path / "token"
    token.write_text("x")

    def states(seams=("windows", "input"), **switches):
        monkeypatch.setattr(platform, "standing", lambda: types.SimpleNamespace(capabilities=lambda: set(seams)))
        return modules.states({**DEFAULTS, "gvoice_token_path": str(token), "modules": switches})

    return states


def test_every_module_says_what_it_is():
    for mid, manifest in modules.found().items():
        assert manifest.ID == mid and manifest.TITLE and isinstance(manifest.NEEDS, tuple)
        assert all(need.says(one) for one in manifest.NEEDS), mid
    assert {"live", "hands", "dictation", "nearmiss"} <= set(modules.found())


FOLDERS = ("accent", "camera", "guard", "people", "presence", "pushup", "room", "vision")
IN_THE_EARS = ("voice/modules/dictation", "voice/modules/live", "voice/modules/nearmiss")


def test_a_folder_brings_its_module_and_its_services():
    from deploy import services

    assert {path.parent.name for path in ROOT.glob("*/desk.py")} == set(FOLDERS) <= set(modules.found())
    assert modules.units("people") == ("diablo-people-scan",) and modules.units("pushup") == ("pushup",)
    assert {"diablo-camera", "diablo-vision", "diablo-accent", "diablo-presence", "diablo-ears"} <= {one.name for one in services.every()}


@pytest.fixture(scope="module")
def checkout(tmp_path_factory):
    where = tmp_path_factory.mktemp("checkout")
    for name in ("deploy", "hub", "voice", *FOLDERS):
        shutil.copytree(ROOT / name, where / name, ignore=shutil.ignore_patterns("__pycache__", "node_modules", "*.png", "*.ttf", "*.onnx"))
    return where


WITHOUT = """
    import json
    from deploy import services
    from deploy.setup import steps, wizard
    from voice import ears, modules, presence, snapshot, tour
    from types import SimpleNamespace
    ctx = SimpleNamespace(voice_settings=lambda: {})
    print(json.dumps({"modules": sorted(modules.found()), "on": sorted(mid for mid in modules.found() if modules.on(mid)),
                      "units": sorted(services.units()), "offered": sorted(mid for mid in modules.found() if steps.offers(ctx, mid)),
                      "line": ears.modules.line("pause"), "card": bool(presence.show("Hello"))}))
"""


@pytest.mark.parametrize("folder", (*FOLDERS, *IN_THE_EARS))
def test_any_folder_can_go(checkout, tmp_path, folder):
    gone = Path(folder).name
    away = tmp_path / gone
    shutil.move(checkout / folder, away)
    try:
        ran = python(tmp_path, "", WITHOUT, checkout)
    finally:
        shutil.move(away, checkout / folder)
    assert "Traceback" not in ran.stderr, ran.stderr
    found = json.loads(ran.stdout.strip().splitlines()[-1])
    assert set(modules.found()) - set(found["modules"]) == {gone} and gone not in found["offered"]
    assert {"diablo-ears.service", "diablo-pool.service"} <= set(found["units"])
    assert not {f"{name}.service" for name in modules.units(gone)} & set(found["units"])
    assert found["line"] is None and found["card"]


def test_a_new_folder_is_all_it_takes(checkout, tmp_path):
    made = checkout / "kettle"
    made.mkdir()
    (made / "desk.py").write_text('ID = "kettle"\nTITLE = "Kettle"\nNEEDS = ()\nUNITS = ("kettle",)\n')
    broken = checkout / "teapot"
    broken.mkdir()
    (broken / "desk.py").write_text("import no_such_module\n")
    half = checkout / "saucer"
    half.mkdir()
    (half / "desk.py").write_text('ID = "saucer"\n')
    try:
        ran = python(tmp_path, "", WITHOUT, checkout)
    finally:
        shutil.rmtree(made)
        shutil.rmtree(broken)
        shutil.rmtree(half)
    found = json.loads(ran.stdout.strip().splitlines()[-1])
    assert "kettle" in found["on"] and not {"teapot", "saucer"} & set(found["modules"]) and "live" in found["modules"]


def test_the_null_overlay_keeps_no_cards(monkeypatch, tmp_path):
    from voice import presence

    monkeypatch.setattr(presence, "STATE_DIR", tmp_path)
    monkeypatch.setattr(presence, "FILE", tmp_path / "presence.json")
    monkeypatch.setattr(modules, "on", lambda mid: mid != "presence")
    assert presence.show("Hello") and not presence.FILE.exists()
    monkeypatch.setattr(modules, "on", lambda mid: True)
    assert presence.show("Hello") and presence.FILE.exists()


def test_the_card_takes_a_line_only_while_push_ups_are_on(monkeypatch):
    from voice import workcard

    monkeypatch.setattr(workcard, "handle", lambda text: ("Paused.", {"cmd": text}))
    monkeypatch.setattr(modules, "on", lambda mid: mid == "pushup")
    assert modules.line("pause") == ("Paused.", {"cmd": "pause"})
    monkeypatch.setattr(modules, "on", lambda mid: mid != "pushup")
    assert modules.line("pause") is None


def test_a_full_desk_has_the_ears_modules_on(desk):
    found = desk()
    assert all(found[mid]["on"] for mid in ("live", "hands", "dictation", "nearmiss")), found


@pytest.mark.parametrize("word", [False, "off", "no", 0])
def test_a_switch_turns_one_off_and_what_needs_it(desk, word):
    found = desk(hands=word)
    assert not found["hands"]["enabled"] and not found["hands"]["on"]
    assert found["live"]["enabled"] and not found["live"]["on"]
    assert [one["needs"] for one in found["live"]["needs"] if not one["met"]] == ["the hands on"]
    assert found["nearmiss"]["on"]


def test_a_box_without_a_compositor_has_no_speech_control(desk):
    found = desk(seams=())
    assert not found["live"]["on"] and not found["hands"]["on"] and found["nearmiss"]["on"]


def test_the_needs(monkeypatch):
    monkeypatch.setenv("HOME", "/nonexistent")
    cfg = {"home_place": "Example Street 12", "a_path": "/"}
    ask = lambda one: need.met(one, cfg, lambda mid: mid == "there")
    assert ask(need.program("sh")) and not ask(need.program("no-such-program"))
    assert ask(need.config("home_place")) and not ask(need.config("home_name"))
    assert ask(need.file("a_path")) and not ask(need.file("~/nowhere"))
    assert ask(need.module("there")) and not ask(need.module("gone"))
    assert ask(need.check("yes", lambda: True, "")) and not ask(need.check("fails", lambda: 1 / 0, ""))
    assert not ask(need.env("DIABLO_NO_SUCH_KEY"))


def test_start_and_stop_twice(monkeypatch, tmp_path):
    from voice.modules.dictation import watch as dictationwatch
    from voice.modules import dictation

    made = []

    class Watch:
        def __init__(self, cfg):
            made.append(self)
            self.stops = 0

        def stop(self):
            self.stops += 1

    monkeypatch.setattr(dictationwatch, "DictationWatch", Watch)
    monkeypatch.setattr(modules, "on", lambda mid: mid == "dictation")
    first, second = modules.start({}), modules.start({})
    assert first["dictation"] is second["dictation"] is made[0] and len(made) == 1
    modules.stop()
    modules.stop()
    assert made[0].stops == 1 and not dictation._running


def test_the_watch_ends_when_stopped(monkeypatch):
    from voice.modules.dictation import watch as dictationwatch

    monkeypatch.setattr(dictationwatch.stt, "dictation_status", lambda cfg: {"phase": "typing"})
    watch = dictationwatch.DictationWatch({}, poll=0.01)
    for _ in range(500):
        if watch.busy():
            break
        watch.stopped.wait(0.01)
    assert watch.busy()
    watch.stop()
    assert watch.stopped.is_set()


def test_a_module_that_fails_leaves_the_rest_alone(monkeypatch):
    broken = types.SimpleNamespace(ID="broken", TITLE="A", NEEDS=(), start=lambda ctx: 1 / 0)
    works = types.SimpleNamespace(ID="works", TITLE="B", NEEDS=(), start=lambda ctx: ctx.cfg["n"])
    monkeypatch.setattr(modules, "found", lambda: {"broken": broken, "works": works})
    monkeypatch.setattr(modules, "on", lambda mid: True)
    assert modules.start({"n": 3}) == {"works": 3}


def python(tmp_path, config, code, folder=ROOT):
    """A fresh python in folder that ran code, with config as its config.toml."""
    pytest.importorskip("httpx")
    (tmp_path / ".config/diablo").mkdir(parents=True)
    (tmp_path / ".config/diablo/config.toml").write_text(config)
    ran = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], cwd=folder, capture_output=True, text=True, timeout=120,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "DIABLO_LOCAL_ENV": "/nonexistent",
                              "HYPRLAND_INSTANCE_SIGNATURE": "x"})
    if ran.returncode and "ModuleNotFoundError" in ran.stderr:
        pytest.skip(ran.stderr.strip().splitlines()[-1])
    assert ran.returncode == 0, ran.stderr
    return ran


def ears_with(tmp_path, config, code):
    return python(tmp_path, config, code).stdout.split()


ASK = """
    import sys, threading
    from voice import ears, modules
    ears.modules.start({"gvoice_token_path": "/nonexistent"})
    ears.early_local("speech control", named=True)
    print(ears.request_live_mode(True))
    print(*sorted(name.rpartition(".")[2] for name in sys.modules if name.startswith("voice.modules.") and name.count(".") > 2))
    print(*[t.name for t in threading.enumerate() if t.name == "dictation-watch"])
"""


def test_a_module_that_is_off_is_not_imported_and_starts_no_thread(tmp_path):
    off = "[modules]\nlive = false\nnearmiss = false\ndictation = false\n"
    assert ears_with(tmp_path, off, ASK) == ["False"]


def test_speech_control_that_is_on_loads_when_it_is_asked_for(tmp_path):
    said = ears_with(tmp_path, 'platform = "linux_hyprland"\n', ASK)
    assert said[0] == "True" and "livedesk" in said and "nearmiss" not in said


def test_hands_that_are_off_refuse(monkeypatch):
    monkeypatch.setattr(modules, "switched_off", lambda mid: mid == "hands")
    monkeypatch.setattr(hands, "prepare_env", lambda *a: pytest.fail("the hands went on"))
    with pytest.raises(hands.HandsError, match="switched off"):
        hands.run(["front"])


def test_near_misses_that_are_off_are_not_offered(monkeypatch):
    from voice import ears, ears_api

    monkeypatch.setattr(modules, "on", lambda mid: False)
    code, found = ears_api.Controller.review(object(), {"action": "next"})
    assert code == 409 and "switched off" in found["why"]
    silent = ears.NoMisses()
    assert [silent.drop(), silent.feed(1, 2, 3, 4), silent.refused(1, 2, 3, 4), silent.flush(woke=True)] == [None] * 4


def test_setup_lists_the_desk_below_the_hub(monkeypatch, tmp_path):
    from deploy.setup import wizard
    from deploy.setup.ui import Console

    def listed(role):
        out = io.StringIO()
        ctx = types.SimpleNamespace(ui=Console(out=out, inp=io.StringIO(), answers={}, color=False), api=lambda *a: None,
                                    plays=lambda *roles: role in roles,
                                    voice_settings=lambda: {"modules": {"nearmiss": False, "room": False, "people": False}},
                                    sys=types.SimpleNamespace(run=lambda argv, **_: types.SimpleNamespace(
                                        out="active" if argv[-1] in ("room", "diablo-people-scan.timer", "diablo-camera") else "inactive")))
        return wizard.components(ctx), out.getvalue()

    code, said = listed("desktop")
    assert code == 1 and "What this desk runs" in said and "Near misses of the name: switched off" in said
    assert "disable --now room`" in said and "disable --now diablo-people-scan.timer`" in said and "diablo-camera" not in said
    assert "What this desk runs" not in listed("hub")[1]


def test_ears_from_before_the_move_find_what_they_load_late():
    ran = subprocess.run([sys.executable, "-m", "voice.live", "--help"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0 and "report" in ran.stdout, ran.stderr
    code = "from voice import clap, livedesk, nearmiss; print(clap.__name__, livedesk.__name__, nearmiss.__name__)"
    ran = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert ran.stdout.split() == ["voice.modules.live.clap", "voice.modules.live.livedesk", "voice.modules.nearmiss.nearmiss"], ran.stderr


def test_hands_stay_off_while_nobody_can_read_the_switch(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("DIABLO_HUB_URL", "http://hub.example.com")
    config = tmp_path / ".config/diablo/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("[modules]\nhands = true\n")
    assert not modules.switched_off("hands")
    config.write_text("[modules]\nhands = false\nroom = \n")
    assert modules.switched_off("hands") and modules.switched_off("live")
