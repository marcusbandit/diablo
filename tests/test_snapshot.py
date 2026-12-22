"""One look at the desk (voice/snapshot.py): each part read once, only when asked for, unknown kept apart
from empty."""

from types import SimpleNamespace

import pytest

from voice import commands, snapshot, surroundings
from voice.platform import null


class Adapter(null.NullPlatform):
    """Answers from a table and writes down what it was asked."""

    def __init__(self, **answers):
        super().__init__()
        self.asked = []

        def tell(part, empty=None):
            self.asked.append(part)
            return answers.get(part, empty)

        self.windows = SimpleNamespace(look=lambda part, timeout, instance: tell(part))
        self.media = SimpleNamespace(players=lambda: tell("players", {}), statuses=lambda: tell("statuses", {}))
        self.lock = SimpleNamespace(locked=lambda: tell("locked"))
        self.idle = SimpleNamespace(idle_s=lambda: tell("idle_s"))


PARTS = ("active", "windows", "monitors", "players", "statuses", "locked", "idle_s")


def test_nothing_is_read_until_it_is_asked_for_and_then_once():
    adapter = Adapter(active={"address": "0x1"}, locked=False, idle_s=12.5)
    desk = snapshot.take(platform=adapter)
    assert adapter.asked == []
    assert (desk.active, desk.active, desk.locked, desk.idle_s) == ({"address": "0x1"}, {"address": "0x1"}, False, 12.5)
    assert adapter.asked == ["active", "locked", "idle_s"]


def test_an_unknown_part_is_none_and_is_not_asked_again():
    adapter = Adapter()
    desk = snapshot.take(platform=adapter)
    for _ in range(2):
        assert [getattr(desk, part) for part in PARTS] == [None, None, None, {}, {}, None, None]
    assert adapter.asked == list(PARTS)


def test_a_platform_without_seams_gives_an_empty_desk():
    desk = snapshot.take(platform=null.NullPlatform())
    assert [getattr(desk, part) for part in PARTS] == [None, None, None, {}, {}, None, None]
    assert commands.desktop_state(desk) == {"windows": [], "players": [], "status": {}}
    assert surroundings.lines(desk) == []


def test_the_compositor_gets_the_time_and_the_place_the_reader_gave():
    seen = []
    adapter = Adapter()
    adapter.windows.look = lambda part, timeout, instance: seen.append((part, timeout, instance))
    snapshot.take(timeout=5, instance=0, platform=adapter).windows
    assert seen == [("windows", 5, 0)]


def test_a_desk_cannot_be_changed():
    with pytest.raises(AttributeError):
        snapshot.take(platform=Adapter()).timeout = 1


def test_the_look_at_the_wake_reads_every_part_once(monkeypatch):
    adapter = Adapter(active={"address": "0x1", "class": "editor"}, windows=[], monitors=[], statuses={"mpv": "paused"})
    monkeypatch.setattr(snapshot, "standing", lambda: adapter)
    monkeypatch.setattr(surroundings, "screenshot", lambda monitors=None: None)
    seen = surroundings.Snapshot()
    assert seen.get() == (["Focused window: editor (workspace ?)"], None)
    assert seen.desktop["status"] == {"mpv": "paused"}
    assert sorted(adapter.asked) == ["active", "monitors", "statuses", "windows"]
