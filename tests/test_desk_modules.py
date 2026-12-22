"""The desk's modules: found by looking, on when nothing is missing and he has not switched them off."""

import io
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
    from voice import dictationwatch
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
    from voice import dictationwatch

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


def ears_with(tmp_path, config, code):
    """What code prints in a fresh python whose config.toml is config."""
    pytest.importorskip("httpx")
    (tmp_path / ".config/diablo").mkdir(parents=True)
    (tmp_path / ".config/diablo/config.toml").write_text(config)
    ran = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], cwd=ROOT, capture_output=True, text=True, timeout=120,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "DIABLO_LOCAL_ENV": "/nonexistent",
                              "HYPRLAND_INSTANCE_SIGNATURE": "x"})
    if ran.returncode and "ModuleNotFoundError" in ran.stderr:
        pytest.skip(ran.stderr.strip().splitlines()[-1])
    assert ran.returncode == 0, ran.stderr
    return ran.stdout.split()


ASK = """
    import sys, threading
    from voice import ears, modules
    ears.modules.start({"gvoice_token_path": "/nonexistent"})
    ears.early_local("speech control", named=True)
    print(ears.request_live_mode(True))
    print(*sorted(name for name in ("livedesk", "live", "clap", "nearmiss", "dictationwatch") if f"voice.{name}" in sys.modules))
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
                                    voice_config=lambda: types.SimpleNamespace(data={"modules": {"nearmiss": False}}))
        return wizard.components(ctx), out.getvalue()

    code, said = listed("desktop")
    assert code == 1 and "What this desk runs" in said and "Near misses of the name: switched off" in said
    assert "What this desk runs" not in listed("hub")[1]
