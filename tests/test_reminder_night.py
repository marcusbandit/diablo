"""Reminders from the store to him and back: the real scheduler, the real remind CLI and the real hub, with a made-up phone and desk."""

import io
import json
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.append(str(Path(__file__).resolve().parent.parent / "reminders"))

from fastapi.testclient import TestClient

from diablo_reminders import cli, schedule, scheduler, telegram
from diablo_reminders.store import Store
sys.path.remove(str(Path(__file__).resolve().parent.parent / "reminders"))

from hub import character, db, deskbox, devices, duty, gatekeeper, jev, questions, server, settings, think
from hub.parts.phone import phone, wakeup
from hub.parts.reminders import duereminders, judging, ledger, promised, promises, reminders

HEADERS = {"X-Diablo-Token": "test-token"}
PLANTS, BINS, WAKE = "Water the plants.", "Take the bins out.", "Wake up, the taxi is here at 07:00."


class World:
    def __init__(self, tmp_path):
        self.path = str(tmp_path / "reminders.db")
        self.store = Store(self.path)
        self.now = time.time()
        self.asleep = False
        self.pings, self.said = [], []
        self.client = None
        self.judged = True

    def at(self):
        return datetime.fromtimestamp(self.now, timezone.utc)

    def run(self, argv):
        out = io.StringIO()
        with mock.patch.object(cli, "now_utc", return_value=self.at()):
            cli.main(["--db", self.path, "--json", *argv], out=out)
        return json.loads(out.getvalue())

    def add(self, text, minutes=1, **more):
        wall = schedule.to_wall(self.at() + timedelta(minutes=minutes))
        return self.store.add(text, wall.replace(second=0, microsecond=0) + timedelta(minutes=1), now=self.at(), **more)["id"]

    def post(self, path, payload, timeout=None):
        answer = self.client.post(path, headers=HEADERS, json=payload)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def tick(self, minutes=5):
        """The reminder service looks, and what it set off in the hub is given a moment to end."""
        self.now += minutes * 60
        scheduler.tick(self.store, telegram.HubSender(), self.at())
        self.client.portal.call(settle)
        if self.judged and any(d["status"] == "pending" and d["last_error"] == judging.THINKING for d in self.store.deliveries()):
            for judge in [each for each in threading.enumerate() if each.name == "judge reminder"]:
                judge.join(5)
            scheduler.tick(self.store, telegram.HubSender(), self.at() + timedelta(seconds=31))
            self.client.portal.call(settle)
        return [d["status"] for d in self.store.deliveries()]

    def flush(self):
        self.asleep = False
        self.client.portal.call(gatekeeper.flush)
        self.client.portal.call(settle)

    def texts(self):
        return [m["text"] for m in db.get_messages(50) if m["role"] == "assistant"]

    async def phone(self, spec):
        self.pings.append(spec)
        return {"state": "done"}

    def desk(self, args, timeout=0, persona=None, key=None):
        if args[0] == "probe":
            return {"cursor": f"{time.monotonic()}, 0", "window": "w", "fullscreen": False, "call": None, "dictating": False, "sound": []}
        self.said.append(args[1])
        return {"ok": True}

    def desk_look(self):
        loop = duereminders.Loop()
        for step in range(3):
            loop.tick(self.now + 30 * step)


def as_it_is(system, prompt, schema, model, effort, timeout=0):
    """A model that lets every reminder come as it is."""
    return {"bedtime": "", "items": [{"number": int(number), "verdict": "say", "at": "", "text": "", "why": ""} for number in re.findall(r"^number (\d+):", prompt, re.M)]}


async def settle():
    import asyncio

    for _ in range(3):
        while duereminders._pushes:
            await asyncio.gather(*list(duereminders._pushes))
            await asyncio.sleep(0)
        await asyncio.sleep(0)


