"""A box without a desktop: on the null platform every module of voice/ still imports, a command says it cannot be
done instead of raising, and no program is started."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.deskrig import Rig
from tests.test_desk_acts import ACTS
from voice import commands, snapshot
from voice import platform as plat
from voice.platform import null

ROOT = Path(__file__).resolve().parent.parent

IMPORT_ALL = """
import importlib, pathlib
for path in sorted(pathlib.Path("voice").rglob("*.py")):
    name = ".".join(path.with_suffix("").parts).removesuffix(".__init__")
    if name.endswith("__main__"):
        continue
    try:
        importlib.import_module(name)
    except ModuleNotFoundError as error:
        if error.name.split(".")[0] in ("voice", "hub"):
            raise
"""


@pytest.fixture
def bare(monkeypatch, tmp_path):
    adapter = null.NullPlatform()
    monkeypatch.setattr(plat, "standing", lambda: adapter)
    monkeypatch.setattr(snapshot, "standing", lambda: adapter)
    monkeypatch.setattr(commands, "HISTORY", commands.collections.deque(maxlen=30))
    monkeypatch.setattr(commands, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(commands, "VERIFY_WAIT_S", 0)
    return Rig(monkeypatch, tmp_path)


def test_every_module_imports(tmp_path):
    config = tmp_path / ".config" / "diablo"
    config.mkdir(parents=True)
    (config / "config.toml").write_text('platform = "null"\n')
    env = {**os.environ, "HOME": str(tmp_path), "PATH": str(tmp_path), "DIABLO_HUB_URL": "http://hub.example:1"}
    done = subprocess.run([sys.executable, "-c", IMPORT_ALL], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


@pytest.mark.parametrize("name", ACTS)
def test_an_act_says_it_cannot(bare, name):
    ok, why = commands.run(dict(ACTS[name]))
    assert ok is False and why
    assert bare.log == []


def test_the_other_ways_in_say_so_too(bare):
    for call in (lambda: commands.type_text("hello"), lambda: commands.press("ctrl+l"), lambda: commands.browser_tab("mail"),
                 lambda: commands.set_volume(30), lambda: commands.undo_last(), lambda: commands._focus("0x1"),
                 lambda: commands.reopen({"class": "editor"})):
        ok, why = call()
        assert ok is False and why
    assert commands.desktop_state() == {"windows": [], "players": [], "status": {}}
    assert bare.log == []
