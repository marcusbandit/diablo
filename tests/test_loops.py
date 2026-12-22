"""The background work of a part starts and stops with it, on a hub that keeps running (hub/loops.py)."""

import asyncio
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import closing, components, db, loops, parts, questions, server, settings
from hub.part import Loop, Part
from hub.parts.telegram import bot
from hub.parts.telegram import loops as botloop

REAL_COMPONENTS = True


class Kettle:
    """A part whose loop counts its starts and its ends."""

    def __init__(self, loop=Loop("kettle watch", ".watch:run"), stays=True, needs=()):
        self.starts = self.ends = 0
        self.stays, self.on, self.wanted = stays, True, True
        self.part = mock.Mock(spec=Part, id="kettle", loops=(loop,), needs=needs)
        self.part.load = lambda ref: self.run

    async def run(self):
        self.starts += 1
        try:
            while self.stays:
                await asyncio.sleep(60)
        finally:
            self.ends += 1


@pytest.fixture
def hub(monkeypatch):
    def with_part(kettle):
        monkeypatch.setattr(parts, "PARTS", (kettle.part,))
        monkeypatch.setattr(parts, "running", lambda part: kettle.on)
        monkeypatch.setattr(components, "states", lambda: {})
        monkeypatch.setattr(components, "on", lambda part: kettle.on)
        monkeypatch.setattr(components, "wanted", lambda part: kettle.wanted)
        return kettle
    monkeypatch.setattr(loops, "running", {})
    monkeypatch.setattr(loops, "_cut", set())
    return with_part


async def looked(kettle, *states):
    """The starts and ends after a look at each (on, wanted)."""
    seen = []
    for kettle.on, kettle.wanted in states:
        await loops.settle(False)
        await asyncio.sleep(0)
        seen.append((kettle.starts, kettle.ends))
    for task in loops.running.values():
        task.cancel()
    return seen


OFF, ON, GONE = (False, False), (True, True), (False, True)


def test_a_loop_starts_with_its_part_and_ends_when_he_switches_it_off(hub):
    assert asyncio.run(looked(hub(Kettle()), OFF, ON, ON, OFF, OFF, ON)) == [(0, 0), (1, 0), (1, 0), (1, 1), (1, 1), (2, 1)]


def test_a_need_that_goes_away_by_itself_stops_nothing(hub):
    assert asyncio.run(looked(hub(Kettle()), ON, GONE, ON)) == [(1, 0), (1, 0), (1, 0)]


def test_one_that_ended_by_itself_waits_for_its_part_to_come_on_again(hub):
    assert asyncio.run(looked(hub(Kettle(stays=False)), ON, ON, OFF, ON)) == [(1, 1), (1, 1), (1, 1), (2, 2)]


def test_one_the_hub_rests_on_never_stops(hub):
    kettle = hub(Kettle(Loop("kettle mirror", ".watch:run", where="both", always=True)))
    assert asyncio.run(looked(kettle, OFF, ON, OFF)) == [(1, 0), (1, 0), (1, 0)]


def test_one_that_is_slow_to_end_is_never_started_beside_itself(hub, monkeypatch):
    kettle, hold = hub(Kettle()), {}

    async def slow():
        kettle.starts += 1
        try:
            await asyncio.sleep(60)
        finally:
            await hold["let go"].wait()

    async def through():
        hold["let go"] = asyncio.Event()
        seen = []
        for kettle.on, kettle.wanted in (ON, OFF, ON):
            await loops.settle(False)
            await asyncio.sleep(0)
            seen.append(kettle.starts)
        hold["let go"].set()
        await asyncio.wait(loops.running.values())
        await loops.settle(False)
        await asyncio.sleep(0)
        return [*seen, kettle.starts]

    monkeypatch.setattr(kettle, "run", slow)
    monkeypatch.setattr(loops, "STOP_S", 0.01)
    assert asyncio.run(through()) == [1, 1, 1, 2]


def test_a_loop_that_fails_is_logged_and_takes_no_other_with_it(hub, caplog):
    kettle = hub(Kettle())

    async def broken():
        raise RuntimeError("no water")

    kettle.run = broken
    asyncio.run(looked(kettle, ON, ON))
    assert "kettle watch ended" in caplog.text


def test_a_switch_on_the_settings_page_is_seen_at_once(tmp_path, monkeypatch):
    monkeypatch.delenv("DIABLO_SPENDWATCH", raising=False)
    db.init(str(tmp_path / "hub.db"))
    components.forget()
    seen, changed = [], []
    lit = {"on": asyncio.Event, "off": asyncio.Event}

    async def watch():
        seen.append("on")
        lit["on"].set()
        try:
            await asyncio.Event().wait()
        finally:
            seen.append("off")
            lit["off"].set()

    async def told():
        changed.append(components.on("spendwatch"))

    async def through():
        lit.update(on=asyncio.Event(), off=asyncio.Event())
        keeper = asyncio.create_task(loops.keep(False, told))
        client = TestClient(server.app)
        await asyncio.wait_for(lit["on"].wait(), 10)
        for value, event in (("off", "off"), ("on", "on")):
            lit[event].clear()
            answer = await asyncio.to_thread(client.put, "/v1/settings/components.spendwatch", json={"value": value})
            assert answer.status_code == 200
            await asyncio.wait_for(lit[event].wait(), 10)
        await asyncio.sleep(0.1)
        keeper.cancel()
        for task in loops.running.values():
            task.cancel()

    part = next(part for part in parts.PARTS if part.id == "spendwatch")
    monkeypatch.setattr(parts, "PARTS", (part,))
    monkeypatch.setattr("hub.parts.spendwatch.spendwatch.run", watch)
    monkeypatch.setitem(server.app.dependency_overrides, server.require_token, lambda: {"master": True})
    try:
        asyncio.run(through())
    finally:
        components.forget()
    assert seen[:3] == ["on", "off", "on"]
    assert changed == [False, True]


def test_a_question_is_told_to_the_parts_that_are_on_now(monkeypatch):
    told = []
    listening = [told.append]
    monkeypatch.setattr(parts, "hooks", lambda name: list(listening) if name == "question" else [])
    questions.tell_parts({"id": 1})
    listening.clear()
    questions.tell_parts({"id": 2})
    assert told == [{"id": 1}]


@pytest.mark.parametrize("shutting, stops", [(False, 1), (True, 0)])
def test_the_bot_stops_polling_with_its_part_but_not_with_the_hub(monkeypatch, shutting, stops):
    app = mock.MagicMock(running=True)
    app.updater.running = True
    for name in ("updater.stop", "stop", "shutdown"):
        app.configure_mock(**{name: mock.AsyncMock()})

    async def start(cfg, token):
        bot._app = app

    async def through():
        task = asyncio.create_task(botloop.bot())
        await asyncio.sleep(0.05)
        assert not task.done()
        task.cancel()
        await asyncio.wait([task])

    monkeypatch.setattr(bot, "_app", None)
    monkeypatch.setattr(bot, "_loop", None)
    monkeypatch.setattr(bot, "start_bot", start)
    monkeypatch.setattr(settings, "get", lambda key: "")
    monkeypatch.setattr(closing, "closing", lambda: shutting)
    asyncio.run(through())
    assert [app.updater.stop.await_count, app.stop.await_count, app.shutdown.await_count] == [stops] * 3
    assert (bot._app is None) is not shutting