@pytest.fixture
def world(tmp_path, monkeypatch):
    db.init(str(tmp_path / "diablo.db"))
    world = World(tmp_path)
    for target in (server, devices, duty):
        monkeypatch.setattr(target, "get_config", lambda: {"hub_token": "test-token"})
    monkeypatch.setattr(ledger, "STATE", tmp_path / "due.json")
    monkeypatch.setattr(wakeup, "STATE", tmp_path / "wake.json")
    monkeypatch.setattr(wakeup, "_loop", None)
    monkeypatch.setattr(judging, "STATE", tmp_path / "replan.json")
    monkeypatch.setattr(think, "ask", as_it_is)
    judging.forget()
    monkeypatch.setattr(reminders, "run", world.run)
    reminders._cache.clear()
    monkeypatch.setattr(gatekeeper, "asleep", lambda now=None: world.asleep)
    monkeypatch.setattr(phone, "send", world.phone)
    monkeypatch.setattr(telegram, "post_hub", world.post)
    monkeypatch.setattr(deskbox, "call", world.desk)
    monkeypatch.setattr(character, "guests", lambda: False)
    monkeypatch.setattr("hub.lockguard.screen", lambda: "unlocked")
    monkeypatch.setattr("hub.selfrestart.ears_view", lambda: {"state": "asleep", "age": 3})
    settings.set_setting("proactive.night", "off")
    settings.set_setting("reminders.fit", "off")
    db.listeners.append(questions.link)
    with mock.patch.object(server, "on_startup"), start(server.app) as client:
        world.client = client
        yield world
    db.listeners.remove(questions.link)
    world.store.close()


def start(app):
    """The app with one event loop for the whole test, without the loops of a real start."""
    from contextlib import contextmanager

    from anyio.from_thread import start_blocking_portal

    @contextmanager
    def running():
        client = TestClient(app)
        with start_blocking_portal() as portal:
            client.portal = portal
            yield client

    return running()


def test_awake_it_comes_on_time_in_its_own_words(world):
    world.add(PLANTS)
    assert world.tick(2) == ["sent"]
    assert world.texts() == [PLANTS]
    assert len(world.pings) == 1


def test_what_came_while_he_slept_is_one_message_one_ping_and_one_line(world):
    for text in (PLANTS, BINS, "Call the dentist."):
        world.add(text)
    world.asleep = True
    assert world.tick(2) == ["sent"] * 3
    assert (world.texts(), world.pings, world.said) == ([], [], [])
    world.desk_look()
    assert world.said == []
    world.flush()
    assert world.texts() == [f"{gatekeeper.LINES['many']}\n- {PLANTS}\n- {BINS}\n- Call the dentist."]
    [ping] = world.pings
    assert PLANTS in ping["text"] and BINS in ping["text"] and "question" not in ping
    assert len(db.get_messages(1)[0]["meta"]["objects"]) == 3
    world.desk_look()
    [line] = world.said
    assert PLANTS in line and BINS in line
    assert {found["state"] for found in ledger.load()["entries"].values()} == {"spoken"}


def test_a_wake_up_goes_out_at_its_minute_though_he_sleeps(world):
    world.add(WAKE)
    world.asleep = True
    world.tick(2)
    assert world.texts() == [WAKE] and len(world.pings) == 1
    world.desk_look()
    assert world.said == [WAKE]


def test_a_task_runs_on_time_whatever_he_does(world, monkeypatch):
    world.add("Sort the notes.", kind="task")
    world.asleep = True
    sent = []
    task = mock.Mock(send=lambda text, meta: sent.append(text) or 1)
    world.now += 120
    scheduler.tick(world.store, telegram.Router(telegram.HubSender(), task), world.at())
    assert len(sent) == 1 and world.store.deliveries()[0]["status"] == "sent"


def test_what_he_did_in_the_meantime_goes_unsaid(world, monkeypatch):
    world.add(PLANTS)
    db.add_message("phone", "user", "I just watered the plants", {"section": "diablo"})
    asked = []

    def choose(state, *_, **__):
        asked.append(state)
        return {"done": "done", "done_confidence": 0.97}

    monkeypatch.setattr(jev, "choose", choose)
    assert world.tick(2) == ["dropped"]
    assert (world.texts(), world.pings, len(asked)) == ([], [], 1)
    assert gatekeeper.rulings()[0]["way"] == "drop"


