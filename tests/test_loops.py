"""The background work of a part starts and stops with it, on a hub that keeps running (hub/loops.py)."""

import ast
import asyncio
import inspect
import sys
import time
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import components, db, loops, parts, questions, server, settings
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
        while self.stays and await loops.rest(60):
            pass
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
    monkeypatch.setattr(loops, "_offs", {})
    monkeypatch.setattr(loops, "_leaving", set())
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


def test_one_with_something_unfinished_runs_until_that_is_done(hub):
    kettle = hub(Kettle(Loop("kettle order", ".watch:run", unfinished=".watch:owed")))
    owed = {"now": False}
    kettle.part.load = lambda ref: (lambda: owed["now"]) if ref == ".watch:owed" else kettle.run

    async def through():
        seen = []
        for owed["now"], (kettle.on, kettle.wanted) in ((False, OFF), (True, OFF), (True, OFF), (False, OFF), (False, OFF), (True, GONE), (False, GONE), (False, ON), (False, GONE)):
            await loops.settle(False)
            await asyncio.sleep(0)
            seen.append((kettle.starts, kettle.ends))
        return seen

    assert asyncio.run(through()) == [(0, 0), (1, 0), (1, 0), (1, 1), (1, 1), (2, 1), (2, 2), (3, 2), (3, 3)]


def test_one_finishes_what_it_is_at_and_never_runs_beside_itself(hub, monkeypatch):
    kettle, seen = hub(Kettle()), {"now": 0, "most": 0, "done": 0}

    def boil():
        seen["now"] += 1
        seen["most"] = max(seen["most"], seen["now"])
        time.sleep(0.2)
        seen["now"] -= 1
        seen["done"] += 1

    async def watch():
        kettle.starts += 1
        while True:
            await asyncio.to_thread(boil)
            if not await loops.rest(60):
                return

    async def through():
        starts = []
        for kettle.on, kettle.wanted in (ON, OFF, ON):
            await loops.settle(False)
            await asyncio.sleep(0.02)
            starts.append(kettle.starts)
        await asyncio.wait(loops.running.values())
        assert seen["done"] == 1
        await loops.settle(False)
        await asyncio.sleep(0.3)
        for task in loops.running.values():
            task.cancel()
        return [*starts, kettle.starts]

    monkeypatch.setattr(kettle, "run", watch)
    monkeypatch.setattr(loops, "STOP_S", 0.01)
    assert asyncio.run(through()) == [1, 1, 1, 2]
    assert (seen["most"], seen["done"]) == (1, 2)


def test_a_rest_ends_with_its_time_its_event_or_the_part():
    async def through():
        ring = asyncio.Event()
        said = [await loops.rest(0.001), await loops.rest(0.001, until=ring)]
        asyncio.get_running_loop().call_later(0.01, ring.set)
        said.append(await asyncio.wait_for(loops.rest(60, until=ring), 5))
        off = asyncio.Event()
        loops._mine.set(off)
        said.append(await loops.rest(0.001))
        asyncio.get_running_loop().call_later(0.01, off.set)
        said.append(await asyncio.wait_for(loops.rest(), 5))
        return said
    assert asyncio.run(through()) == [True, True, True, True, False]


def test_every_loop_of_a_part_rests_where_it_can_be_stopped():
    from hub.parts.chats import keeping
    from hub.parts.meals import mealsync
    from hub.parts.reminders import duereminders

    through = {"Health Connect meals": mealsync.run, "slack line": keeping.keep, "discord line": keeping.keep, "whatsapp line": keeping.keep, "signal line": keeping.keep, "due reminders": duereminders.every_tick}
    for part in parts.PARTS:
        for loop in part.loops:
            if loop.always:
                continue
            source = ast.unparse(ast.parse(inspect.getsource(through.get(loop.name) or part.load(loop.run))))
            assert "loops.rest(" in source, loop.name
            assert "asyncio.sleep(" not in source, loop.name


def test_settings_that_cannot_be_read_start_and_stop_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("DIABLO_SPENDWATCH", raising=False)
    db.init(str(tmp_path / "hub.db"))
    settings.set_setting("components.spendwatch", "off")
    components.forget()
    part = next(part for part in parts.PARTS if part.id == "spendwatch")
    monkeypatch.setattr(parts, "PARTS", (part,))
    monkeypatch.setattr(loops, "running", {})
    components.states()
    components.forget()
    with mock.patch.object(db, "get_setting", side_effect=OSError("database is locked")):
        assert asyncio.run(loops.settle(False)) == ([], [])
    components.forget()


