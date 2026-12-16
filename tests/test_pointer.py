"""The real pointer ends where a click is meant to land, whatever the monitor's place and the pointer's speed."""

import pytest

from tests.fakepointer import FakePointer
from voice import desktop, hands

OFFSET = (1200, 240, 5120, 1440)


def accelerated(distance):
    return 0.5 if distance < 4 else 1.0 if distance < 12 else 2.0


@pytest.mark.parametrize("gain", [0.4, 1.0, 2.0, 3.3, accelerated])
@pytest.mark.parametrize("target", [(3741, 604), (1210, 250), (6300, 1660), (2000, 1500)])
def test_the_pointer_reaches_its_target_on_an_offset_accelerated_monitor(monkeypatch, gain, target):
    pointer = FakePointer((6319, 1679), OFFSET, gain).on(monkeypatch)
    with desktop.record_input() as events:
        assert desktop.mouse_move_smooth(*target, duration=0) == "ok"
    assert max(abs(pointer.at[0] - target[0]), abs(pointer.at[1] - target[1])) <= desktop.REACHED_PX
    assert not any("--absolute" in call for call in pointer.calls)
    assert events[0]["reached"] and events[0]["at_end"] == list(pointer.at) and events[0]["steps"][-1] == list(pointer.at)


def test_the_old_absolute_motion_would_have_missed():
    pointer = FakePointer((3000, 900), OFFSET, 2.0)
    pointer.run(["mousemove", "--absolute", "-x", "3741", "-y", "604"])
    assert pointer.at == (6319, 1448)


def test_a_pointer_that_does_not_move_is_a_failure_and_nothing_is_clicked(monkeypatch):
    pointer = FakePointer((1500, 500), OFFSET, dead=True).on(monkeypatch)
    with desktop.record_input() as events, pytest.raises(hands.HandsError, match="did not reach 3000,900"):
        hands.click_point(3000, 900)
    assert pointer.clicks == []
    assert events[0]["reached"] is False and events[0]["at_end"] == [1500, 500]


def test_a_place_off_the_screen_is_a_failure(monkeypatch):
    FakePointer((1500, 500), OFFSET, 2.0).on(monkeypatch)
    assert "did not reach" in desktop.mouse_move_smooth(9000, 900, duration=0)


def test_a_pointer_that_cannot_be_read_is_not_moved(monkeypatch):
    pointer = FakePointer().on(monkeypatch)
    monkeypatch.setattr(desktop, "_cursorpos", lambda: None)
    assert desktop.mouse_move_smooth(300, 300) != "ok"
    assert pointer.calls == []


def test_the_click_lands_on_the_target(monkeypatch):
    pointer = FakePointer((6319, 1679), OFFSET, accelerated).on(monkeypatch)
    hands.click_point(3741, 604)
    (x, y), = pointer.clicks
    assert abs(x - 3741) <= 2 and abs(y - 604) <= 2