def test_an_unsure_reading_still_reminds(world, monkeypatch):
    world.add(PLANTS)
    db.add_message("phone", "user", "the plants look sad", {"section": "diablo"})
    monkeypatch.setattr(jev, "choose", lambda *_, **__: {"done": "done", "done_confidence": 0.6})
    assert world.tick(2) == ["sent"]
    assert world.texts() == [PLANTS]


def test_one_settled_or_too_late_by_morning_is_left_out(world):
    first = world.add(PLANTS)
    world.add(BINS, conditions={"late": 60})
    world.add("Call the dentist.")
    world.asleep = True
    world.tick(2)
    reminders.call("update_reminder", {"id": first, "did": True})
    world.flush()
    assert PLANTS not in world.texts()[0] and "Call the dentist." in world.texts()[0]


def test_the_time_left_is_counted_from_when_he_is_up(world):
    world.add("Meeting with Alex, in 90 minutes.")
    world.add(BINS)
    world.asleep = True
    world.tick(2)
    world.now += 30 * 60
    with mock.patch.object(gatekeeper, "time", mock.Mock(time=lambda: world.now)):
        world.flush()
    [text] = world.texts()
    assert "Meeting with Alex, in 90 minutes" not in text and "Meeting with Alex" in text and BINS in text


def test_a_reminder_beside_other_news_keeps_its_buttons(world):
    world.add(PLANTS)
    world.asleep = True
    world.tick(2)
    world.client.post("/v1/notify", headers=HEADERS, json={"text": "The backup is done."})
    world.flush()
    [ping] = world.pings
    assert ping["choices"] == list(duereminders.LABELS) and PLANTS in ping["text"]


def test_one_he_told_a_session_he_did_goes_from_his_desk(world):
    first = world.add(PLANTS, recurrence="daily")
    world.tick(2)
    [found] = duereminders.open_ones(world.now)
    world.now += 60
    assert not reminders.call("update_reminder", {"id": f"#{first}", "did": True}).startswith("not set")
    duereminders.Loop().drop_cancelled(world.now)
    assert duereminders.entry(found["client_id"])["answer"] == "done"
    assert [q for q in questions.pending() if q["id"] == found["question"]] == []


def test_a_snooze_keeps_its_conditions(world):
    world.add("Take the pill.", conditions={"awake": False, "late": 90, "done": False})
    world.asleep = True
    world.tick(2)
    [found] = duereminders.open_ones(world.now)
    duereminders.answer({"action": {"client_id": found["client_id"]}, "answer": {"choices": [1], "text": ""}}, world.now)
    [again] = world.run(["list"])["result"]
    assert again["conditions"] == {"awake": False, "home": False, "done": False, "late": 90}


def test_told_with_others_a_bare_done_is_not_taken_for_one_of_them(world):
    world.add(PLANTS)
    world.add(BINS)
    world.asleep = True
    world.tick(2)
    world.flush()
    world.desk_look()
    assert duereminders.awaiting_reply(world.now + 70) is None


