"""What opens on the desk, held to the programs it runs: apps, links and threads, the clauses of a live session, Spotify
for a goal and the note that he can teach Diablo his name (tests/golden/desk-launch.json, tests/deskrig.py)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.deskrig import BROWSER, EDITOR, MUSIC, Rig, held
from voice import act, apps, ears, hands, quiet, window
from voice.modules.live import live

ENTRY = "[Desktop Entry]\nType=Application\nName={}\nExec={}\n"
FAULTS = {
    "all well": {},
    "no compositor": {"hyprctl": "fails"},
    "no keys": {"wtype": "missing", "ydotool": "missing"},
    "the keys fail": {"wtype": "fails", "ydotool": "fails"},
    "nothing opens links": {"xdg-open": "missing"},
    "nobody shows notes": {"notify-send": "fails"},
    "no players": {"playerctl": "missing"},
}
SLIM = {**EDITOR, "size": [510, 1000]}
BESIDE = {**BROWSER, "at": [520, 0], "size": [160, 1000]}
T3 = {**EDITOR, "at": [690, 0], "size": [160, 1000], "address": "0xe5", "class": "com.t3tools.T3Code", "title": "T3 Code", "focusHistoryID": 4}


@pytest.fixture
def rig(monkeypatch, tmp_path):
    folder = tmp_path / "applications"
    folder.mkdir()
    for name in ("Kitty", "Spotify", "Painter"):
        (folder / f"{name.lower()}.desktop").write_text(ENTRY.format(name, name.lower()))
    monkeypatch.setattr(apps, "APP_DIRS", [folder])
    monkeypatch.setattr(apps, "_CACHE", {"stamp": None, "apps": []})
    monkeypatch.setattr(hands, "_atspi", lambda: None)
    return Rig(monkeypatch, tmp_path)


def story(rig, call):
    try:
        gave = call()
    except Exception as error:
        gave = f"{type(error).__name__}: {error}"
    return {"gave": list(gave) if isinstance(gave, tuple) else gave, "ran": rig.ran()}


def clause(**what):
    """A clause of a live session, without the input it recorded, and the reason of one that raised."""
    one = SimpleNamespace(fresh=lambda: None)
    try:
        out = live.Eye._clause(one, what, lambda: True)
    except hands.HandsError as error:
        return [False, str(error)]
    return [out["ok"], out.get("detail", out["why"])]


def test_what_opening_runs(rig):
    opens = {
        "an app that is up": lambda: apps.open_app({"name": "Spotify"}, {}),
        "an app that is not": lambda: apps.open_app({"name": "Painter"}, {}),
        "an app nobody has": lambda: apps.open_app({"name": "Zzyzx"}, {}),
        "a link": lambda: apps.open_url({"url": "example.org"}, {}),
        "a link of another kind": lambda: apps.open_url({"url": "ftp://example.org"}, {}),
        "a search": lambda: apps.web_search({"query": "red pandas"}, {}),
        "a thread": lambda: window.thread("t3code://threads/here/abc"),
        "a note": lambda: apps.notify({"title": "Tea", "body": "It is ready"}, {}),
        "a note without a title": lambda: apps.notify({}, {}),
        "live, an app that is up": lambda: clause(do="open_app", target="Spotify"),
        "live, an app that is not": lambda: clause(do="open_app", target="Painter"),
        "live, a link": lambda: clause(do="open_url", url="https://example.org"),
        "live, a link here": lambda: clause(do="open_url", url="https://example.org", new_tab=False),
        "live, a workspace": lambda: clause(do="workspace", workspace=3),
        "live, a workspace out of range": lambda: clause(do="workspace", workspace=12),
        "Spotify, paused": lambda: quiet.play(sleep=rig.sleep, clock=rig.monotonic),
    }
    found = {}
    for fault, faults in FAULTS.items():
        for what, call in opens.items():
            rig.reset(windows=[SLIM, BESIDE, MUSIC, T3], players={"spotify": "Paused"})
            rig.faults = faults
            found[f"{what}, {fault}"] = story(rig, call)
    held("desk-launch.json", found)


def test_spotify_that_is_not_there(rig):
    found = {}
    for name, desk in {"not running": {"windows": [EDITOR], "players": {}}, "coming up": {"players": {}}}.items():
        rig.reset(**desk)
        found[name] = story(rig, lambda: quiet.play(wait_s=2, sleep=rig.sleep, clock=rig.monotonic))
    held("desk-launch-spotify.json", found)


def test_the_note_that_he_can_learn_the_name(rig, monkeypatch, tmp_path):
    monkeypatch.setattr(ears, "STATE_DIR", tmp_path)
    monkeypatch.setattr(ears, "NOTIFIED", tmp_path / "notified")
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: "boot-1\n" if "boot_id" in str(self) else open(self).read())
    ears.notify_untrained()
    ears.notify_untrained()
    ran = rig.ran()
    assert len(ran) == 1 and ran[0].startswith(
        "run notify-send -a Diablo -i diablo 'Diablo can learn his name' 'Open Diablo, then Settings, then Voice. About three "
        "minutes, and he answers when you say Diablo.'")


def test_a_video_that_is_done_opens(rig, monkeypatch, tmp_path):
    clip = tmp_path / "talk.wav"
    clip.touch()
    for name, gives in {"to_wav": None, "transcribe": [{"text": "hello"}], "measure": ("face", {}, "hello"), "make": None}.items():
        monkeypatch.setattr(act, name, lambda *a, gives=gives, **k: gives)
    args = [str(clip), "--out", "/videos/one.mp4"]
    act.main(args)
    ran = rig.ran()
    assert len(ran) == 1 and ran[0].startswith("start xdg-open /videos/one.mp4") and ran[0].endswith("detached")
    rig.log.clear()
    args.append("--no-open")
    act.main(args)
    assert rig.ran() == []