def test_a_mail_task_that_still_runs_is_not_taken_for_one_a_restart_left(monkeypatch):
    from hub.parts.mail import mailbox

    written, told = [], []

    async def notify(text, *_):
        told.append(text)

    async def through():
        going = asyncio.get_running_loop().create_future()
        monkeypatch.setattr(mailbox, "_tasks", {1: going})
        await mailbox.recover()
        going.cancel()

    monkeypatch.setattr(mailbox, "adopt_always", lambda: None)
    monkeypatch.setattr(mailbox, "panel_changed", lambda: None)
    monkeypatch.setattr(mailbox, "query", lambda sql: [{"id": 1, "task": "book a room"}, {"id": 2, "task": "send the notes"}])
    monkeypatch.setattr(mailbox, "write", lambda sql, args: written.append(args[-1]))
    monkeypatch.setattr(mailbox, "notify", notify)
    asyncio.run(through())
    assert written == [2] and len(told) == 1


def test_autoship_that_waits_for_a_quiet_hub_ships_nothing_once_its_part_is_off(monkeypatch):
    from hub import selfrestart
    from hub.parts.autoship import autoship

    async def through():
        off = asyncio.Event()
        off.set()
        loops._mine.set(off)
        return (await asyncio.wait_for(autoship.wait_until_safe(), 5), await asyncio.wait_for(autoship.restart_into("abc", "a fix"), 5))

    asked = mock.Mock(return_value={"restarting": False, "reasons": ["a turn is running"]})
    monkeypatch.setattr(autoship, "enabled", lambda: True)
    monkeypatch.setattr(autoship, "record", lambda *_: None)
    monkeypatch.setattr(selfrestart, "assess", lambda _: {"safe": False})
    monkeypatch.setattr(selfrestart, "request", asked)
    assert asyncio.run(through()) == (False, "swapped")
    assert asked.call_count == 1


def test_what_the_wake_routine_held_goes_out_when_the_phone_part_goes_off(tmp_path, monkeypatch):
    from hub.parts.phone import wakeup

    path, sent = tmp_path / "wake.json", []
    wakeup.save({"held": [
        {"client_id": "r1", "text": "call the dentist", "at": time.time()},
        {"client_id": "r2", "text": "water the plants", "at": time.time(), "home_only": True},
        {"client_id": "r3", "text": "take the bins out", "at": time.time(), "retry_at": time.time() + 600}]}, path)

    async def release(item):
        if item.get("home_only"):
            return {"held": True}
        sent.append(item["client_id"])

    async def quiet():
        return ""

    class Held(wakeup.Loop):
        def __init__(self, send, let_go):
            super().__init__(send, release, path=path)
            self.tick = quiet

    async def through():
        off = asyncio.Event()
        off.set()
        loops._mine.set(off)
        await asyncio.wait_for(wakeup.run(), 5)

    monkeypatch.setattr(wakeup, "Loop", Held)
    monkeypatch.setattr(wakeup, "_loop", None)
    asyncio.run(through())
    assert sent == ["r1", "r2", "r3"] and wakeup.load(path)["held"] == []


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
        await loops.rest()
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


@pytest.mark.parametrize("with_the_hub, stops", [(False, 1), (True, 0)])
def test_the_bot_stops_polling_with_its_part_but_not_with_the_hub(monkeypatch, with_the_hub, stops):
    app = mock.MagicMock(running=True)
    app.updater.running = True
    for name in ("updater.stop", "stop", "shutdown"):
        app.configure_mock(**{name: mock.AsyncMock()})

    async def start(cfg, token):
        bot._app = app

    async def through():
        off = asyncio.Event()
        loops._mine.set(off)
        task = asyncio.create_task(botloop.bot())
        await asyncio.sleep(0.05)
        assert not task.done()
        task.cancel() if with_the_hub else off.set()
        await asyncio.wait([task])

    monkeypatch.setattr(bot, "_app", None)
    monkeypatch.setattr(bot, "_loop", None)
    monkeypatch.setattr(bot, "start_bot", start)
    monkeypatch.setattr(settings, "get", lambda key: "")
    asyncio.run(through())
    assert [app.updater.stop.await_count, app.stop.await_count, app.shutdown.await_count] == [stops] * 3
    assert (bot._app is None) is not with_the_hub