class TestTheWakeRoutineHoldsThem:
    """With the routine itself in charge, a phone that stops answering and all."""

    def test_nothing_until_he_is_up_then_one_message(self, world, monkeypatch, tmp_path):
        from zoneinfo import ZoneInfo

        zone = wakeup.ZONE
        night = datetime.now(zone).replace(hour=4, minute=0, second=0, microsecond=0) + timedelta(days=1)
        world.now = night.timestamp()
        clock = mock.Mock(side_effect=lambda: world.now)
        for module in (wakeup, duereminders, gatekeeper):
            monkeypatch.setattr(module, "time", mock.Mock(wraps=time, time=clock))
        screen = {"answers": True, "on": False}
        signs = [world.now - 3 * 3600]

        async def look(spec):
            if spec["op"] == "front":
                return {"state": "done", "detail": json.dumps({"screen_on": screen["on"]})} if screen["answers"] else {"state": "pending"}
            return await world.phone(spec)

        settings.set_setting("wake.time", "11:00")
        settings.set_setting("wake.lights_off", "off")
        loop = wakeup.Loop(look, wakeup.release, path=tmp_path / "wake.json", rows=lambda: [], signs=lambda now, since: signs,
                           home=lambda: "home", lamps=lambda: False, switch=lambda *_: (True, ""))
        loop.flush = gatekeeper.flush
        monkeypatch.setattr(wakeup, "_loop", loop)
        monkeypatch.setattr(gatekeeper, "asleep", REAL_ASLEEP)

        def tick(minutes):
            for _ in range(minutes):
                world.tick(1)
            world.client.portal.call(loop.tick, world.now)
            world.client.portal.call(settle)

        for text in (PLANTS, BINS):
            world.add(text, minutes=12)
        ticked = world.add("Call the dentist.", minutes=12)
        world.add(WAKE, minutes=40)
        tick(1)
        assert gatekeeper.asleep()
        tick(15)
        screen["answers"] = False
        tick(11)
        assert world.texts() == [] and world.pings == []
        assert gatekeeper.asleep()
        assert world.run(["did", str(ticked)])["ok"]
        tick(15)
        assert world.texts() == [WAKE]
        screen.update(answers=True, on=True)
        tick(11)
        assert world.texts()[-1] == f"{gatekeeper.LINES['many']}\n- {PLANTS}\n- {BINS}"
        assert [d["status"] for d in world.store.deliveries()] == ["sent"] * 4
        assert not gatekeeper.asleep()
        assert len(world.pings) == 2


REAL_ASLEEP = gatekeeper.asleep


class TestPromise:
    def said(self, world, text, model, ago=promises.SETTLE_S + 5):
        with mock.patch.object(db.time, "time", return_value=world.now - ago):
            db.add_message("phone", "user", text, {"section": "diablo", "persona": "milim"})
        return promises.tick(world.now, ask=model)

    def model(self, **more):
        found = {"promise": True, "what": "the bins", "question": "Did you take the bins out?", "minutes": 30, "about": 0, **more}
        return mock.Mock(return_value=found)

    @pytest.fixture(autouse=True)
    def begun(self, world):
        assert promises.tick(world.now - 600) == []

    def test_he_is_asked_once_after_the_time_it_takes(self, world):
        assert self.said(world, "I'll take the bins out in a bit", self.model()) == ["Did you take the bins out?"]
        assert world.texts() == [] and world.run(["list"])["result"] == []
        world.tick(20)
        assert world.texts() == []
        world.store.close()
        world.store = Store(world.path)
        world.tick(12)
        assert world.texts() == ["Did you take the bins out?"]
        [found] = ledger.load()["entries"].values()
        assert found["promise"] and [o["label"] for o in questions.get(found["question"])["options"]] == list(promised.LABELS)
        world.desk_look()
        assert world.said == ["Did you take the bins out?"] and world.pings == []
        for hours in range(1, 12):
            assert duereminders.bring_back(world.now + hours * 3600) == []
            world.tick(60)
        assert len(world.texts()) == 1

    def test_away_from_the_desk_his_phone_asks_instead(self, world, monkeypatch):
        self.said(world, "I'll take the bins out in a bit", self.model())
        world.tick(32)
        monkeypatch.setattr("hub.lockguard.screen", lambda: "locked")
        loop = duereminders.Loop()
        loop.tick(world.now)
        loop.tick(world.now + duereminders.AWAY_GRACE_S + 5)
        for _ in range(3):
            world.client.portal.call(duereminders.ping_again, world.phone, world.now + 200)
        [ping] = world.pings
        assert (ping["text"], ping["choices"]) == ("Did you take the bins out?", list(promised.LABELS))

    def test_ordinary_lines_are_never_read_and_a_line_is_read_once(self, world):
        model = self.model(promise=False)
        self.said(world, "What is the weather like?", model)
        assert not model.called
        world.now += 60
        self.said(world, "I'll do it later", model)
        promises.tick(world.now + 60, ask=model)
        assert model.call_count == 1

    def test_the_reply_to_it_is_waited_for(self, world):
        model = self.model()
        assert self.said(world, "I'll take the bins out in a bit", model, ago=10) == []
        assert not model.called
        assert promises.tick(world.now + promises.SETTLE_S, ask=model)

    def test_a_model_that_fails_is_tried_again_and_then_let_go(self, world):
        broken = mock.Mock(side_effect=RuntimeError("down"))
        self.said(world, "I'll take the bins out in a bit", broken)
        for _ in range(5):
            promises.tick(world.now, ask=broken)
        assert broken.call_count == promises.TRIES

    def test_saying_soon_to_an_open_reminder_closes_it(self, world):
        world.add(BINS)
        world.tick(2)
        self.said(world, "I'll do it soon", self.model(about=1))
        [found] = [f for f in ledger.load()["entries"].values() if not f.get("promise")]
        assert found["answer"] == "promised"
        assert duereminders.open_ones(world.now) == []

    def test_its_answers(self, world):
        for text, minutes, became, rows in (("I did it", None, "done", 0), ("I forgot", None, "forgot", 0), ("in 20 minutes", 20, "later", 1)):
            before = len(world.store.list(include_past=True))
            self.said(world, "I'll take the bins out in a bit", self.model())
            world.tick(32)
            found = duereminders.open_ones(world.now)[-1]
            picked, named = promised.reply_choice(text)
            assert named == minutes
            line = duereminders.answer({"action": {"client_id": found["client_id"]}, "answer": {"choices": [picked], "text": f"in {minutes} minutes" if minutes else ""}}, world.now)
            assert line and duereminders.entry(found["client_id"])["answer"] == became
            assert len(world.store.list(include_past=True)) == before + 1 + rows
            questions.cancel(question_id=found["question"])
            world.now += 3600

    def test_a_short_order_is_no_answer(self):
        for text in ("No, play some music", "no, stop the timer", "I forgot my keys", "did I?"):
            assert promised.reply_choice(text) == (None, None), text
        for text, minutes in (("I forgot, in an hour", 60), ("Didn't, in ten minutes", 10), ("No, I forgot", None), ("nej, glemt", None), ("no", None)):
            assert promised.reply_choice(text) == (1, minutes), text
        assert promised.reply_choice("yes I did") == (0, None)

    def test_a_store_that_fails_once_loses_nothing(self, world, monkeypatch):
        run = reminders.run
        monkeypatch.setattr(reminders, "run", lambda argv: {"ok": False, "error": "timed out"} if argv[0] == "add" else run(argv))
        assert self.said(world, "I'll take the bins out in a bit", self.model()) == []
        monkeypatch.setattr(reminders, "run", run)
        assert promises.tick(world.now + 20, ask=self.model()) == ["Did you take the bins out?"]

    def test_soon_said_to_the_question_itself_brings_no_second_one(self, world):
        model = self.model()
        self.said(world, "I'll take the bins out in a bit", model)
        world.tick(32)
        world.desk_look()
        world.now += 200
        assert self.said(world, "yeah yeah, I'll do it soon", model, ago=100) == []
        assert model.call_count == 1

    def test_with_guests_nobody_is_held_to_anything(self, world, monkeypatch):
        monkeypatch.setattr(character, "guests", lambda: True)
        model = self.model()
        assert self.said(world, "I'll take the bins out in a bit", model) == [] and not model.called

    def test_he_told_them_he_did_it_so_nothing_is_asked(self, world, monkeypatch):
        self.said(world, "I'll take the bins out in a bit", self.model())
        monkeypatch.setattr(jev, "choose", lambda *_, **__: {"done": "done", "done_confidence": 0.95})
        world.tick(32)
        assert world.texts() == [] and world.store.deliveries()[0]["status"] == "dropped"

    def test_asleep_too_long_and_it_is_forgotten(self, world):
        self.said(world, "I'll take the bins out in a bit", self.model())
        world.tick(promised.LATE_MIN + 40)
        assert world.texts() == [] and world.store.deliveries()[0]["status"] == "dropped"
